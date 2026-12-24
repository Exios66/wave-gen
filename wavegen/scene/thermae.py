"""The bathhouse kit: a marble colonnade lit from the floor, a glass roof under the stars, pool steps and
loungers, after the great Roman baths.

Everything here is off by default (``room.colonnade``, ``room.glass_roof``, ``room.marble``,
``room.imposts``, ``room.lounge``, ``pool.steps``), so presets that do not ask for it render as before.
"""
from __future__ import annotations

import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

from . import materials as M
from ..frames import loop_frame_count
from ..layout import DAYBED_R, LOUNGER, colonnade_spots, daybed_spots, lounger_spots
from ..loop import circle_expr
from .glow import _hide, _unsampled
from .util import bevel, box, collection, drive, look_at_matrix, obj_from_bmesh, smooth_shade


# ---- stone -------------------------------------------------------------------

def stone(name, color, marble: dict, roughness=0.55):
    """The room's plaster, or with ``marble["amount"]`` above 0 veined, softly polished stone."""
    mat = M.plaster(name, color, roughness)
    amount = marble["amount"]
    if amount <= 0:
        return mat
    nt = mat.node_tree
    p = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    base = p.inputs["Base Color"].links[0].from_socket
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    lines = []
    for label, k, sharp in (("vein", 1.0, 26.0), ("vein.fine", 2.7, 16.0)):
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.name = label
        n.inputs["Scale"].default_value = marble["scale"] * k
        n.inputs["Detail"].default_value = 7.0
        n.inputs["Distortion"].default_value = 1.4
        nt.links.new(geo.outputs["Position"], n.inputs["Vector"])
        fold = M._math(nt, "ABSOLUTE", M._math(nt, "SUBTRACT", n.outputs["Fac"], 0.5))      # a vein runs where it is 0
        lines.append(M._math(nt, "SUBTRACT", 1.0, M._math(nt, "MULTIPLY", fold, sharp), clamp=True))
    cloud = nt.nodes.new("ShaderNodeTexNoise")
    cloud.inputs["Scale"].default_value = marble["scale"] * 1.3
    cloud.inputs["Detail"].default_value = 5.0
    nt.links.new(geo.outputs["Position"], cloud.inputs["Vector"])
    veins = M._math(nt, "ADD", M._math(nt, "MULTIPLY", lines[0], 0.75), M._math(nt, "MULTIPLY", lines[1], 0.3))
    # veins come and go with a cloudy tone in the stone itself
    dark = M._math(nt, "ADD", M._math(nt, "MULTIPLY", veins, cloud.outputs["Fac"]),
                   M._math(nt, "MULTIPLY", M._math(nt, "SUBTRACT", cloud.outputs["Fac"], 0.35, clamp=True), 0.9))
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(M._math(nt, "MULTIPLY", dark, amount, clamp=True), mix.inputs["Factor"])
    nt.links.new(base, mix.inputs["A"])
    mix.inputs["B"].default_value = M._rgb(marble["vein"])
    nt.links.new(mix.outputs["Result"], p.inputs["Base Color"])
    p.inputs["Roughness"].default_value = 0.32
    return mat


def _slabs(name, slabs, col, material, soft=0.02):
    """Stacked square blocks ``(half width, z0, z1)`` around the z axis as one mesh."""
    bm = bmesh.new()
    for half, z0, z1 in slabs:
        _block(bm, (-half, -half, z0), (half, half, z1))
    o = obj_from_bmesh(name, bm, col, material)
    bevel(o, soft, 3, 30)
    return o


def _block(bm, mn, mx, matrix=None):
    ret = bmesh.ops.create_cube(bm, size=1.0)
    m = Matrix.Translation([(a + b) / 2 for a, b in zip(mn, mx)]) @ Matrix.Diagonal([b - a for a, b in zip(mn, mx)] + [1.0])
    bmesh.ops.transform(bm, verts=ret["verts"], matrix=matrix @ m if matrix else m)
    return ret["verts"]


# ---- the colonnade -------------------------------------------------------------

def colonnade(cfg: dict, material) -> None:
    """Square columns on moulded plinths under stepped capitals, each with a lamp in the floor at its foot."""
    co, H = cfg["room"]["colonnade"], cfg["room"]["height"]
    spots = colonnade_spots(cfg)
    if not spots:
        return
    col, r = collection("Architecture"), co["size"] / 2
    first = _slabs("Column.0", [
        (r * 1.36, 0.0, 0.42), (r * 1.24, 0.42, 0.5), (r * 1.12, 0.5, 0.57),       # plinth
        (r, 0.57, H - 0.72),
        (r * 1.1, H - 1.12, H - 1.04),                                             # neck ring
        (r * 1.12, H - 0.74, H - 0.58), (r * 1.26, H - 0.58, H - 0.42),            # capital, stepping out
        (r * 1.42, H - 0.42, H - 0.24), (r * 1.58, H - 0.24, H),
    ], col, material)
    first.location = (*spots[0], 0.0)
    for i, (x, y) in enumerate(spots[1:], 1):
        o = first.copy()                                     # the same mesh and bevel
        o.name = f"Column.{i}"
        o.location = (x, y, 0.0)
        col.objects.link(o)
    up = co["uplight"]
    if up["power"] <= 0:
        return
    lens = _unsampled(M.emission("ColumnUplightLens", up["color"], up["strength"]))
    mid = sum(cfg["pool"]["x"]) / 2
    for i, (x, y) in enumerate(spots):
        toward = 1 if mid > x else -1
        at = (x + toward * (r * 1.36 + 0.13), y)              # on the pool's side of the plinth
        bm = bmesh.new()
        bmesh.ops.create_circle(bm, cap_ends=True, segments=24, radius=0.075)
        d = obj_from_bmesh(f"ColumnUplight.{i}.lens", bm, col, lens)
        d.location = (*at, 0.012)
        d.visible_shadow = False
        L = bpy.data.lights.new(f"ColumnUplight.{i}", "SPOT")
        L.energy, L.color = up["power"], up["color"]
        L.spot_size, L.spot_blend, L.shadow_soft_size = math.radians(95), 1.0, 0.06
        o = bpy.data.objects.new(L.name, L)
        o.location = (*at, 0.05)
        o.rotation_euler = look_at_matrix((0, 0, 0), (-toward * 0.12, 0, 1)).to_euler()     # leaning onto the shaft
        _hide(o)
        collection("Lights").objects.link(o)


def imposts(tag, width, spring, band, proud, face, material) -> None:
    """Stepped capitals on the two piers of one arch, where its curve springs."""
    for side in (-1, 1):
        bm = bmesh.new()
        u = side * (width / 2 + band / 2)
        for grow, z0, z1 in ((0.03, -0.3, -0.24), (0.05, -0.16, -0.08), (0.1, -0.08, 0.0), (0.15, 0.0, 0.09)):
            half, d = band / 2 + grow, proud / 2 + grow
            _block(bm, (u - half, -d, spring + z0), (u + half, d, spring + z1), face)
        o = obj_from_bmesh(f"Impost.{tag}.{'l' if side < 0 else 'r'}", bm, collection("Architecture"), material)
        bevel(o, 0.012, 2, 30)


# ---- the roof and the sky ---------------------------------------------------------

def night_sky(name, high, low, strength, stars, star_strength, n_frames):
    """An evening sky seen from inside a dome: ``low`` near the horizon deepening to ``high`` overhead, with
    stars that each brighten and dim in their own time, once or more per loop."""
    mat, nt, out = M._new(name)
    coord = nt.nodes.new("ShaderNodeTexCoord")
    unit = nt.nodes.new("ShaderNodeVectorMath")
    unit.operation = "NORMALIZE"
    nt.links.new(coord.outputs["Object"], unit.inputs[0])
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(unit.outputs[0], sep.inputs[0])
    sky = nt.nodes.new("ShaderNodeMix")
    sky.data_type = "RGBA"
    sky.inputs["A"].default_value = [c * strength for c in low] + [1.0]
    sky.inputs["B"].default_value = [c * strength for c in high] + [1.0]
    nt.links.new(sep.outputs["Z"], sky.inputs["Factor"])
    cell = nt.nodes.new("ShaderNodeTexVoronoi")
    cell.name = "stars"
    cell.inputs["Scale"].default_value = 42.0
    nt.links.new(unit.outputs[0], cell.inputs["Vector"])
    rnd = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(cell.outputs["Color"], rnd.inputs[0])
    size = M._math(nt, "ADD", 0.035, M._math(nt, "MULTIPLY", M._math(nt, "POWER", rnd.outputs[1], 5.0), 0.06))
    point = M._math(nt, "SUBTRACT", 1.0, M._math(nt, "DIVIDE", cell.outputs["Distance"], size), clamp=True)
    lit = M._math(nt, "LESS_THAN", rnd.outputs[0], stars)
    # sin(t + phase) = sin t cos phase + cos t sin phase, so a star's phase needs no driver of its own
    phase = M._math(nt, "MULTIPLY", rnd.outputs[2], 2 * math.pi)
    wave = []
    for axis, other in (("sin", "COSINE"), ("cos", "SINE")):
        v = nt.nodes.new("ShaderNodeValue")
        v.name = f"twinkle.{axis}"
        drive(nt, f'nodes["{v.name}"].outputs[0].default_value', circle_expr(1.0, 7, n_frames, axis))
        wave.append(M._math(nt, "MULTIPLY", v.outputs[0], M._math(nt, other, phase)))
    twinkle = M._math(nt, "ADD", 0.7, M._math(nt, "MULTIPLY", M._math(nt, "ADD", *wave), 0.3))
    glow = M._math(nt, "MULTIPLY", M._math(nt, "MULTIPLY", point, lit), M._math(nt, "MULTIPLY", twinkle, star_strength))
    add = nt.nodes.new("ShaderNodeMix")
    add.data_type, add.blend_type = "RGBA", "ADD"
    add.inputs["Factor"].default_value = 1.0
    nt.links.new(sky.outputs["Result"], add.inputs["A"])
    nt.links.new(glow, add.inputs["B"])
    e = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(add.outputs["Result"], e.inputs["Color"])
    nt.links.new(e.outputs[0], out.inputs["Surface"])
    return mat


def _bar(bm, a, b, t):
    a, b = Vector(a), Vector(b)
    if (b - a).length < 1e-6:
        return
    m = Matrix.Translation((a + b) / 2) @ (b - a).to_track_quat("Z", "Y").to_matrix().to_4x4()
    _block(bm, (-t / 2, -t / 2, -(b - a).length / 2), (t / 2, t / 2, (b - a).length / 2), m)


def glass_roof(cfg: dict, opening, z: float) -> None:
    """Glazing bars of a hipped roof over ``opening`` (x0, x1, y0, y1) at height ``z``, and the sky beyond.
    The panes themselves are left out: clean glass would only cost render time."""
    gr = cfg["room"]["glass_roof"]
    x0, x1, y0, y1 = opening
    cx, half, top = (x0 + x1) / 2, (x1 - x0) / 2, z + gr["rise"]
    hip = min(half, (y1 - y0) / 2)
    t = gr["bar"]
    bm = bmesh.new()

    def at(x, y):                                            # a point on the roof above plan position (x, y)
        k = min(1.0, (half - abs(x - cx)) / half, (y - y0) / hip, (y1 - y) / hip)
        return (x, y, z + gr["rise"] * k)

    _bar(bm, (cx, y0 + hip, top), (cx, y1 - hip, top), t * 1.8)                     # ridge
    for x in (x0, x1):
        _bar(bm, (x, y0, z), (cx, y0 + hip, top), t * 1.5)                          # hips
        _bar(bm, (x, y1, z), (cx, y1 - hip, top), t * 1.5)
        _bar(bm, (x, y0, z), (x, y1, z), t * 1.8)                                   # eaves
    for y in (y0, y1):
        _bar(bm, (x0, y, z), (x1, y, z), t * 1.8)
    n = max(1, round((y1 - y0) / gr["bay"]))
    for i in range(1, n):                                                          # rafters up both long slopes
        y = y0 + (y1 - y0) * i / n
        reach = half * min(1.0, (y - y0) / hip, (y1 - y) / hip)
        for x, s in ((x0, 1), (x1, -1)):
            _bar(bm, (x, y, z), at(x + s * reach, y), t)
    m = max(2, round(2 * half / gr["bay"]))
    for i in range(1, m):                                                          # and up both hipped ends
        x = x0 + 2 * half * i / m
        reach = hip * (half - abs(x - cx)) / half
        _bar(bm, (x, y0, z), at(x, y0 + reach), t)
        _bar(bm, (x, y1, z), at(x, y1 - reach), t)
    for k in (1 / 3, 2 / 3):                                                       # purlins round the slopes
        ring = [(x0 + half * k, y0 + hip * k), (x1 - half * k, y0 + hip * k),
                (x1 - half * k, y1 - hip * k), (x0 + half * k, y1 - hip * k)]
        for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
            _bar(bm, at(ax, ay), at(bx, by), t * 0.8)
    obj_from_bmesh("GlassRoof", bm, collection("Architecture"), M.plastic("GlassRoofBar", (0.12, 0.2, 0.26), roughness=0.4))

    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=80.0)
    bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    dome = obj_from_bmesh("NightSky", bm, collection("Architecture"), _unsampled(night_sky(
        "NightSky", *gr["sky"], gr["sky_strength"], gr["stars"], gr["star_strength"], loop_frame_count(cfg))), smooth=True)
    dome.location = (cx, (y0 + y1) / 2, 0.0)
    dome.visible_shadow = False
    if gr["moon_power"] > 0:
        L = bpy.data.lights.new("MoonLight", "AREA")
        L.shape, L.size, L.size_y = "RECTANGLE", x1 - x0, y1 - y0
        L.energy, L.color, L.spread = gr["moon_power"], gr["moon_color"], math.radians(110)
        o = bpy.data.objects.new("MoonLight", L)             # an area light faces down by default
        o.location = (cx, (y0 + y1) / 2, z - 0.05)
        _hide(o)
        collection("Lights").objects.link(o)


# ---- the pool's steps and the furniture ----------------------------------------------

def pool_steps(cfg: dict, material) -> None:
    pool = cfg["pool"]
    n = int(pool["steps"])
    if n <= 0:
        return
    (x0, x1), y1, bed, wl = pool["x"], pool["y"][1], -pool["depth"], pool["water_level"]
    cx, half = (x0 + x1) / 2, min(1.3, (x1 - x0) * 0.22)
    for i in range(n):
        top = wl + (bed - wl) * (i + 1) / (n + 1)
        s = box(f"PoolStep.{i}", (cx - half, y1 - 0.34 * (i + 1), bed), (cx + half, y1 - 0.34 * i, top),
                collection("Architecture"), material)
        bevel(s, 0.015, 2)


def lounge(cfg: dict) -> None:
    pal, col = cfg["palette"], collection("Props")
    beds, round_beds = lounger_spots(cfg), daybed_spots(cfg)
    if not beds and not round_beds:
        return
    cloth = M.plastic("Cushion", pal["cushion"], roughness=0.85)
    wood = M.plastic("Wicker", pal["wicker"], roughness=0.5)
    mid = sum(cfg["pool"]["x"]) / 2
    first = None
    for i, (x, y) in enumerate(beds):
        if first is None:
            o = first = _lounger(cloth, wood, col)
        else:
            o = first.copy()                                              # the same mesh and bevel
            col.objects.link(o)
        o.name = f"Lounger.{i}"
        o.location = (x, y, 0.0)
        o.rotation_euler = (0, 0, 0.0 if mid > x else math.pi)            # feet toward the water
    rng = random.Random(cfg["seed"])
    for i, (x, y) in enumerate(round_beds):
        o = _daybed(cloth, wood, col, rng)
        o.name = f"Daybed.{i}"
        o.location = (x, y, 0.0)
        o.rotation_euler = (0, 0, (0.22 if x > mid else -0.22) if len(round_beds) > 1 else 0.0)


def _paint(bm, first: int, slot: int) -> int:
    """Give every face from index ``first`` on material ``slot``; returns the new face count."""
    bm.faces.ensure_lookup_table()
    for f in bm.faces[first:]:
        f.material_index = slot
    return len(bm.faces)


def _lounger(cloth, wood, col):
    """A sun lounger along x, feet toward +x: a dark frame on legs and two wheels, a pad and a raised back."""
    length, w = LOUNGER
    a, b, hinge, h, lean = -length / 2, length / 2, -0.28, 0.3, math.radians(38)
    back = Matrix.Translation((hinge, 0, h)) @ Matrix.Rotation(lean, 4, "Y")
    run = hinge - a
    bm = bmesh.new()
    for s in (-1, 1):
        y = s * (w / 2 - 0.03)
        _block(bm, (a + 0.12, y - 0.025, h - 0.07), (b, y + 0.025, h))                 # rails
        _block(bm, (-run, y - 0.02, -0.02), (0, y + 0.02, 0.02), back)
        _block(bm, (b - 0.14, y - 0.025, 0), (b - 0.09, y + 0.025, h - 0.07))          # front legs
        bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=0.12, radius2=0.12, depth=0.05,
                              matrix=Matrix.Translation((a + 0.3, y, 0.12)) @ Matrix.Rotation(math.pi / 2, 4, "X"))
        _block(bm, (a + 0.28, y - 0.02, 0.12), (a + 0.32, y + 0.02, h - 0.07))
    n = _paint(bm, 0, 1)
    _block(bm, (hinge, -w / 2 + 0.03, h + 0.005), (b - 0.02, w / 2 - 0.03, h + 0.085))
    _block(bm, (-run, -w / 2 + 0.03, 0.025), (0, w / 2 - 0.03, 0.105), back)
    _paint(bm, n, 0)
    o = obj_from_bmesh("Lounger", bm, col, cloth)
    o.data.materials.append(wood)
    bevel(o, 0.012, 2, 40)
    return o


def _daybed(cloth, wood, col, rng):
    """A round wicker shell, high at the back (+y), with a thick pad and scattered pillows."""
    r = DAYBED_R
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=40, v_segments=24, radius=1.0)
    bmesh.ops.transform(bm, verts=bm.verts, matrix=Matrix.Translation((0, 0, 0.5)) @ Matrix.Diagonal((r, r, 0.5, 1)))
    # cut the shell open along a plane that climbs toward the back
    plane_n = Vector((0, -0.62, 1)).normalized()
    geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
    bmesh.ops.bisect_plane(bm, geom=geom, plane_co=(0, 0, 0.55), plane_no=plane_n, clear_outer=True)
    shell = bm.faces[:]
    bmesh.ops.solidify(bm, geom=shell, thickness=0.05)
    n = _paint(bm, 0, 1)
    bmesh.ops.create_cone(bm, cap_ends=True, segments=40, radius1=r * 0.86, radius2=r * 0.9, depth=0.16,
                          matrix=Matrix.Translation((0, -0.02, 0.36)))
    for k in range(5):                                       # pillows along the back
        ang = math.radians(90 + (k - 2) * 34 + rng.uniform(-5, 5))
        at = Vector((math.cos(ang) * r * 0.52, math.sin(ang) * r * 0.52, 0.57 + rng.uniform(-0.02, 0.03)))
        m = (Matrix.Translation(at) @ Matrix.Rotation(ang + math.pi / 2, 4, "Z")
             @ Matrix.Rotation(math.radians(-62 + rng.uniform(-8, 8)), 4, "X") @ Matrix.Rotation(rng.uniform(-0.3, 0.3), 4, "Z"))
        ret = bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=1.0)
        for v in ret["verts"]:                               # a sphere pressed square: plump middle, thin seams
            v.co = Vector((*(math.copysign(abs(c) ** 0.55, c) * 0.2 for c in v.co.xy), v.co.z * 0.085))
        bmesh.ops.transform(bm, verts=ret["verts"], matrix=m)
    _paint(bm, n, 0)
    o = obj_from_bmesh("Daybed", bm, col, cloth)
    o.data.materials.append(wood)
    smooth_shade(o)
    return o
