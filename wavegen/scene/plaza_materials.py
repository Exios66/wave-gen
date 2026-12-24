"""Materials for the rain plaza: wet slab paving, a precast facade with a window grid,
lobby glazing, concrete and loop-safe rain streaks."""
from __future__ import annotations

from ..loop import circle_expr, phase_expr
from . import materials as M
from .materials import _math, _new, _rgb, principled
from .util import drive


def _smooth(nt, value, lo, hi):
    n = nt.nodes.new("ShaderNodeMapRange")
    n.interpolation_type = "SMOOTHSTEP"
    nt.links.new(value, n.inputs["Value"])
    n.inputs["From Min"].default_value = lo
    n.inputs["From Max"].default_value = hi
    return n.outputs["Result"]


def _mix_rgb(nt, fac, a, b, blend="MIX"):
    m = nt.nodes.new("ShaderNodeMix")
    m.data_type = "RGBA"
    m.blend_type = blend
    for sock, v in (("Factor", fac), ("A", a), ("B", b)):
        if isinstance(v, (int, float)):
            m.inputs[sock].default_value = v
        elif isinstance(v, (list, tuple)):
            m.inputs[sock].default_value = _rgb(v)
        else:
            nt.links.new(v, m.inputs[sock])
    return m.outputs["Result"]


def wet_paving(name: str, g: dict, n_frames: int):
    """Large stone slabs, darkened and glossy where rain stands in puddles; the puddles ripple."""
    mat, nt, out = _new(name)
    joint, cell = M.tile_grid(nt, g["slab"], g["joint"])
    wn = nt.nodes.new("ShaderNodeTexWhiteNoise")
    wn.noise_dimensions = "3D"
    nt.links.new(cell, wn.inputs["Vector"])
    vary = _math(nt, "ADD", 1.0 - g["jitter"], _math(nt, "MULTIPLY", wn.outputs["Value"], 2 * g["jitter"]))
    # fine speckle of the stone
    grain = nt.nodes.new("ShaderNodeTexNoise")
    grain.inputs["Scale"].default_value = 18.0
    grain.inputs["Detail"].default_value = 6.0
    stone = _mix_rgb(nt, 1.0, g["color"], _math(nt, "MULTIPLY", vary,
                                                  _math(nt, "ADD", 0.85, _math(nt, "MULTIPLY", grain.outputs["Fac"], 0.3))),
                     "MULTIPLY")
    if g.get("aggregate", 0.0) > 0:
        # coarse sand and pebbles set in the slab: a fine, high-contrast speckle
        agg = nt.nodes.new("ShaderNodeTexNoise")
        agg.name = "paving_aggregate"
        agg.inputs["Scale"].default_value = 40.0
        agg.inputs["Detail"].default_value = 2.0
        speck = _smooth(nt, agg.outputs["Fac"], 0.42, 0.62)
        stone = _mix_rgb(nt, 1.0, stone, _math(nt, "ADD", 1.0 - 0.45 * g["aggregate"],
                                                 _math(nt, "MULTIPLY", speck, 0.9 * g["aggregate"])), "MULTIPLY")
    color = _mix_rgb(nt, joint, stone, g["joint_color"])
    # puddles: a low-frequency noise thresholded so ``puddles`` of the ground is under water
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    pn = nt.nodes.new("ShaderNodeTexNoise")
    pn.name = "puddles"
    pn.inputs["Scale"].default_value = g["puddle_scale"]
    pn.inputs["Detail"].default_value = 3.0
    pn.inputs["Roughness"].default_value = 0.6
    nt.links.new(geo.outputs["Position"], pn.inputs["Vector"])
    thr = 0.62 - 0.24 * g["puddles"]
    puddle = _smooth(nt, pn.outputs["Fac"], thr - 0.025, thr + 0.025)
    color = _mix_rgb(nt, puddle, color, _mix_rgb(nt, 1.0, color, [0.55, 0.57, 0.6], "MULTIPLY"))
    p = principled(nt, g["color"], g["roughness"])
    nt.links.new(color, p.inputs["Base Color"])
    rough = nt.nodes.new("ShaderNodeMapRange")
    nt.links.new(puddle, rough.inputs["Value"])
    rough.inputs["To Min"].default_value = g["roughness"]
    rough.inputs["To Max"].default_value = 0.02
    nt.links.new(rough.outputs[0], p.inputs["Roughness"])
    # rain hitting the water: fine 4D noise moved round a circle, whole turns per loop
    rip = nt.nodes.new("ShaderNodeTexNoise")
    rip.name = "rain_ripples"
    rip.noise_dimensions = "4D"
    rip.inputs["Scale"].default_value = g["ripple_scale"]
    rip.inputs["Detail"].default_value = 1.0
    # W and the orbit's z trace a circle together, so the ripples keep moving
    # one way round instead of swinging back over the same path.
    orbit = nt.nodes.new("ShaderNodeCombineXYZ")
    orbit.name = "rain_ripples_orbit"
    moved = nt.nodes.new("ShaderNodeVectorMath")
    moved.operation = "ADD"
    nt.links.new(geo.outputs["Position"], moved.inputs[0])
    nt.links.new(orbit.outputs["Vector"], moved.inputs[1])
    nt.links.new(moved.outputs["Vector"], rip.inputs["Vector"])
    drive(nt, 'nodes["rain_ripples"].inputs["W"].default_value', circle_expr(0.5, g["ripple_cycles"], n_frames, "cos"))
    drive(nt, 'nodes["rain_ripples_orbit"].inputs["Z"].default_value', circle_expr(0.5, g["ripple_cycles"], n_frames, "sin"))
    height = _math(nt, "ADD", _math(nt, "MULTIPLY", rip.outputs["Fac"], _math(nt, "MULTIPLY", puddle, 1.0)),
                   _relief(nt, _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", 1.0, joint),
                                     _math(nt, "SUBTRACT", 1.0, puddle)), 0.01 / g["ripple_depth"]))
    bump = nt.nodes.new("ShaderNodeBump")
    bump.name = "rain_ripples_bump"
    bump.inputs["Strength"].default_value = g["ripple_strength"]
    bump.inputs["Distance"].default_value = g["ripple_depth"]
    nt.links.new(height, bump.inputs["Height"])
    nt.links.new(bump.outputs[0], p.inputs["Normal"])
    nt.links.new(p.outputs[0], out.inputs["Surface"])
    return mat


def _relief(nt, value, scale):
    """Joints and puddle rims share the ripples' bump; this keeps them 1 cm deep whatever the ripple depth."""
    out = _math(nt, "MULTIPLY", value, scale)
    out.node.name = "slab_relief_scale"
    return out


def _grain(nt, vec, grain):
    """Fine pores and aggregate: a colour factor around 1 and a height term for the bump."""
    g = nt.nodes.new("ShaderNodeTexNoise")          # blotches from the pour and the formwork
    g.name = "concrete_grain"
    g.inputs["Scale"].default_value = 6.0
    g.inputs["Detail"].default_value = 10.0
    g.inputs["Roughness"].default_value = 0.7
    nt.links.new(vec, g.inputs["Vector"])
    pores = nt.nodes.new("ShaderNodeTexNoise")      # pits and exposed aggregate
    pores.inputs["Scale"].default_value = 35.0
    pores.inputs["Detail"].default_value = 2.0
    nt.links.new(vec, pores.inputs["Vector"])
    centred = _math(nt, "ADD", _math(nt, "SUBTRACT", g.outputs["Fac"], 0.5),
                    _math(nt, "MULTIPLY", _math(nt, "SUBTRACT", pores.outputs["Fac"], 0.5), 0.5))
    colour = _math(nt, "ADD", 1.0, _math(nt, "MULTIPLY", centred, 1.4 * grain))
    height = _math(nt, "MULTIPLY", _math(nt, "ADD", g.outputs["Fac"], pores.outputs["Fac"]), 0.3 * grain)
    return colour, height


def concrete(name: str, color, roughness: float = 0.75, grain: float = 0.0):
    """Board-marked precast concrete: mottled, with faint horizontal formwork lines."""
    mat, nt, out = _new(name)
    coord = nt.nodes.new("ShaderNodeTexCoord")
    mott = nt.nodes.new("ShaderNodeTexNoise")
    mott.inputs["Scale"].default_value = 0.7
    mott.inputs["Detail"].default_value = 8.0
    nt.links.new(coord.outputs["Object"], mott.inputs["Vector"])
    streak = nt.nodes.new("ShaderNodeTexNoise")      # rain streaking down the face
    streak.inputs["Scale"].default_value = 3.0
    smap = nt.nodes.new("ShaderNodeMapping")
    smap.inputs["Scale"].default_value = (6.0, 6.0, 0.3)
    nt.links.new(coord.outputs["Object"], smap.inputs["Vector"])
    nt.links.new(smap.outputs[0], streak.inputs["Vector"])
    shade = _math(nt, "MULTIPLY", _math(nt, "ADD", 0.75, _math(nt, "MULTIPLY", mott.outputs["Fac"], 0.45)),
                  _math(nt, "ADD", 0.85, _math(nt, "MULTIPLY", streak.outputs["Fac"], 0.25)))
    height = mott.outputs["Fac"]
    if grain > 0:
        g_col, g_h = _grain(nt, coord.outputs["Object"], grain)
        shade = _math(nt, "MULTIPLY", shade, g_col)
        height = _math(nt, "ADD", height, g_h)
    c = _mix_rgb(nt, 1.0, color, shade, "MULTIPLY")
    p = principled(nt, color, roughness)
    nt.links.new(c, p.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    nt.links.new(height, bump.inputs["Height"])
    nt.links.new(bump.outputs[0], p.inputs["Normal"])
    nt.links.new(p.outputs[0], out.inputs["Surface"])
    return mat


def _object_xz(nt):
    coord = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(coord.outputs["Object"], sep.inputs[0])
    return sep.outputs["X"], sep.outputs["Z"]


def _band(nt, value, period, share):
    """1 inside the middle ``share`` of each ``period`` along ``value``, else 0 (soft edges)."""
    f = _math(nt, "FRACT", _math(nt, "DIVIDE", value, period))
    d = _math(nt, "ABSOLUTE", _math(nt, "SUBTRACT", f, 0.5))
    return _smooth(nt, d, share / 2 + 0.01, share / 2 - 0.01)


def facade(name: str, f: dict, seed: int):
    """Precast facade in object space (X along the face, Z up, from the ground floor's top):
    a grid of bays, each a recessed window that is dark glass or lit warm from inside."""
    mat, nt, out = _new(name)
    x, z = _object_xz(nt)
    win = _math(nt, "MULTIPLY", _band(nt, x, f["bay"], f["window"][0]), _band(nt, z, f["floor_height"], f["window"][1]))
    cell = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(_math(nt, "FLOOR", _math(nt, "DIVIDE", x, f["bay"])), cell.inputs[0])
    nt.links.new(_math(nt, "FLOOR", _math(nt, "DIVIDE", z, f["floor_height"])), cell.inputs[1])
    cell.inputs[2].default_value = seed * 0.137
    wn = nt.nodes.new("ShaderNodeTexWhiteNoise")
    wn.noise_dimensions = "3D"
    nt.links.new(cell.outputs[0], wn.inputs["Vector"])
    lit = _math(nt, "LESS_THAN", wn.outputs["Value"], f["lit"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(wn.outputs["Color"], sep.inputs[0])
    level = _math(nt, "MULTIPLY", f["window_strength"], _math(nt, "ADD", 0.4, sep.outputs[0]))
    if f.get("interior", 0.0) > 0:
        # a room behind the glass: lamps near the ceiling, furniture and blinds breaking it up
        inside = nt.nodes.new("ShaderNodeTexNoise")
        inside.name = "window_interior"
        inside.inputs["Scale"].default_value = 2.5
        inside.inputs["Detail"].default_value = 3.0
        iv = nt.nodes.new("ShaderNodeVectorMath")
        iv.operation = "ADD"
        nt.links.new(x.node.inputs[0].links[0].from_socket, iv.inputs[0])
        nt.links.new(cell.outputs[0], iv.inputs[1])
        nt.links.new(iv.outputs[0], inside.inputs["Vector"])
        up = _math(nt, "FRACT", _math(nt, "DIVIDE", z, f["floor_height"]))     # 0 at the sill, 1 at the ceiling
        room = _math(nt, "ADD", 0.25, _math(nt, "ADD", _math(nt, "MULTIPLY", inside.outputs["Fac"], 0.9),
                                            _math(nt, "MULTIPLY", up, 0.5)))
        mod = _math(nt, "ADD", 1.0 - f["interior"], _math(nt, "MULTIPLY", room, f["interior"]))
        level = _math(nt, "MULTIPLY", level, mod)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = _rgb(f["window_light"])
    nt.links.new(_math(nt, "MULTIPLY", level, lit), em.inputs["Strength"])
    glass = principled(nt, f["glass"], 0.06)
    glass.inputs["Specular IOR Level"].default_value = 0.8
    add = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(glass.outputs[0], add.inputs[0])
    nt.links.new(em.outputs[0], add.inputs[1])
    # concrete between the windows; a darker reveal ring around each window reads as depth
    reveal = _math(nt, "MULTIPLY", _band(nt, x, f["bay"], min(0.98, f["window"][0] + 0.12)),
                   _band(nt, z, f["floor_height"], min(0.98, f["window"][1] + 0.14)))
    mott = nt.nodes.new("ShaderNodeTexNoise")
    mott.inputs["Scale"].default_value = 0.5
    mott.inputs["Detail"].default_value = 8.0
    shade = _math(nt, "ADD", 0.75, _math(nt, "MULTIPLY", mott.outputs["Fac"], 0.45))
    shade = _math(nt, "MULTIPLY", shade, _math(nt, "SUBTRACT", 1.0, _math(nt, "MULTIPLY", reveal, 0.45)))
    if f.get("streaks", 0.0) > 0:
        # rain staining: noise stretched tall, so dark runs hang down the face
        sv = nt.nodes.new("ShaderNodeCombineXYZ")
        # along the face: x on faces that run along x, y on the end faces of a block
        along = _math(nt, "ADD", x, x.node.outputs["Y"])
        nt.links.new(_math(nt, "MULTIPLY", along, 4.0), sv.inputs[0])
        nt.links.new(_math(nt, "MULTIPLY", z, 0.2), sv.inputs[1])
        sv.inputs[2].default_value = seed * 0.71
        st = nt.nodes.new("ShaderNodeTexNoise")
        st.name = "weather_streaks"
        st.inputs["Scale"].default_value = 1.5
        st.inputs["Detail"].default_value = 4.0
        nt.links.new(sv.outputs[0], st.inputs["Vector"])
        run = _smooth(nt, st.outputs["Fac"], 0.45, 0.65)
        shade = _math(nt, "MULTIPLY", shade, _math(nt, "SUBTRACT", 1.0, _math(nt, "MULTIPLY", run, f["streaks"])))
    height = _math(nt, "SUBTRACT", 1.0, reveal)
    if f.get("grain", 0.0) > 0:
        g_col, g_h = _grain(nt, x.node.inputs[0].links[0].from_socket, f["grain"])
        shade = _math(nt, "MULTIPLY", shade, g_col)
        height = _math(nt, "ADD", height, _math(nt, "MULTIPLY", g_h, 0.15))   # pores, not reveals
    stone = principled(nt, f["color"], 0.8)
    nt.links.new(_mix_rgb(nt, 1.0, f["color"], shade, "MULTIPLY"), stone.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.6
    bump.inputs["Distance"].default_value = 0.08
    nt.links.new(height, bump.inputs["Height"])
    nt.links.new(bump.outputs[0], stone.inputs["Normal"])
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(win, mix.inputs["Fac"])
    nt.links.new(stone.outputs[0], mix.inputs[1])
    nt.links.new(add.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    return mat


def glazing(name: str, light, strength: float, mullion: float, depth: float = 0.0, height: float = 4.2):
    """A lit glass wall: warm interior glow broken by dark mullions every ``mullion`` metres
    (measured along whichever horizontal axis the face runs).

    ``depth`` turns the even glow into a room: downlights near the ceiling (``height`` metres up)
    spill cones of light down the wall behind the glass, deeper and dimmer between them."""
    mat, nt, out = _new(name)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sp = nt.nodes.new("ShaderNodeSeparateXYZ")
    sn = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sp.inputs[0])
    nt.links.new(geo.outputs["Normal"], sn.inputs[0])
    faces_y = _math(nt, "GREATER_THAN", _math(nt, "ABSOLUTE", sn.outputs["Y"]), 0.5)
    along = _math(nt, "ADD", _math(nt, "MULTIPLY", sp.outputs["X"], faces_y),
                  _math(nt, "MULTIPLY", sp.outputs["Y"], _math(nt, "SUBTRACT", 1.0, faces_y)))
    pane = _band(nt, along, mullion, 0.94)
    # glow falls off toward the top of the glass: lamps are inside, near the ceiling
    glow = nt.nodes.new("ShaderNodeTexNoise")
    glow.inputs["Scale"].default_value = 0.3
    nt.links.new(geo.outputs["Position"], glow.inputs["Vector"])
    level = _math(nt, "MULTIPLY", strength, _math(nt, "ADD", 0.7, _math(nt, "MULTIPLY", glow.outputs["Fac"], 0.6)))
    tint = _rgb(light)
    if depth > 0:
        up = _math(nt, "DIVIDE", sp.outputs["Z"], height, clamp=True)
        down = _math(nt, "SUBTRACT", 1.0, up)
        f = _math(nt, "SUBTRACT", _math(nt, "FRACT", _math(nt, "DIVIDE", along, mullion * 2)), 0.5)
        reach = _math(nt, "ADD", 0.07, _math(nt, "MULTIPLY", down, 0.55))        # a cone widens on its way down
        x = _math(nt, "DIVIDE", f, reach)
        cone = _math(nt, "EXPONENT", _math(nt, "MULTIPLY", _math(nt, "MULTIPLY", x, x), -2.5))
        pools = _math(nt, "MULTIPLY", cone, _math(nt, "POWER", _math(nt, "ADD", 0.12, _math(nt, "MULTIPLY", up, 0.95)), 1.6))
        pools.node.name = "lobby_pools"
        room = _math(nt, "ADD", _math(nt, "MULTIPLY", pools, 2.6), 0.16)
        level = _math(nt, "MULTIPLY", level, _math(nt, "ADD", 1.0 - depth, _math(nt, "MULTIPLY", room, depth)))
        # hot amber in the pools, ember red in the shadows between
        tint = _mix_rgb(nt, _smooth(nt, pools, 0.0, 0.7), [light[0] * 0.9, light[1] * 0.55, light[2] * 0.6],
                        [light[0], min(1.0, light[1] * 1.5), min(1.0, light[2] * 1.8)])
    em = nt.nodes.new("ShaderNodeEmission")
    if isinstance(tint, tuple):
        em.inputs["Color"].default_value = tint
    else:
        nt.links.new(tint, em.inputs["Color"])
    nt.links.new(_math(nt, "MULTIPLY", level, pane), em.inputs["Strength"])
    glass = principled(nt, (0.02, 0.02, 0.02), 0.05)
    add = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(glass.outputs[0], add.inputs[0])
    nt.links.new(em.outputs[0], add.inputs[1])
    nt.links.new(add.outputs[0], out.inputs["Surface"])
    return mat


def rain(name: str, r: dict, n_frames: int):
    """Falling streaks on a camera-facing card (UV 0..1). Each column scrolls down a whole
    number of pattern repeats per loop, so the rain loops without a seam."""
    mat, nt, out = _new(name)
    phase = nt.nodes.new("ShaderNodeValue")
    phase.name = "rain_phase"
    drive(nt, 'nodes["rain_phase"].outputs[0].default_value', phase_expr(1, n_frames))
    coord = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(coord.outputs["UV"], sep.inputs[0])
    info = nt.nodes.new("ShaderNodeObjectInfo")
    ucols = _math(nt, "MULTIPLY", sep.outputs["X"], r["columns"])
    col = nt.nodes.new("ShaderNodeCombineXYZ")
    nt.links.new(_math(nt, "FLOOR", ucols), col.inputs[0])
    nt.links.new(_math(nt, "MULTIPLY", info.outputs["Random"], 97.0), col.inputs[1])
    wn = nt.nodes.new("ShaderNodeTexWhiteNoise")
    wn.noise_dimensions = "3D"
    nt.links.new(col.outputs[0], wn.inputs["Vector"])
    rnd = wn.outputs["Value"]
    # whole turns per loop: cycles + 0..2 by column, so columns fall at different speeds
    speed = _math(nt, "ADD", r["cycles"], _math(nt, "FLOOR", _math(nt, "MULTIPLY", rnd, 2.999)))
    repeats = 3.0  # streak repeats down the card
    f = _math(nt, "FRACT", _math(nt, "ADD", _math(nt, "ADD", _math(nt, "MULTIPLY", sep.outputs["Y"], repeats),
                                                    _math(nt, "MULTIPLY", rnd, 7.0)),
                                  _math(nt, "MULTIPLY", phase.outputs[0], speed)))
    tail = _smooth(nt, f, r["length"], 0.0)                 # bright head fading up the streak
    xl = _math(nt, "ABSOLUTE", _math(nt, "SUBTRACT", _math(nt, "FRACT", ucols), 0.5))
    thin = _smooth(nt, xl, r["width"], 0.0)
    alpha = _math(nt, "MULTIPLY", _math(nt, "MULTIPLY", tail, thin), r["strength"], clamp=True)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = _rgb(r["color"])
    em.inputs["Strength"].default_value = 1.0
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(alpha, mix.inputs["Fac"])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    if hasattr(mat, "surface_render_method"):        # EEVEE Next; older Blender has no such setting
        mat.surface_render_method = "BLENDED"
    return mat
