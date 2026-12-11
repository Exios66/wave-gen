"""Render frames somewhere else (a Modal GPU) and land them in the usual frames folder.

Everything here is plain Python: the GPU side is a *backend*, a callable that takes a resolved
config and a list of frame numbers and returns the image bytes of each. ``modal_app.backend``
is the real one; tests pass a fake. The folder rules are the local ones (``frames.py``): the
same manifest, the same stale check, frames already on disk are never rendered again.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Callable, Iterable

from ..frames import loop_frame_count, part_path, prepare_frames_dir, usable_frame

# (resolved config, batches of frame numbers, how many GPUs may run at once) -> the images of each
# batch, yielded as batches finish (in any order), so finished frames land while the rest render.
# A backend may also carry a ``preflight()`` that raises SystemExit when it can't run the job; it
# is called before the frames folder is touched.
Backend = Callable[[dict, list[list[int]], int], Iterable[dict[int, bytes]]]

TOKEN_VARS = ("MODAL_TOKEN_ID", "MODAL_TOKEN_SECRET")
BUDGET_MINUTES = 5.0                 # a job estimated above this needs --yes
_EXT = {"PNG": "png", "JPEG": "jpg", "OPEN_EXR": "exr"}


def check_tokens() -> None:
    """Stop with a plain message when Modal has no credentials, before any scene work.

    Modal reads a token from the environment or from the file ``modal setup`` writes
    (``~/.modal.toml``, or ``MODAL_CONFIG_PATH``); either will do."""
    if all(os.environ.get(v) for v in TOKEN_VARS) or _saved_token():
        return
    missing = [v for v in TOKEN_VARS if not os.environ.get(v)]
    raise SystemExit(
        f"Modal has no token: run `modal setup`, or set {' and '.join(TOKEN_VARS)} in the environment "
        f"(missing: {', '.join(missing)}). Tokens are at modal.com, Settings > API Tokens.")


def _saved_token() -> bool:
    """Whether the Modal config file holds a profile with both halves of a token."""
    import tomllib
    path = Path(os.environ.get("MODAL_CONFIG_PATH") or Path.home() / ".modal.toml")
    try:
        profiles = tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return False
    return any(isinstance(p, dict) and p.get("token_id") and p.get("token_secret") for p in profiles.values())


APP_NAME = "wave-gen-render"         # the one deployed Modal app every remote job calls into
DEPLOY_CMD = "python -m wavegen remote deploy"


def source_hash(root: Path | None = None) -> str:
    """A fingerprint of the ``wavegen`` Python source, the files the deployed app runs.

    Stored beside the app at deploy time; a job whose working tree hashes differently stops
    instead of rendering with old code."""
    root = Path(root or Path(__file__).resolve().parent.parent)
    h = hashlib.sha256()
    for p in sorted(root.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        h.update(p.relative_to(root).as_posix().encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()[:16]


class SourceMismatch(RuntimeError):
    """Raised inside a remote container whose wavegen code differs from the caller's."""


DEPLOYING = "deploying"               # recorded while a deploy is under way, or after one failed


def check_gpu(gpu: str) -> None:
    """Stop unless ``gpu`` has Modal's form, NAME or NAME:COUNT (COUNT a positive integer).
    Runs before the frames folder is touched; an unknown NAME is caught by Modal itself."""
    name, sep, count = (gpu or "").partition(":")
    if not name.strip() or (sep and not (count.isdigit() and int(count) > 0)):
        raise SystemExit(f"--gpu {gpu!r} is not a GPU type: use a name such as L4, optionally with a count (L4:2)")


def check_deployed(deployed: str | None, local: str | None = None) -> None:
    """Stop unless the deployed app runs this working tree's ``wavegen`` source."""
    local = local or source_hash()
    if deployed == DEPLOYING:
        raise SystemExit(f"the '{APP_NAME}' app is mid-deploy, or its last deploy failed: run `{DEPLOY_CMD}` "
                         "and wait for it to finish")
    if deployed is None:
        raise SystemExit(f"the Modal app '{APP_NAME}' is not deployed yet: run `{DEPLOY_CMD}` once "
                         "(deploying is free; GPUs bill only while a job renders)")
    if deployed != local:
        raise SystemExit(f"the deployed '{APP_NAME}' app runs older wavegen code ({deployed}, this tree is "
                         f"{local}): run `{DEPLOY_CMD}` to update it, then re-run this command")


# config keys that name a file on this machine: (section, ..., key). The remote container gets
# the file's bytes with the config, since it can't see local paths.
LOCAL_FILE_KEYS = [("computer", "emblem", "font")]
_PACKED = "_remote_files"


def pack_local_files(cfg: dict) -> dict:
    """A copy of ``cfg`` carrying the bytes of every local file it names, for a remote container."""
    import copy
    cfg = copy.deepcopy(cfg)
    packed = {}
    for keys in LOCAL_FILE_KEYS:
        node = cfg
        for k in keys[:-1]:
            node = node.get(k) or {}
        path = node.get(keys[-1])
        if not path:
            continue
        p = Path(path).expanduser()
        if not p.is_file():
            raise SystemExit(f"{'.'.join(keys)} names {path}, which is not a file on this machine")
        packed[".".join(keys)] = (p.name, p.read_bytes())
    if packed:
        cfg[_PACKED] = packed
    return cfg


def unpack_local_files(cfg: dict, into: Path) -> dict:
    """Inside the container: write the packed files under ``into`` and point ``cfg`` at them."""
    packed = cfg.pop(_PACKED, None) or {}
    for i, (dotted, (name, data)) in enumerate(sorted(packed.items())):
        dest = Path(into) / str(i) / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        *path, key = dotted.split(".")
        node = cfg
        for k in path:
            node = node[k]
        node[key] = str(dest)
    return cfg


def batches(frames: list[int], size: int) -> list[list[int]]:
    """``frames`` in order, in contiguous batches of at most ``size``: one GPU call each."""
    size = max(1, size)
    return [frames[i:i + size] for i in range(0, len(frames), size)]


def estimate_gpu_minutes(n_frames: int, cfg: dict, seconds_per_pixel_sample: float = 1.0e-7) -> float:
    """A deliberately simple cost model: time grows with pixels x samples. About 20 s for a
    1080p, 96-sample frame on an L4; printed with every job so it can be sanity-checked."""
    r = cfg["render"]
    w, h = r["resolution"]
    pct = r.get("percentage", 100) / 100
    return n_frames * w * h * pct * pct * r["samples"] * seconds_per_pixel_sample / 60


def render_frames_remote(out_dir, cfg: dict, frames: list[int] | None, backend: Backend, shards: int = 1,
                         batch: int = 8, overwrite: bool = False, budget_minutes: float = BUDGET_MINUTES,
                         confirmed: bool = False) -> list[Path]:
    """Render ``frames`` (None = the whole loop) through ``backend`` into ``out_dir``, on up to
    ``shards`` GPUs at once, ``batch`` frames per call.

    Frames already in the folder are kept, so a resumed job bills only what is missing. A job
    estimated above ``budget_minutes`` of GPU time stops unless ``confirmed``.
    """
    out_dir = Path(out_dir).resolve()
    if frames is None:
        frames = list(range(1, loop_frame_count(cfg) + 1))
    ext = _EXT.get(cfg["render"].get("format", "PNG"), "png")
    path = {f: out_dir / f"frame_{f:05d}.{ext}" for f in frames}
    # Every check that can stop the job runs before the folder is touched, so --overwrite never
    # deletes frames for a job that then refuses to start.
    todo = list(frames) if overwrite else [f for f in frames if not usable_frame(path[f])]
    minutes = estimate_gpu_minutes(len(todo), cfg)
    if todo:
        print(f"[wavegen] remote: {len(todo)} frame(s) to render, about {minutes:.1f} GPU-minutes", flush=True)
    if minutes > budget_minutes and not confirmed:
        raise SystemExit(f"this job is about {minutes:.1f} GPU-minutes ({len(todo)} frames), over the "
                         f"{budget_minutes:g}-minute budget; pass --yes to run it")
    sent = pack_local_files(cfg)                         # a missing local file stops here
    preflight = getattr(backend, "preflight", None)      # e.g. is the deployed app current?
    if todo and preflight:
        preflight()
    prepare_frames_dir(out_dir, cfg, overwrite)          # refuses a stale folder before any GPU call
    if not todo:
        return [path[f] for f in frames]
    want = set(todo)
    for images in backend(sent, batches(todo, batch), max(1, shards)):
        for f, data in images.items():
            if f not in want:
                raise RuntimeError(f"the remote render returned frame {f}, which was not asked for")
            want.discard(f)
            part = part_path(path[f])
            try:
                part.write_bytes(data)
                part.replace(path[f])
            finally:
                part.unlink(missing_ok=True)
            print(f"[wavegen] frame {f} -> {path[f].name}", flush=True)
    if want:
        raise RuntimeError(f"the remote render returned no image for frame {', '.join(map(str, sorted(want)))}")
    return [path[f] for f in frames]
