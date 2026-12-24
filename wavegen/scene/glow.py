"""Light as architecture: lamps under the water, neon round the arches, a sunset in an alcove.

Everything here is off by default (``lights.pool_lamps``, ``lights.neon``, ``lights.sunset``), so
presets that do not ask for it render exactly as before.
"""
from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Vector

from . import materials as M
from .util import collection, look_at_matrix, obj_from_bmesh


def pool_lamps(cfg: dict) -> None:
    """Round lamps along the pool's two long walls, just proud of the tile, shining across the water.

    The lens is what the camera sees; the light itself is a disc light, so it samples cleanly. Light
    leaving the water passes the surface's ``pool.shimmer`` web on its way to the walls."""
    pl, pool = cfg["lights"]["pool_lamps"], cfg["pool"]
    if pl["power"] <= 0:
        return
    (x0, x1), (y0, y1) = pool["x"], pool["y"]
    nw, nd = pool["notch"] or (0.0, 0.0)
    z = pool["water_level"] - pl["depth"]
    n = int(pl["per_side"])
    col, lights = collection("Architecture"), collection("Lights")
    lenses = [_unsampled(M.emission(f"PoolLampLens.{k}", c, pl["strength"])) for k, c in enumerate(pl["colors"])]
    for side, x, into, far in (("left", x0, 1, y1 - (nd if nw else 0.0)), ("right", x1, -1, y1)):
        for i in range(n):
            y = y0 + (far - y0) * (i + 0.5) / n
            k = i % len(pl["colors"])
            bm = bmesh.new()
            bmesh.ops.create_circle(bm, cap_ends=True, segments=32, radius=pl["radius"])
            lens = obj_from_bmesh(f"PoolLamp.{side}.{i}.lens", bm, col, lenses[k])
            lens.location = (x + into * 0.02, y, z)
            lens.rotation_euler = look_at_matrix((0, 0, 0), (into, 0, 0)).to_euler()
            lens.visible_shadow = False
            L = bpy.data.lights.new(f"PoolLamp.{side}.{i}", "AREA")
            L.shape, L.size = "DISK", 2 * pl["radius"]
            L.energy, L.color = pl["power"], pl["colors"][k]
            o = bpy.data.objects.new(L.name, L)
            o.location = (x + into * 0.03, y, z)
            o.rotation_euler = lens.rotation_euler
            _hide(o)
            lights.objects.link(o)


def neon_arch(cfg: dict, wall: str, centre: float, face, into, surround_depth: float, outline, band: float) -> None:
    """A glowing tube round one arch, floating just off the wall outside its moulding.

    ``outline(o)`` is the arch's outline grown by ``o`` metres, in the plane that ``face`` places on the wall."""
    ne = cfg["lights"]["neon"]
    if wall not in ne["walls"]:
        return
    done = sum(1 for o in collection("Architecture").objects if o.name.startswith(f"Neon.{wall}."))
    k = done % len(ne["colors"])
    r = ne["radius"]
    pts = outline(band + ne["offset"])
    floor = 0.06 + r
    path = [(pts[1][0], floor), *pts[2:], (pts[0][0], floor)]        # up one side, over, down the other: open at the floor
    off = Vector(into) * -(surround_depth / 2 + r + 0.02)
    cu = bpy.data.curves.new(f"Neon.{wall}.{centre:.1f}", "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution, cu.use_fill_caps = "3D", r, 3, True
    sp = cu.splines.new("POLY")
    sp.points.add(len(path) - 1)
    for p, (u, v) in zip(sp.points, path):
        p.co = (*(face @ Vector((u, 0.0, v)) + off), 1.0)
    name = f"NeonTube.{wall}.{k}"
    mat = bpy.data.materials.get(name) if done >= len(ne["colors"]) else None
    cu.materials.append(mat or M.emission(name, ne["colors"][k], ne["strength"]))
    o = bpy.data.objects.new(cu.name, cu)
    o.visible_shadow = False
    collection("Architecture").objects.link(o)


def sunset(cfg: dict, centre: float, back: float, half: float, top: float) -> bool:
    """The setting sun, if this is the arch it stands in: a disc against the alcove's back wall
    (at y = ``back``; ``half`` its half width, ``top`` its height). Returns whether it was built."""
    su, room = cfg["lights"]["sunset"], cfg["room"]
    if su["arch"] is None:
        return False
    from .architecture import _spread
    if abs(_spread(room["width"], room["back_arches"])[su["arch"]] - centre) > 1e-6:
        return False
    bm = bmesh.new()
    bmesh.ops.create_circle(bm, cap_ends=True, segments=96, radius=1.0)
    disc = obj_from_bmesh("Sunset", bm, collection("Architecture"), _unsampled(
        M.sunset("Sunset", su["top"], su["bottom"], su["strength"], int(su["slits"]))))
    disc.location = (centre, back - 0.12, su["height"])
    disc.rotation_euler = (math.radians(90), 0.0, 0.0)         # its face toward the room, local y up
    disc.scale = (su["radius"], su["radius"], 1.0)
    disc.visible_shadow = False
    if su["sky"]:
        bm = bmesh.new()
        bm.faces.new([bm.verts.new((centre + u * half, back - 0.02, v * top)) for u, v in ((-1, 0), (1, 0), (1, 1), (-1, 1))])
        obj_from_bmesh("SunsetSky", bm, collection("Architecture"),
                       _unsampled(M.sky_gradient("SunsetSky", *su["sky"], top)))
    L = bpy.data.lights.new("SunsetLight", "AREA")
    L.shape, L.size, L.energy = "DISK", 2 * su["radius"], su["power"]
    L.color = [(a + b) / 2 for a, b in zip(su["top"], su["bottom"])]
    lamp = bpy.data.objects.new("SunsetLight", L)
    lamp.location = (centre, back - 0.2, su["height"])
    lamp.rotation_euler = look_at_matrix((0, 0, 0), (0, -1, 0)).to_euler()
    _hide(lamp)
    collection("Lights").objects.link(lamp)
    return True


def _hide(light) -> None:
    """The glowing disc beside it is seen instead of the light itself."""
    light.visible_camera = light.visible_glossy = light.visible_transmission = False


def _unsampled(mat):
    """Seen and reflected, but never sampled as a light: the real light beside it does the work."""
    mat.cycles.emission_sampling = "NONE"
    return mat
