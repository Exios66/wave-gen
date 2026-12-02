"""Garden scenery built in code: stone lanterns (tōrō), a stone water basin, boulders.

Each item is modelled one unit tall, standing on z = 0 and centred on the z axis, then placed
under a root empty that moves it to ``at``, turns it ``yaw`` degrees and scales it to
``height``. Stone is mottled granite with moss on its upward faces.
"""
from __future__ import annotations

import math
import random

import bmesh
import bpy
from mathutils import Vector, noise

from . import materials as M
from .util import collection, obj_from_bmesh

TAU = 2 * math.pi


def _lathe(name, profile, steps, col, mat, smooth=False, offset=(0.0, 0.0, 0.0)):
    """Spin a (radius, z) profile, bottom to top, around the z axis. ``steps=6`` is hexagonal."""
    bm = bmesh.new()
    verts = [bm.verts.new((r, 0.0, z)) for r, z in profile]
    edges = [bm.edges.new((a, b)) for a, b in zip(verts, verts[1:])]
    bmesh.ops.spin(bm, geom=verts + edges, cent=(0, 0, 0), axis=(0, 0, 1), dvec=(0, 0, 0),
                   angle=TAU, steps=steps, use_merge=True)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=offset)
    return obj_from_bmesh(name, bm, col, mat, smooth=smooth)


def _rough(bm, seed: int, amount: float, freq: float) -> None:
    """Hew a lathed shape: push each vertex out from the axis by seeded noise (two octaves),
    and tilt and dent its top and bottom so it no longer looks turned."""
    off = Vector((seed * 7.31, seed * 3.17, seed * 5.53))
    for v in bm.verts:
        d = noise.noise(v.co * freq + off) + 0.4 * noise.noise(v.co * freq * 3.1 + off)
        n = Vector((v.co.x, v.co.y, 0.0))
        if n.length > 1e-6:
            v.co += n.normalized() * amount * d * min(1.0, n.length / 0.3)
        v.co.z += 0.5 * amount * noise.noise(Vector((v.co.x, v.co.y, 0.0)) * freq * 0.7 + off) * (v.co.z / 1.0)


def _fit(bm, flatten: float = 1.0) -> None:
    """Scale z by ``flatten``, then make the mesh one unit tall on z = 0, centred on the axis."""
    for v in bm.verts:
        v.co.z *= flatten
    xs, ys, zs = ([getattr(v.co, a) for v in bm.verts] for a in "xyz")
    cx, cy, z0, h = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, min(zs), max(zs) - min(zs)
    for v in bm.verts:
        v.co = Vector(((v.co.x - cx) / h, (v.co.y - cy) / h, (v.co.z - z0) / h))


def _lantern(i, col, stone, pal):
    """A Kasuga-style tōrō: base, post, platform, glowing firebox, upturned roof, jewel."""
    parts = [
        _lathe(f"Scenery.{i}.base", [(0, 0), (0.17, 0), (0.17, 0.05), (0.12, 0.09), (0, 0.09)], 6, col, stone),
        _lathe(f"Scenery.{i}.post", [(0, 0.09), (0.065, 0.09), (0.055, 0.45), (0, 0.45)], 16, col, stone, True),
        _lathe(f"Scenery.{i}.platform", [(0, 0.44), (0.10, 0.44), (0.16, 0.50), (0.16, 0.53), (0, 0.53)], 6, col,
               stone),
        _lathe(f"Scenery.{i}.roof", [(0, 0.71), (0.21, 0.71), (0.27, 0.70), (0.27, 0.73), (0.20, 0.76),
                                     (0.07, 0.86), (0, 0.87)], 6, col, stone),
        _lathe(f"Scenery.{i}.jewel", [(0, 0.86), (0.04, 0.86), (0.035, 0.89), (0.055, 0.93), (0.045, 0.975),
                                      (0, 1.0)], 12, col, stone, True),
    ]
    glow = M.emission("LanternPane", pal["warm_light"], 5.0)
    parts.append(_lathe(f"Scenery.{i}.panes", [(0, 0.53), (0.095, 0.53), (0.095, 0.71), (0, 0.71)], 6, col, glow))
    for k in range(6):                               # the firebox's stone frame, one post per corner
        a = k * TAU / 6
        parts.append(_lathe(f"Scenery.{i}.frame.{k}", [(0, 0.53), (0.018, 0.53), (0.018, 0.71), (0, 0.71)], 4,
                            col, stone, offset=(0.115 * math.cos(a), 0.115 * math.sin(a), 0.0)))
    light = bpy.data.lights.new(f"Scenery.{i}.glow", "POINT")
    light.color = pal["warm_light"]
    light.energy = 6.0
    light.shadow_soft_size = 0.03
    lo = bpy.data.objects.new(f"Scenery.{i}.glow", light)
    lo.location = (0.0, 0.0, 0.62)
    col.objects.link(lo)
    return parts + [lo]


def _basin(i, col, stone, seed):
    """A squat rough stone with a round hollow of dark, still water."""
    bm = bmesh.new()
    prof = [(0, 0), (0.70, 0), (0.86, 0.10), (0.92, 0.45), (0.84, 0.86), (0.72, 1.0), (0.54, 1.0),
            (0.48, 0.92), (0.30, 0.76), (0, 0.74)]
    vs = [bm.verts.new((r, 0.0, z)) for r, z in prof]
    es = [bm.edges.new((a, b)) for a, b in zip(vs, vs[1:])]
    bmesh.ops.spin(bm, geom=vs + es, cent=(0, 0, 0), axis=(0, 0, 1), dvec=(0, 0, 0), angle=TAU, steps=48,
                   use_merge=True)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    _rough(bm, seed, 0.16, 1.7)
    _fit(bm)
    body = obj_from_bmesh(f"Scenery.{i}.stone", bm, col, stone, smooth=True)
    still = M._new("BasinWater")
    mat, nt, out = still
    p = M.principled(nt, (0.01, 0.015, 0.012), 0.03)
    nt.links.new(p.outputs[0], out.inputs["Surface"])
    bm = bmesh.new()
    bmesh.ops.create_circle(bm, cap_ends=True, segments=32, radius=0.47)
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=(0, 0, 0.88))
    water = obj_from_bmesh(f"Scenery.{i}.water", bm, col, mat)
    return [body, water]


def _boulder(i, col, stone, seed):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=3, radius=0.5)
    off = Vector((seed * 1.93, seed * 4.41, seed * 2.67))
    for v in bm.verts:
        v.co *= 1.0 + 0.22 * noise.noise(v.co * 1.6 + off) + 0.06 * noise.noise(v.co * 5.0 + off)
    _fit(bm, flatten=0.65)
    return [obj_from_bmesh(f"Scenery.{i}.stone", bm, col, stone, smooth=True)]


def build(cfg: dict) -> list:
    items = (cfg.get("scenery") or {}).get("objects") or []
    if not items:
        return []
    pal, moss = cfg["palette"], cfg["room"].get("moss") or {}
    col = collection("Scenery")
    stone = M.stone("Stone", pal["stone"])
    M.add_moss(stone, pal["moss"], max(0.35, moss.get("coverage", 0.0)), moss.get("scale", 0.6), top_only=True)
    rng = random.Random(cfg.get("seed", 0))
    roots = []
    for i, item in enumerate(items):
        kind, h = item["kind"], item["height"]
        root = bpy.data.objects.new(f"Scenery.{i}.{kind}", None)
        root.empty_display_size = 0.2
        root.location = item["at"]
        root.rotation_euler = (0.0, 0.0, math.radians(item.get("yaw", 0.0)))
        root.scale = (h, h, h)
        root["kind"] = kind
        col.objects.link(root)
        seed = rng.randrange(1000)
        parts = {"toro_lantern": lambda: _lantern(i, col, stone, pal),
                 "stone_basin": lambda: _basin(i, col, stone, seed),
                 "boulder": lambda: _boulder(i, col, stone, seed)}[kind]()
        for p in parts:
            p.parent = root
        roots.append(root)
    return roots
