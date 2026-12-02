"""Leaf and canopy maths for the garden rooms: a palmate maple leaf, a layered canopy, and
falling leaves as loop-periodic driver expressions.

Pure Python (no Blender), so shapes and motion are tested on their own.
"""
from __future__ import annotations

import math

TAU = 2 * math.pi


def palmate_outline(lobes: int = 7, depth: float = 0.65, points: int = 56,
                    fan: float = 0.72 * math.pi) -> list[tuple[float, float]]:
    """A unit palmate leaf (a Japanese maple's), counter-clockwise, petiole at the origin and
    the middle lobe along +y reaching 1.0. Each lobe is lance-shaped: it leaves the sinus at its
    full width, swells a little, then tapers to a long point. Lobes fan out to ``fan`` radians
    either side and shorten toward the sides; ``depth`` is how far the sinuses cut toward the
    centre (0 = barely lobed, 1 = cut to the petiole)."""
    if lobes < 2:
        raise ValueError("a palmate leaf needs at least two lobes")
    mid = (lobes - 1) / 2
    step = 2 * fan / (lobes - 1)
    half = step / 2
    rs = max(0.06, 1.0 - depth)                     # sinus radius
    rb, w0 = rs * math.cos(half), rs * math.sin(half)   # a lobe's base: the chord between its sinuses
    n = max(4, points // (2 * lobes))

    def at(t, r):                                   # polar, t from +y, counter-clockwise
        return (-r * math.sin(t), r * math.cos(t))

    out = [at(math.pi, 0.12)]                      # the notch where the petiole joins
    for k in range(lobes):
        t = (k - mid) * step
        length = 1.0 - 0.38 * (abs(k - mid) / mid) ** 1.5
        d = (-math.sin(t), math.cos(t))             # along the lobe
        e = (-math.cos(t), -math.sin(t))            # toward increasing angle
        for side, ss in ((-1, [i / n for i in range(n + 1)]), (1, [1 - i / n for i in range(1, n + 1)])):
            for u in ss:
                a = rb + (length - rb) * u
                w = w0 * (1 + 1.5 * u) * (1 - u) ** 1.3
                out.append((d[0] * a + side * e[0] * w, d[1] * a + side * e[1] * w))
    return out


def canopy_leaves(rng, count: int, top: float, spread: float, tiers: int = 4):
    """Where each leaf of a Japanese maple sits: ``[((dx, dy, dz), yaw, tilt), ...]`` relative to
    the top of the trunk. The crown is layered in flattened tiers that droop at their edges,
    within ``spread`` metres sideways and from ``-0.35 * top`` to ``0.15 * top`` in height."""
    lo, hi = -0.35 * top, 0.15 * top
    radii = [spread * (1.0 - 0.18 * j) for j in range(tiers)]
    weight = [r * r for r in radii]
    clusters = [[(rng.uniform(0, TAU), r * math.sqrt(rng.random())) for _ in range(10)] for r in radii]
    out = []
    for _ in range(count):
        j = rng.choices(range(tiers), weights=weight)[0]
        R = radii[j]
        a, d = rng.choice(clusters[j])
        x = d * math.cos(a) + rng.gauss(0, 0.22 * R)
        y = d * math.sin(a) + rng.gauss(0, 0.22 * R)
        r = math.hypot(x, y)
        if r > R:                                   # keep the tier's edge round
            x, y, r = x * R / r, y * R / r, R
        z = lo + (hi - lo) * (j + 0.5) / tiers + rng.gauss(0, 0.04 * top) - 0.10 * top * (r / spread) ** 2
        out.append(((x, y, min(hi, max(lo, z))), rng.uniform(0, TAU), rng.gauss(0.25, 0.2)))
    return out


def _num(v: float) -> str:
    return f"{v:.9f}"                               # never scientific notation: drivers stay simple


def fall_exprs(x: float, y: float, z_top: float, z_water: float, drift: float, cycles: int,
               phase: float, n_frames: int) -> dict[str, str]:
    """Driver expressions for one falling leaf: from (x, y, z_top) down to the water ``cycles``
    times per loop, drifting ``drift`` metres along x, fluttering and spinning. It lands at 92%
    of each fall and sinks (shrinks) over the rest; it grows from nothing at the start, so the
    jump back to the top happens while it is invisible. Frame N+1 equals frame 1."""
    off = (phase / TAU) % 1.0
    s = f"({cycles}*(frame-1)/{n_frames}+{_num(off)})"
    p = f"({s}-floor({s}))"                         # 0..1 through one fall
    drop = z_top - z_water
    return {
        "x": f"{_num(x)}+{_num(drift)}*{p}+0.18*sin({_num(3 * TAU)}*{p}+{_num(phase)})",
        "y": f"{_num(y)}+0.12*cos({_num(2 * TAU)}*{p}+{_num(phase)})",
        "z": f"{_num(z_top)}-{_num(drop)}*min(1,{p}/0.92)",
        "spin": f"{_num(2 * TAU)}*{p}+{_num(phase)}",
        "scale": f"min(1,min({p},1-{p})/0.08)",
    }
