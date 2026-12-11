"""Render wave-gen frames on Modal GPUs, through one deployed app. Imported only for ``--remote modal``.

    pip install -e '.[modal]'
    modal setup                    # or MODAL_TOKEN_ID / MODAL_TOKEN_SECRET from modal.com, Settings > API Tokens
    python -m wavegen remote deploy                # once, and again after changing wavegen code
    python -m wavegen still --remote modal --preset poolrooms -o out/still.png

``remote deploy`` publishes the app ``wave-gen-render`` with the ``wavegen`` source baked in.
Jobs call that deployed app; they never create apps of their own. A deployed app with no work
runs no containers and costs nothing; GPUs bill only while frames render, and each container
shuts down ``SCALEDOWN_S`` seconds after its last batch.

Every batch carries the caller's source fingerprint (:func:`wavegen.remote.source_hash`) and the
container refuses it unless the code it runs hashes the same, so a deploy landing mid-job can't
mix code versions in one frames folder. Before any container starts, the deploy's recorded
fingerprint, kept in a Modal Volume, gives the same answer for free; a job from a working tree that hashes differently stops and asks for a redeploy, so a
render never silently uses old code. Each job receives the fully resolved config, so private
presets and ``--set`` overrides need no extra plumbing; local files the config names (a custom
emblem font) travel with it as bytes (:func:`wavegen.remote.pack_local_files`).
"""
from __future__ import annotations

import signal
import time
from typing import Iterable

import modal

from . import (APP_NAME, CONTAINER_CPU, CONTAINER_MEM_MIB, DEPLOYING, SCALEDOWN_S, Backend, check_deployed,
               check_gpu, source_hash, usd_per_container_second)

DEFAULT_GPU = "L4"
META_VOLUME = f"{APP_NAME}-meta"     # holds HASH_FILE, written by deploy()
HASH_FILE = "/source_hash"
POLL_S = 3.0
# Modal bills CPU and memory at the higher of request and use: these limits are what the
# spending cap's price per container-second assumes.
CONTAINER_LIMITS = {"cpu": CONTAINER_CPU, "memory": CONTAINER_MEM_MIB}

image = (
    modal.Image.debian_slim(python_version="3.13")
    .apt_install("libegl1", "libgl1-mesa-dri", "libxi6", "libxkbcommon0", "libsm6", "libxrender1",
                 "libxxf86vm1", "libxfixes3", "ffmpeg")
    .pip_install("bpy==5.3.0", "numpy>=1.24")
    .add_local_python_source("wavegen")
)
app = modal.App(APP_NAME, image=image)


@app.cls(gpu=DEFAULT_GPU, timeout=3600, scaledown_window=SCALEDOWN_S, min_containers=0, **CONTAINER_LIMITS)
class Renderer:
    @modal.method()
    def render(self, cfg: dict, frames: list[int], expect_source: str | None = None) -> dict[int, bytes]:
        from wavegen.remote import SourceMismatch, source_hash as running

        here = running()                       # the code this container actually runs
        if not expect_source:                  # a client from before this check: can't prove its code matches
            raise SourceMismatch(f"this container runs wavegen {here} and the job sent no source fingerprint; "
                                 "update this checkout and re-run")
        if expect_source != here:
            raise SourceMismatch(f"this container runs wavegen {here}, the job expects {expect_source}; "
                                 "a deploy changed the app mid-job: redeploy and re-run")
        import copy
        import tempfile
        from pathlib import Path

        import bpy

        from wavegen.remote import unpack_local_files
        from wavegen.scene import build_scene, render_frames

        with tempfile.TemporaryDirectory() as tmp:
            cfg = unpack_local_files(copy.deepcopy(cfg), Path(tmp) / "files")   # e.g. a custom emblem font
            cfg["render"]["device"] = "GPU"
            build_scene(cfg)
            if bpy.context.scene.render.engine == "CYCLES" and bpy.context.scene.cycles.device != "GPU":
                raise RuntimeError("Blender found no GPU in this container; refusing to bill GPU time for a CPU render")
            paths = render_frames(Path(tmp) / "frames", cfg, frames, overwrite=True)
            return {f: p.read_bytes() for f, p in zip(frames, paths)}


def deploy() -> str:
    """Deploy (or update) the app and record which source it runs. Starts no containers.

    The recorded fingerprint is cleared first and set only after the deploy succeeds, so a
    deploy that fails halfway leaves jobs refusing to run rather than trusting an old record."""
    digest = source_hash()
    _write_hash(DEPLOYING)
    with modal.enable_output():
        app.deploy(name=APP_NAME, tag=digest)
    _write_hash(digest)
    return digest


def _write_hash(value: str) -> None:
    import io
    vol = modal.Volume.from_name(META_VOLUME, create_if_missing=True)
    with vol.batch_upload(force=True) as up:
        up.put_file(io.BytesIO(value.encode()), HASH_FILE)


def deployed_hash() -> str | None:
    """The source fingerprint of the deployed app, or None when it was never deployed.

    Kept in a Modal Volume, not a Dict: Dict entries expire after a week without use, and an idle
    app is still deployed."""
    try:
        vol = modal.Volume.from_name(META_VOLUME)
        return b"".join(vol.read_file(HASH_FILE)).decode().strip() or None
    except (modal.exception.NotFoundError, FileNotFoundError):
        return None


def backend(gpu: str = DEFAULT_GPU) -> Backend:
    """A :data:`wavegen.remote.Backend` that sends each batch to the deployed app, on up to
    ``parallel`` containers. Whatever ends the job early (Ctrl-C, SIGTERM, an error) cancels every
    batch not yet finished and stops its containers, so nothing keeps billing after the CLI exits.
    A ``meter`` (:class:`wavegen.remote.SpendMeter`) is checked at every poll; reaching its cap
    ends the job the same way."""

    def call(cfg: dict, batches: list[list[int]], parallel: int, meter=None) -> Iterable[dict[int, bytes]]:
        local = source_hash()                  # every batch checks it against the code it runs on
        try:
            cls = modal.Cls.from_name(APP_NAME, "Renderer")
        except modal.exception.NotFoundError:
            check_deployed(None)
        renderer = cls.with_options(gpu=gpu, max_containers=parallel)()
        print(f"[wavegen] remote: app {APP_NAME}, {len(batches)} batch(es) on up to {parallel} {gpu} GPU(s)",
              flush=True)
        old_term = signal.getsignal(signal.SIGTERM)
        signal.signal(signal.SIGTERM, _raise_interrupt)
        pending = []
        window = max(4, 2 * parallel)          # batches start roughly in order: poll only the oldest
        try:
            for b in batches:
                pending.append(renderer.render.spawn(cfg, b, expect_source=local))
            while pending:
                if meter is not None:
                    meter.check()
                progressed = False
                for fc in list(pending[:window]):
                    try:
                        out = fc.get(timeout=0)
                    except modal.exception.TimeoutError:
                        continue
                    pending.remove(fc)             # finished: never cancelled, even if the caller stops now
                    progressed = True
                    yield out
                if pending and not progressed:
                    time.sleep(POLL_S)
        finally:
            signal.signal(signal.SIGTERM, old_term)
            if pending:
                print(f"[wavegen] remote: cancelling {len(pending)} unfinished batch(es)", flush=True)
                for fc in pending:
                    try:
                        fc.cancel(terminate_containers=True)
                    except Exception as e:                     # keep cancelling the rest
                        print(f"[wavegen] remote: could not cancel {fc.object_id}: {e}", flush=True)

    def preflight():                                     # before the frames folder is touched
        check_gpu(gpu)
        check_deployed(deployed_hash())

    call.preflight = preflight
    call.usd_per_s = usd_per_container_second(gpu)   # unknown GPU: refused here, before any call
    return call


def _raise_interrupt(signum, frame):
    raise KeyboardInterrupt
