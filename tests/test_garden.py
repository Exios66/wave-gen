"""Leaf and canopy maths for the garden rooms (no Blender needed)."""
import math
import random

import pytest

from wavegen import garden, loop


def test_a_deshojo_leaf_has_five_pointed_lobes_and_is_symmetric():
    pts = garden.palmate_outline(lobes=5)
    r = [math.hypot(x, y) for x, y in pts]
    peaks = [i for i in range(1, len(r) - 1) if r[i] > r[i - 1] and r[i] > r[i + 1]]
    assert len(peaks) == 5
    assert max(pts, key=lambda p: p[1])[0] == pytest.approx(0.0, abs=1e-6)        # middle lobe on +y
    assert sorted(round(x, 6) for x, _ in pts) == sorted(round(-x, 6) for x, _ in pts)


def test_the_middle_lobe_is_the_longest_and_the_cuts_go_deep():
    pts = garden.palmate_outline(lobes=5, depth=0.6)
    r = [math.hypot(x, y) for x, y in pts]
    assert max(r) == pytest.approx(1.0)
    assert min(r[1:-1]) < 0.5                     # sinuses cut well into the blade


def test_the_outline_runs_counter_clockwise():
    pts = garden.palmate_outline()
    area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1])) / 2
    assert area > 0


def test_canopy_leaves_stay_within_the_spread_and_layer_in_tiers():
    leaves = garden.canopy_leaves(random.Random(1), 600, top=4.0, spread=2.0)
    assert len(leaves) == 600
    assert all(math.hypot(p[0], p[1]) <= 2.0 + 1e-9 and -1.4 <= p[2] <= 0.6 for p, _, _ in leaves)
    heights = sorted(round(p[2], 1) for p, _, _ in leaves)
    assert len(set(heights)) > 5                  # spread through the tiers, not one flat sheet


def test_canopy_leaves_are_seeded():
    a = garden.canopy_leaves(random.Random(7), 50, top=3.0, spread=1.5)
    b = garden.canopy_leaves(random.Random(7), 50, top=3.0, spread=1.5)
    assert a == b


def test_a_falling_leaf_loops_and_vanishes_at_the_wrap():
    e = garden.fall_exprs(1.0, 2.0, 4.0, -0.1, 0.8, cycles=3, phase=0.0, n_frames=360)
    assert set(e) == {"x", "y", "z", "spin", "scale"}
    for k, expr in e.items():
        assert loop.eval_expr(expr, 1) == pytest.approx(loop.eval_expr(expr, 361), abs=1e-6), k
    assert loop.eval_expr(e["scale"], 1) == pytest.approx(0.0, abs=1e-6)
    zs = [loop.eval_expr(e["z"], f) for f in range(1, 121)]                        # one fall
    assert max(zs) <= 4.0 + 1e-6 and min(zs) >= -0.1 - 1e-6 and zs[10] > zs[100]
    assert loop.eval_expr(e["scale"], 60) == pytest.approx(1.0)


def test_falling_leaf_expressions_use_only_simple_functions():
    e = garden.fall_exprs(0.0, 0.0, 3.0, 0.0, 0.5, cycles=2, phase=1.3, n_frames=240)
    allowed = {"frame", "floor", "sin", "cos", "min", "max"}
    import re
    for expr in e.values():
        assert set(re.findall(r"[a-z_]+", expr)) <= allowed, expr
