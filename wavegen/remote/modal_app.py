"""Render wave-gen frames on Modal GPUs. Imported only for ``--remote modal``.

    pip install -e '.[modal]'
    modal setup                    # or MODAL_TOKEN_ID / MODAL_TOKEN_SECRET from modal.com, Settings > API Tokens
    python -m wavegen still --remote modal --preset poolrooms -o out/still.png

The container runs the same ``bpy`` 5.3 wheel as local renders and gets the local ``wavegen``
package added as source on every run, so it renders the working tree as it is. It receives the
fully resolved config, so private presets and ``--set`` overrides need no extra plumbing.
"""
from __future__ import annotations

from typing import Iterable

import modal

from . import Backend

DEFAULT_GPU = "L4"

image = (
    modal.Image.debian_slim(python_version="3.13")
    .apt_install("libegl1", "libgl1-mesa-dri", "libxi6", "libxkbcommon0", "libsm6", "libxrender1",
                 "libxxf86vm1", "libxfixes3", "ffmpeg")
    .pip_install("bpy==5.3.0", "numpy>=1.24")
    .env({"WAVEGEN_CACHE": "/tmp/wavegen-cache"})
    .add_local_python_source("wavegen")
)
app = modal.App("wave-gen-render", image=image)


@app.cls(gpu=DEFAULT_GPU, timeout=3600, scaledown_window=60)
class Renderer:
    @modal.method()
    def render(self, cfg: dict, frames: list[int]) -> dict[int, bytes]:
        import copy
        import tempfile
        from pathlib import Path

        import bpy

        from wavegen.scene import build_scene, render_frames

        cfg = copy.deepcopy(cfg)
        cfg["render"]["device"] = "GPU"
        build_scene(cfg)
        if bpy.context.scene.render.engine == "CYCLES" and bpy.context.scene.cycles.device != "GPU":
            raise RuntimeError("Blender found no GPU in this container; refusing to bill GPU time for a CPU render")
        with tempfile.TemporaryDirectory() as tmp:
            paths = render_frames(Path(tmp) / "frames", cfg, frames, overwrite=True)
            return {f: p.read_bytes() for f, p in zip(frames, paths)}


def backend(gpu: str = DEFAULT_GPU) -> Backend:
    """A :data:`wavegen.remote.Backend` that renders each batch in its own Modal container."""

    def call(cfg: dict, batches: list[list[int]], parallel: int) -> Iterable[dict[int, bytes]]:
        renderer = Renderer.with_options(gpu=gpu, max_containers=parallel)()
        with modal.enable_output(), app.run():
            yield from renderer.render.map([cfg] * len(batches), batches, order_outputs=False)

    return call
