"""Render frames somewhere else (a Modal GPU) and land them in the usual frames folder.

Everything here is plain Python: the GPU side is a *backend*, a callable that takes a resolved
config and a list of frame numbers and returns the image bytes of each. ``modal_app.backend``
is the real one; tests pass a fake. The folder rules are the local ones (``frames.py``): the
same manifest, the same stale check, frames already on disk are never rendered again.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from ..frames import loop_frame_count, part_path, prepare_frames_dir, usable_frame

Backend = Callable[[dict, list[int]], dict[int, bytes]]

TOKEN_VARS = ("MODAL_TOKEN_ID", "MODAL_TOKEN_SECRET")
BUDGET_MINUTES = 5.0                 # a job estimated above this needs --yes
_EXT = {"PNG": "png", "JPEG": "jpg", "OPEN_EXR": "exr"}


def check_tokens() -> None:
    """Stop with a plain message when Modal has no credentials, before any scene work."""
    missing = [v for v in TOKEN_VARS if not os.environ.get(v)]
    if missing:
        raise SystemExit(
            f"Modal needs {' and '.join(TOKEN_VARS)} in the environment (missing: {', '.join(missing)}). "
            "Create a token at modal.com (Settings > API Tokens) and add both as environment variables.")


def shard(frames: list[int], n: int) -> list[list[int]]:
    """Up to ``n`` contiguous, non-empty, near-equal chunks of ``frames``, in order."""
    n = max(1, min(n, len(frames)))
    size, extra = divmod(len(frames), n)
    out, i = [], 0
    for k in range(n):
        j = i + size + (1 if k < extra else 0)
        if j > i:
            out.append(frames[i:j])
        i = j
    return out


def estimate_gpu_minutes(n_frames: int, cfg: dict, seconds_per_pixel_sample: float = 1.0e-7) -> float:
    """A deliberately simple cost model: time grows with pixels x samples. About 20 s for a
    1080p, 96-sample frame on an L4; printed with every job so it can be sanity-checked."""
    r = cfg["render"]
    w, h = r["resolution"]
    pct = r.get("percentage", 100) / 100
    return n_frames * w * h * pct * pct * r["samples"] * seconds_per_pixel_sample / 60


def render_frames_remote(out_dir, cfg: dict, frames: list[int] | None, backend: Backend, shards: int = 1,
                         overwrite: bool = False, budget_minutes: float = BUDGET_MINUTES,
                         confirmed: bool = False) -> list[Path]:
    """Render ``frames`` (None = the whole loop) through ``backend`` into ``out_dir``.

    Frames already in the folder are kept, so a resumed job bills only what is missing. A job
    estimated above ``budget_minutes`` of GPU time stops unless ``confirmed``.
    """
    out_dir = Path(out_dir).resolve()
    prepare_frames_dir(out_dir, cfg, overwrite)          # refuses a stale folder before any GPU call
    if frames is None:
        frames = list(range(1, loop_frame_count(cfg) + 1))
    ext = _EXT.get(cfg["render"].get("format", "PNG"), "png")
    path = {f: out_dir / f"frame_{f:05d}.{ext}" for f in frames}
    todo = [f for f in frames if not usable_frame(path[f])]
    minutes = estimate_gpu_minutes(len(todo), cfg)
    if todo:
        print(f"[wavegen] remote: {len(todo)} frame(s) to render, about {minutes:.1f} GPU-minutes", flush=True)
    if minutes > budget_minutes and not confirmed:
        raise SystemExit(f"this job is about {minutes:.1f} GPU-minutes ({len(todo)} frames), over the "
                         f"{budget_minutes:g}-minute budget; pass --yes to run it")
    for chunk in shard(todo, shards):
        images = backend(cfg, chunk)
        for f in chunk:
            if f not in images:
                raise RuntimeError(f"the remote render returned no image for frame {f}")
            part = part_path(path[f])
            try:
                part.write_bytes(images[f])
                part.replace(path[f])
            finally:
                part.unlink(missing_ok=True)
            print(f"[wavegen] frame {f} -> {path[f].name}", flush=True)
    return [path[f] for f in frames]
