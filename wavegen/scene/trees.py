"""Japanese maples ('Deshojo': scarlet leaves) with leaves falling onto the pool and floating on it.

Each tree is a bark trunk that splits into arching limbs under a layered crown of small palmate
leaves, all parented to an empty at its foot that sways like the potted plants. Falling leaves
are driven by loop-periodic simple expressions (``garden.fall_exprs``), so they need no Python
at render time and frame N+1 equals frame 1.
"""
from __future__ import annotations

import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

from . import materials as M
from ..frames import loop_frame_count
from ..garden import canopy_leaves, fall_exprs, palmate_outline
from ..layout import reach_inside
from ..loop import cycles_for, periodic_expr
from .nature import _bezier, _tube, leaf_material
from .util import collection, drive, obj_from_bmesh

TAU = 2 * math.pi
LEAF_SIZE = (0.09, 0.14)      # across, metres: a little larger than life, so the crown reads at distance
SPRAY = 4                     # leaves around each point of the crown
OUTLINE = palmate_outline(7, points=56)


def _leaf(bm, size: float, matrix: Matrix) -> None:
    """One flat palmate leaf, ``size`` across, cupped slightly along its midrib."""
    vs = [bm.verts.new(matrix @ Vector((x * size, y * size, 0.12 * size * x * x))) for x, y in OUTLINE]
    bm.faces.new(vs)


def _leaf_mesh(name: str, size: float):
    bm = bmesh.new()
    _leaf(bm, size, Matrix.Translation((0.0, -0.4 * size, 0.0)))   # pivot near the leaf's centre
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def _crown(cfg, x, y, height, rng):
    """(z_c, [(dx, dy, dz), yaw, tilt]) for one crown, every leaf clipped inside the walls."""
    tr = cfg["nature"]["trees"]
    z_c = height * 0.85 - 0.05                      # canopy_leaves reaches 0.15 * height above this
    out = []
    for (dx, dy, dz), yaw, tilt in canopy_leaves(rng, tr["leaves"], height, tr["spread"]):
        r = math.hypot(dx, dy)
        if r > 1e-6:
            allowed = reach_inside(cfg, x, y, math.atan2(dy, dx), r, 0.15 + 0.2)
            dx, dy = dx * allowed / r, dy * allowed / r
        out.append(((dx, dy, z_c + dz), yaw, tilt))
    return z_c, out


def _wood(x, y, height, spread, rng, cfg):
    """Trunk with a slight lean, splitting at 45% of the height into 4-6 arching limbs."""
    bm = bmesh.new()
    lean = rng.uniform(0, TAU)
    split = (0.18 * math.cos(lean), 0.18 * math.sin(lean), 0.45 * height)
    _tube(bm, _bezier((0, 0, 0.0), (0.02 * math.cos(lean), 0.02 * math.sin(lean), 0.25 * height), split, 10),
          lambda t: 0.11 - 0.04 * t + 0.05 * max(0.0, 1 - 8 * t))   # a little root flare
    limbs = rng.randint(4, 6)
    for k in range(limbs):
        a = lean + TAU * k / limbs + rng.uniform(-0.4, 0.4)
        reach = reach_inside(cfg, x, y, a, spread * rng.uniform(0.45, 0.7), 0.4)
        tip = (reach * math.cos(a), reach * math.sin(a), height * rng.uniform(0.66, 0.78))
        mid = (split[0] + 0.35 * (tip[0] - split[0]), split[1] + 0.35 * (tip[1] - split[1]),
               tip[2] + 0.08 * height)
        _tube(bm, _bezier(split, mid, tip, 10), lambda t: 0.065 - 0.05 * t)
        for _ in range(2):                          # twigs fanning out toward the crown's edge
            b = a + rng.uniform(-0.7, 0.7)
            far = reach_inside(cfg, x, y, b, spread * rng.uniform(0.75, 0.95), 0.4)
            end = (far * math.cos(b), far * math.sin(b), tip[2] + rng.uniform(-0.15, 0.25) * height * 0.3)
            _tube(bm, _bezier(tip, ((tip[0] + end[0]) / 2, (tip[1] + end[1]) / 2, max(tip[2], end[2]) + 0.1), end, 6),
                  lambda t: 0.018 - 0.012 * t)
    return bm


def _pool_spot(cfg, rng, margin: float):
    """A random point on open water: inside the pool, clear of the notch's step."""
    pool = cfg["pool"]
    (x0, x1), (y0, y1) = pool["x"], pool["y"]
    nw, nd = pool.get("notch") or (0.0, 0.0)
    for _ in range(1000):
        px, py = rng.uniform(x0 + margin, x1 - margin), rng.uniform(y0 + margin, y1 - margin)
        if not (nw and nd and px < x0 + nw + margin and py > y1 - nd - margin):
            return px, py
    return (x0 + x1) / 2, (y0 + y1) / 2


def _toward_pool(cfg, x, y, margin: float):
    """The open-water point closest to (x, y)."""
    pool = cfg["pool"]
    (x0, x1), (y0, y1) = pool["x"], pool["y"]
    px, py = min(max(x, x0 + margin), x1 - margin), min(max(y, y0 + margin), y1 - margin)
    nw, nd = pool.get("notch") or (0.0, 0.0)
    if nw and nd and px < x0 + nw + margin and py > y1 - nd - margin:
        py = y1 - nd - margin
    return px, py


def build(cfg: dict) -> None:
    tr, pal, pool = cfg["nature"]["trees"], cfg["palette"], cfg["pool"]
    col = collection("Nature")
    n = loop_frame_count(cfg)
    loop_s = cfg["render"]["seconds"]
    leaves_mat = leaf_material("MapleLeaf", pal["maple_leaf"])
    bark = M.dark("MapleBark", (0.075, 0.055, 0.045), 0.85)
    sway_cyc = cycles_for(tr["sway_period"], loop_s)
    crowns = []
    for i, (x, y, height) in enumerate(tr["spots"]):
        rng = random.Random(cfg["seed"] * 211 + i)
        root = bpy.data.objects.new(f"Maple.{i}", None)
        root.location = (x, y, 0.0)
        root["kind"] = tr["kind"]
        col.objects.link(root)
        wood = obj_from_bmesh(f"Maple.{i}.wood", _wood(x, y, height, tr["spread"], rng, cfg), col, bark, smooth=True)
        z_c, crown = _crown(cfg, x, y, height, rng)
        bm = bmesh.new()
        for (dx, dy, dz), yaw, tilt in crown:
            for _ in range(SPRAY):
                ox, oy, oz = rng.gauss(0, 0.07), rng.gauss(0, 0.07), rng.gauss(0, 0.03)
                m = (Matrix.Translation((dx + ox, dy + oy, min(dz + oz, height - 0.08))) @
                     Matrix.Rotation(yaw + rng.uniform(-0.6, 0.6), 4, "Z") @
                     Matrix.Rotation(tilt + rng.gauss(0, 0.25), 4, "X"))
                _leaf(bm, rng.uniform(*LEAF_SIZE), m)
        leaves = obj_from_bmesh(f"Maple.{i}.leaves", bm, col, leaves_mat)
        for part in (wood, leaves):
            part.parent = root
        if tr["sway"] > 0:
            for axis in (0, 1):
                drive(root, "rotation_euler", periodic_expr(0.0, tr["sway"], sway_cyc + axis,
                                                            rng.uniform(0, TAU), n), axis)
        crowns.append((x, y, z_c, height))
    if not crowns:
        return
    rng = random.Random(cfg["seed"] * 977 + 3)
    water = pool["water_level"] + 0.004
    fall_cnt, float_cnt = tr["falling"]["count"], tr["floating"]["count"]
    mesh = _leaf_mesh("MapleLooseLeaf", 0.11) if fall_cnt or float_cnt else None
    cycles = cycles_for(tr["falling"]["period"], loop_s)
    for k in range(fall_cnt):
        x, y, z_c, height = rng.choice(crowns)
        a, r = rng.uniform(0, TAU), tr["spread"] * math.sqrt(rng.random()) * 0.8
        sx, sy = x + r * math.cos(a), y + r * math.sin(a)
        lx, ly = _toward_pool(cfg, sx + rng.uniform(-0.6, 0.6), sy, 0.35)
        lx, ly = (lx + rng.uniform(-0.3, 0.3), ly + rng.uniform(-0.3, 0.3))
        lx, ly = _toward_pool(cfg, lx, ly, 0.35)
        drift = rng.uniform(0.25, 0.8) * (1 if lx >= sx else -1)
        ex = fall_exprs(lx - drift, ly, z_c - 0.25 * height * rng.random(), water, drift,
                        cycles, rng.uniform(0, TAU), n)
        o = bpy.data.objects.new(f"MapleFall.{k}", mesh)
        if not o.data.materials:
            o.data.materials.append(leaves_mat)
        o.rotation_euler.x = rng.uniform(0.2, 0.9)
        col.objects.link(o)
        for axis, key in enumerate("xyz"):
            drive(o, "location", ex[key], axis)
            drive(o, "scale", ex["scale"], axis)
        drive(o, "rotation_euler", ex["spin"], 2)
    bob = cycles_for(6.0, loop_s)
    for k in range(float_cnt):
        px, py = _pool_spot(cfg, rng, 0.3)
        o = bpy.data.objects.new(f"MapleFloat.{k}", mesh)
        if not o.data.materials:
            o.data.materials.append(leaves_mat)
        o.location = (px, py, water)
        col.objects.link(o)
        ph = rng.uniform(0, TAU)
        drive(o, "location", periodic_expr(water, 0.002, bob, ph, n), 2)
        drive(o, "rotation_euler", periodic_expr(rng.uniform(0, TAU), 0.25, max(1, bob // 2), ph, n), 2)
