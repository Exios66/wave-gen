"""The rain plaza: an outdoor courtyard of brutalist concrete at blue hour, in rain.

Ground at z=0 and the camera looks roughly +Y. Parts, all set in ``cfg["plaza"]``:
wet slab paving, a long precast facade over an amber glazed ground floor, a
cantilevered block over a glass lobby with a lamp in its soffit, distant blocks
in the haze, trees in uplit planters, bollard lights and camera-facing rain cards.
"""
from __future__ import annotations

import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

from ..frames import loop_frame_count
from . import materials as M
from . import plaza_materials as PM
from .nature import leaf_material
from .util import box, collection, look_at_matrix, obj_from_bmesh


def _slab(name, length, depth, z0, z1, col, mat, start, end, toward):
    """A box whose front face runs from ``start`` to ``end`` (ground plan) and whose depth
    goes away from the point ``toward`` (the camera). Object X runs along the face from 0."""
    sx, sy = start
    dx, dy = end[0] - sx, end[1] - sy
    ang = math.atan2(dy, dx)
    nx, ny = -math.sin(ang), math.cos(ang)
    behind = -1.0 if nx * (toward[0] - sx) + ny * (toward[1] - sy) > 0 else 1.0
    y0, y1 = sorted((0.0, behind * depth))
    o = box(name, (0.0, y0, z0), (length, y1, z1), col, mat)
    o.matrix_world = Matrix.Translation((sx, sy, 0.0)) @ Matrix.Rotation(ang, 4, "Z")
    return o, (nx * behind, ny * behind)


def _frame(f, length, matrix, back, col):
    """Precast frame in front of the window wall: a pier at every bay line, a beam at every storey line."""
    side = 1.0 if (matrix.to_3x3() @ Vector((0, 1, 0))).xy.dot(Vector(back)) > 0 else -1.0
    y0, y1 = sorted((0.0, -side * f["relief"]))
    bm = bmesh.new()

    def block(x0, x1, z0, z1):
        ret = bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.transform(bm, verts=ret["verts"], matrix=Matrix.Translation(
            ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)) @ Matrix.Diagonal((x1 - x0, y1 - y0, z1 - z0, 1)))

    pw = f["bay"] * (1 - f["window"][0])
    for k in range(int(length // f["bay"]) + 1):
        x = k * f["bay"]
        block(max(0.0, x - pw / 2), min(length, x + pw / 2), f["ground_floor"], f["height"])
    bh = f["floor_height"] * (1 - f["window"][1])
    j = math.ceil(f["ground_floor"] / f["floor_height"])
    while j * f["floor_height"] < f["height"]:
        z = j * f["floor_height"]
        block(0.0, length, max(f["ground_floor"], z - bh / 2), min(f["height"], z + bh / 2))
        j += 1
    o = obj_from_bmesh("Facade.frame", bm, col, PM.concrete("FacadeFrame", f["color"], grain=f["grain"]))
    o.matrix_world = matrix
    return o


def _facade(cfg, col, cam):
    f = cfg["plaza"]["facade"]
    length = math.dist(f["start"], f["end"])
    mat = PM.facade("Facade", f, cfg["seed"])
    upper, back = _slab("Facade", length, f["depth"], f["ground_floor"], f["height"], col, mat,
                        f["start"], f["end"], cam)
    if f["relief"] > 0:
        _frame(f, length, upper.matrix_world.copy(), back, col)
    # the ground floor is glazed and set back under the overhanging upper storeys
    inset = 1.2
    s = (f["start"][0] + back[0] * inset, f["start"][1] + back[1] * inset)
    e = (f["end"][0] + back[0] * inset, f["end"][1] + back[1] * inset)
    glaze = PM.glazing("FacadeGlazing", f["lobby_light"], f["lobby_strength"], f["bay"] / 2, f["lobby_depth"], f["ground_floor"])
    _slab("Facade.groundfloor", length, f["depth"] - inset, 0.0, f["ground_floor"], col, glaze, s, e, cam)
    if cfg["plaza"]["crt_window"]["enabled"]:
        _crt_window(cfg, col, cam)
    return upper


def _crt_window(cfg, col, cam):
    """An unlit office behind the window CRT: dark glass over that one window, just proud of the
    face, so the screensaver glows against the dark whatever the lit-window pattern says."""
    from ..plaza_crt import resolve, window
    f = cfg["plaza"]["facade"]
    w = window(f, cam, *resolve(f, cfg["plaza"]["crt_window"]))
    (x, y, z), (ux, uy), (nx, ny) = w["sill"], w["along"], w["out"]
    half, tall = w["size"][0] / 2, w["size"][1]
    o = box("Facade.crt_window", (-half, 0.0, z), (half, 0.01, z + tall), col,
            M.dark("CrtWindowGlass", f["glass"], 0.06))
    o.matrix_world = Matrix.Translation((x + nx * 0.005, y + ny * 0.005, 0.0)) @ \
        Matrix.Rotation(math.atan2(ny, nx) - math.pi / 2, 4, "Z")


def _cantilever(cfg, col):
    c = cfg["plaza"]["cantilever"]
    if not c["enabled"]:
        return
    (x0, y0, z0), (x1, y1, z1) = c["min"], c["max"]
    shade = [v * c["shade"] for v in cfg["plaza"]["facade"]["color"]]
    box("Cantilever", (x0, y0, z0), (x1, y1, z1), col, PM.concrete("Concrete", shade, grain=cfg["plaza"]["facade"]["grain"]))
    i = c["lobby_inset"]
    front = i + c["lobby_overhang"]
    f = cfg["plaza"]["facade"]
    box("Lobby", (x0 + 0.01, y0 + front, 0.01), (x1 - i, y1 - i, z0 - 0.01), col,
        PM.glazing("LobbyGlass", f["lobby_light"], f["lobby_strength"], 1.6, f["lobby_depth"], z0))
    _strip(c, col)
    # the lamp in the soffit, out in front of the glass: a glowing disc and its light
    lx, ly, lz = (x0 + x1) / 2 + (x1 - x0) * 0.25, y0 + front / 2, z0 - 0.02
    bm = bmesh.new()
    bmesh.ops.create_circle(bm, cap_ends=True, radius=0.35, segments=24)
    shade = obj_from_bmesh("Lobby.lampshade", bm, col, M.emission("SoffitLamp", c["lamp_color"], 25.0))
    shade.location = (lx, ly, lz)
    shade.rotation_euler = (math.pi, 0, 0)  # face down
    lamp = bpy.data.lights.new("Lobby.lamp", "POINT")
    lamp.energy = c["lamp_power"]
    lamp.color = c["lamp_color"]
    lamp.shadow_soft_size = 0.3
    lo = bpy.data.objects.new("Lobby.lamp", lamp)
    lo.location = (lx, ly, lz - 0.3)
    collection("Lights").objects.link(lo)


def _strip(c, col) -> None:
    """A line of light along the block's two lower edges that face the plaza, with a soft light under each run."""
    st = c["strip"]
    if st["strength"] <= 0:
        return
    (x0, y0, z0), (x1, y1, _) = c["min"], c["max"]
    t, h = 0.03, 0.07
    bm = bmesh.new()
    for (ax, ay), (bx, by) in (((x0, y0 - t), (x1 + t, y0)), ((x1, y0 - t), (x1 + t, y1))):
        ret = bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.transform(bm, verts=ret["verts"], matrix=Matrix.Translation(
            ((ax + bx) / 2, (ay + by) / 2, z0 + 0.1)) @ Matrix.Diagonal((bx - ax, by - ay, h, 1)))
    mat = M.emission("CantileverStrip", st["color"], st["strength"])
    mat.cycles.emission_sampling = "NONE"             # the area lights below do the lighting
    obj_from_bmesh("Cantilever.strip", bm, col, mat).visible_shadow = False
    runs = [(((x0 + x1) / 2, y0 - 0.15, z0 + 0.05), (x1 - x0, 0.05)),
            ((x1 + 0.15, (y0 + y1) / 2, z0 + 0.05), (0.05, y1 - y0))]
    for k, (loc, size) in enumerate(runs):
        L = bpy.data.lights.new(f"Cantilever.strip.{k}", "AREA")
        L.shape, L.size, L.size_y = "RECTANGLE", size[0], size[1]
        L.energy, L.color = st["power"], st["color"]
        o = bpy.data.objects.new(L.name, L)             # an area light faces down by default
        o.location = loc
        o.visible_camera = o.visible_glossy = False
        collection("Lights").objects.link(o)


def _far_blocks(cfg, col):
    f = dict(cfg["plaza"]["facade"], lit=cfg["plaza"]["facade"]["lit"] * 0.6)
    mat = PM.facade("FarFacade", f, cfg["seed"] + 1)
    for i, (x, y, w, d, h) in enumerate(cfg["plaza"]["far_blocks"]):
        box(f"Far.{i}", (x - w / 2, y - d / 2, 0.0), (x + w / 2, y + d / 2, h), col, mat)


def _tree(i, x, y, h, rng, bark, leaves, col, detail=0):
    """A young street tree: a slim trunk forking into a few limbs, a loose crown of leaf clumps."""
    bm = bmesh.new()
    trunk_h = h * 0.42

    def limb(p0: Vector, p1: Vector, r0: float, r1: float):
        d = p1 - p0
        ret = bmesh.ops.create_cone(bm, cap_ends=True, segments=8, radius1=r0, radius2=r1, depth=d.length)
        rot = d.to_track_quat("Z", "Y").to_matrix().to_4x4()
        bmesh.ops.transform(bm, verts=ret["verts"], matrix=Matrix.Translation((p0 + p1) / 2) @ rot)
        for fc in {f for v in ret["verts"] for f in v.link_faces}:
            fc.material_index = 0

    base = Vector((x, y, 0.0))
    fork = base + Vector((0, 0, trunk_h))
    limb(base, fork, 0.09 * h / 5, 0.06 * h / 5)
    tips = []
    for k in range(4):
        a = rng.uniform(0, 2 * math.pi)
        tip = fork + Vector((math.cos(a) * h * 0.18, math.sin(a) * h * 0.18, h * rng.uniform(0.3, 0.45)))
        limb(fork, tip, 0.05 * h / 5, 0.02 * h / 5)
        tips.append(tip)
    detail = max(0, min(2, int(detail)))
    for k in range(14 + 10 * detail):            # more, smaller clumps the finer the crown
        t = tips[k % len(tips)]
        c = t + Vector((rng.gauss(0, 0.5), rng.gauss(0, 0.5), rng.gauss(0.1, 0.4))) * (h / 5)
        r = rng.uniform(0.45, 0.8) * h / 5 * (0.75 if detail else 1.0)
        ret = bmesh.ops.create_icosphere(bm, subdivisions=2 + detail, radius=r)
        if detail:                                # lumpy, not a faceted ball
            for v in ret["verts"]:
                v.co *= 1.0 + rng.uniform(-0.18, 0.18)
        bmesh.ops.transform(bm, verts=ret["verts"], matrix=Matrix.Translation(c) @ Matrix.Diagonal(
            (1.0, 1.0, rng.uniform(0.6, 0.85), 1.0)))
        for fc in {f for v in ret["verts"] for f in v.link_faces}:
            fc.material_index = 1
            fc.smooth = bool(detail)
    o = obj_from_bmesh(f"Tree.{i}", bm, col, bark)
    o.data.materials.append(leaves)
    return o


def _greenery(cfg, col):
    p = cfg["plaza"]
    rng = random.Random(cfg["seed"] * 3 + 7)
    bark = PM.concrete("Bark", (0.55, 0.52, 0.48), 0.6)
    leaves = leaf_material("PlazaLeaves", cfg["palette"]["leaf"])
    planter = PM.concrete("PlanterConcrete", p["facade"]["color"])
    sx, sy, sz = p["planter"]["size"]
    for i, (x, y, h) in enumerate(p["trees"]):
        box(f"Planter.{i}", (x - sx / 2, y - sy / 2, 0.0), (x + sx / 2, y + sy / 2, sz), col, planter)
        _tree(i, x, y, h, rng, bark, leaves, col, p["crown_detail"])
        up = bpy.data.lights.new(f"Uplight.{i}", "SPOT")
        up.energy = p["planter"]["uplight"]
        up.color = p["facade"]["window_light"]
        up.spot_size = math.radians(70)
        up.spot_blend = 0.6
        uo = bpy.data.objects.new(f"Uplight.{i}", up)
        uo.location = (x - sx * 0.3, y - sy * 0.3, sz + 0.05)
        uo.rotation_euler = look_at_matrix(uo.location, (x, y, h * 0.7)).to_euler()
        collection("Lights").objects.link(uo)


def _bollards(cfg, col):
    p = cfg["plaza"]
    b = p["bollard"]
    body = PM.concrete("BollardBody", (0.08, 0.08, 0.09), 0.5)
    glow = M.emission("BollardGlow", b["color"], 12.0)
    for i, (x, y) in enumerate(p["bollards"]):
        bm = bmesh.new()
        cap_h = 0.12                            # a glowing band that is the bollard's top
        ret = bmesh.ops.create_cone(bm, cap_ends=True, segments=16, radius1=b["radius"], radius2=b["radius"],
                                    depth=b["height"] - cap_h)
        bmesh.ops.translate(bm, verts=ret["verts"], vec=(x, y, (b["height"] - cap_h) / 2))
        cap = bmesh.ops.create_cone(bm, cap_ends=True, segments=16, radius1=b["radius"] * 0.92,
                                    radius2=b["radius"] * 0.92, depth=cap_h)
        bmesh.ops.translate(bm, verts=cap["verts"], vec=(x, y, b["height"] - cap_h / 2))
        for fc in {f for v in cap["verts"] for f in v.link_faces}:
            fc.material_index = 1
        o = obj_from_bmesh(f"Bollard.{i}", bm, col, body)
        o.data.materials.append(glow)
        light = bpy.data.lights.new(f"Bollard.{i}.light", "POINT")
        light.energy = b["power"]
        light.color = b["color"]
        light.shadow_soft_size = b["radius"]
        lo = bpy.data.objects.new(f"Bollard.{i}.light", light)
        lo.location = (x, y, b["height"] - 0.06)
        collection("Lights").objects.link(lo)


def _rain(cfg, col):
    """Camera-facing cards at the layer distances, each big enough to fill the view."""
    r, cc = cfg["plaza"]["rain"], cfg["camera"]
    mat = PM.rain("Rain", r, loop_frame_count(cfg))
    cam, tgt = Vector(cc["location"]), Vector(cc["target"])
    fwd = tgt - cam
    fwd.z = 0
    fwd.normalize()
    half = math.atan(18.0 / cc["lens"])           # 36 mm sensor width
    rx, ry = cfg["render"]["resolution"]
    aspect = rx / ry                              # the 36 mm spans the longer side of the frame
    for i, d in enumerate(r["layers"]):
        span = 2.4 * d * math.tan(half)
        w = span * min(1.0, aspect)
        h = span * min(1.0, 1.0 / aspect) * 1.4    # extra height for the camera's pitch
        bm = bmesh.new()
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
        uv = bm.loops.layers.uv.new("UVMap")
        for fc in bm.faces:
            for loop in fc.loops:
                loop[uv].uv = (loop.vert.co.x + 0.5, loop.vert.co.y + 0.5)
        o = obj_from_bmesh(f"Rain.{i}", bm, col, mat)
        o.scale = (w, h, 1.0)
        c = cam + fwd * d
        o.location = (c.x, c.y, cam.z + h * 0.15)
        o.rotation_euler = (math.pi / 2, 0.0, math.atan2(fwd.y, fwd.x) - math.pi / 2)
        o.visible_shadow = False
        o.visible_diffuse = False
        o.visible_glossy = False


def build(cfg: dict) -> dict:
    p = cfg["plaza"]
    col = collection("Plaza")
    cam = cfg["camera"]["location"]
    gx, gy = p["ground"]["size"]
    ground = box("Ground", (-gx / 2, -10.0, -0.2), (gx / 2, gy - 10.0, 0.0), col,
                 PM.wet_paving("WetPaving", p["ground"], loop_frame_count(cfg)))
    ground.data.polygons.foreach_set("use_smooth", [False] * len(ground.data.polygons))
    _facade(cfg, col, cam)
    _cantilever(cfg, col)
    _far_blocks(cfg, col)
    _greenery(cfg, col)
    _bollards(cfg, col)
    _rain(cfg, collection("Rain"))
    h = max(p["facade"]["height"], max((b[4] for b in p["far_blocks"]), default=0.0)) + 4.0
    return {"bounds": (-gx / 2, gx / 2, -10.0, gy - 10.0, h)}
