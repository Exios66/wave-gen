"""Render frames somewhere else (a Modal GPU) and land them in the usual frames folder.

Everything here is plain Python: the GPU side is a *backend*, a callable that takes a resolved
config and a list of frame numbers and returns the image bytes of each. ``modal_app.backend``
is the real one; tests pass a fake. The folder rules are the local ones (``frames.py``): the
same manifest, the same stale check, frames already on disk are never rendered again.
"""
from __future__ import annotations

import hashlib
import os
import time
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
DEFAULT_MAX_USD = 1.00               # --max-usd: no remote job may spend more than this, worst case

# Modal list prices in USD per second (modal.com/pricing, read 2026-12-11). Update them when Modal's
# prices change: the spending cap is only as good as these numbers.
GPU_USD_PER_S = {
    "T4": 0.000150, "L4": 0.000206, "A10": 0.000275, "A10G": 0.000275, "L40S": 0.000553,
    "A100": 0.000608, "A100-40GB": 0.000608, "A100-80GB": 0.000747,
    "H100": 0.001192, "H200": 0.001386, "B200": 0.002081,
}
CPU_USD_PER_CORE_S = 0.0000131      # per physical core
MEM_USD_PER_GIB_S = 0.00000222
# Modal bills CPU and memory on top of the GPU, at the higher of request and use. The render
# container is capped at these (request, limit) pairs, so the limits bound what a second can cost.
CONTAINER_CPU = (2.0, 4.0)           # cores; a plaza render peaks at 2.4 GiB, so memory is generous
CONTAINER_MEM_MIB = (4096, 16384)
COLD_START_S = 90                    # image, bpy and first scene build, before a container renders
SCALEDOWN_S = 60                     # a container idles this long after its last batch, still billed


def usd_per_container_second(gpu: str) -> float:
    """The most one render container on ``gpu`` (Modal's NAME or NAME:COUNT) can cost per second."""
    name, _, count = (gpu or "").partition(":")
    price = GPU_USD_PER_S.get(name.strip().upper())
    if price is None:
        raise SystemExit(f"no price for GPU {gpu!r}, so its spending can't be capped; "
                         f"use one of {', '.join(GPU_USD_PER_S)}")
    n = int(count) if count.isdigit() and int(count) > 0 else 1
    return (n * price + CONTAINER_CPU[1] * CPU_USD_PER_CORE_S
            + CONTAINER_MEM_MIB[1] / 1024 * MEM_USD_PER_GIB_S)


def worst_case_usd(work_seconds: float, usd_per_s: float, slots: int) -> float:
    """What a job can cost at most: its render time plus, for every container, a cold start and
    the idle tail before it scales down."""
    return (work_seconds + slots * (COLD_START_S + SCALEDOWN_S)) * usd_per_s


class SpendCapReached(SystemExit):
    """Raised mid-job when the worst-case spend reaches the cap; the backend then cancels the rest."""


class SpendMeter:
    """A running upper bound on what a job has spent: every container slot is charged for all the
    wall time since the job started (busy, cold-starting or idle), plus the idle tail it may still
    bill after the job stops. Real spend can only be lower."""

    def __init__(self, cap_usd: float, usd_per_s: float, slots: int, clock=time.monotonic):
        self.cap, self.rate, self.slots, self.clock = cap_usd, usd_per_s, max(1, slots), clock
        self.t0 = clock()

    def bound(self) -> float:
        return ((self.clock() - self.t0) * self.slots + self.slots * SCALEDOWN_S) * self.rate

    def check(self) -> None:
        spent = self.bound()
        if spent >= self.cap:
            raise SpendCapReached(f"stopped at the ${self.cap:.2f} spending cap (worst case so far "
                                  f"${spent:.2f})")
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
                         confirmed: bool = False, max_usd: float = DEFAULT_MAX_USD,
                         clock=time.monotonic) -> list[Path]:
    """Render ``frames`` (None = the whole loop) through ``backend`` into ``out_dir``, on up to
    ``shards`` GPUs at once, ``batch`` frames per call.

    Frames already in the folder are kept, so a resumed job bills only what is missing. A job
    estimated above ``budget_minutes`` of GPU time stops unless ``confirmed``.

    A backend with a ``usd_per_s`` price is held to ``max_usd``: a job whose worst case is over it
    never starts, and a :class:`SpendMeter` stops a running one when its worst-case spend reaches
    it (the frames that landed are kept).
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
    jobs = batches(todo, batch)
    slots = max(1, min(max(1, shards), len(jobs)))
    rate = getattr(backend, "usd_per_s", None)
    if todo and rate is not None:
        worst = worst_case_usd(minutes * 60, rate, slots)
        print(f"[wavegen] remote: at most ${worst:.2f} on {slots} container(s) (cap ${max_usd:.2f})", flush=True)
        if worst > max_usd:
            raise SystemExit(f"this job could cost up to ${worst:.2f}, over the ${max_usd:.2f} cap; "
                             f"pass --max-usd {worst:.2f} or more to allow it")
    sent = pack_local_files(cfg)                         # a missing local file stops here
    preflight = getattr(backend, "preflight", None)      # e.g. is the deployed app current?
    if todo and preflight:
        preflight()
    prepare_frames_dir(out_dir, cfg, overwrite)          # refuses a stale folder before any GPU call
    if not todo:
        return [path[f] for f in frames]
    want = set(todo)
    metered = {} if rate is None else {"meter": SpendMeter(max_usd, rate, slots, clock)}
    run = backend(sent, jobs, max(1, shards), **metered)
    try:
        for images in run:
            _land(images, want, path)
    except SpendCapReached as e:
        kept = len(todo) - len(want)
        raise SpendCapReached(f"{e}; {kept} frame(s) landed and are kept. Re-run with a higher "
                              f"--max-usd to render the other {len(want)}") from None
    if want:
        raise RuntimeError(f"the remote render returned no image for frame {', '.join(map(str, sorted(want)))}")
    return [path[f] for f in frames]


def _land(images: dict[int, bytes], want: set[int], path: dict[int, Path]) -> None:
    """Write one batch's images into the frames folder (part file, then rename)."""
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
