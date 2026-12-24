"""The plaza scene in Blender: skipped where bpy isn't installed."""
import pytest

from wavegen import config

bpy = pytest.importorskip("bpy")
from wavegen.scene import build_scene  # noqa: E402


@pytest.fixture(scope="module")
def plaza():
    cfg = config.load("rain_plaza", ["render.seconds=4", "render.fps=15"])
    build_scene(cfg)
    return cfg


def test_plaza_has_its_parts_and_no_poolroom(plaza):
    names = set(bpy.data.objects.keys())
    for n in ("Ground", "Facade", "Facade.groundfloor", "Cantilever", "Lobby", "Lobby.lamp"):
        assert n in names, n
    assert sum(n.startswith("Far.") for n in names) == len(plaza["plaza"]["far_blocks"])
    assert sum(n.startswith("Tree.") for n in names) == len(plaza["plaza"]["trees"])
    assert sum(n.startswith("Planter.") for n in names) == len(plaza["plaza"]["trees"])
    assert sum(n.startswith("Bollard.") and not n.endswith(".light") for n in names) == len(plaza["plaza"]["bollards"])
    assert sum(n.startswith("Rain.") for n in names) == len(plaza["plaza"]["rain"]["layers"])
    for n in ("Water", "Wall.back", "Ceiling", "Desk", "Keyboard.base"):
        assert n not in names, n
    # the one piece of the poolrooms it keeps: the CRT, in an office window
    assert ("Computer.body" in names) == plaza["plaza"]["crt_window"]["enabled"]


def test_facade_spans_its_line_and_height(plaza):
    f = bpy.data.objects["Facade"]
    fc = plaza["plaza"]["facade"]
    zs = [(f.matrix_world @ v.co).z for v in f.data.vertices]
    assert max(zs) == pytest.approx(fc["height"], abs=0.05)
    assert f.dimensions.x == pytest.approx(
        ((fc["end"][0] - fc["start"][0]) ** 2 + (fc["end"][1] - fc["start"][1]) ** 2) ** 0.5, abs=0.05)


def test_ground_is_wet_and_rain_ripples_the_puddles(plaza):
    nodes = bpy.data.materials["WetPaving"].node_tree.nodes
    assert "puddles" in nodes and "rain_ripples" in nodes
    assert bpy.data.materials["WetPaving"].node_tree.animation_data.drivers


def test_rain_falls(plaza):
    sc = bpy.context.scene
    nt = bpy.data.materials["Rain"].node_tree
    sc.frame_set(1)
    a = nt.nodes["rain_phase"].outputs[0].default_value
    sc.frame_set(20)
    assert nt.nodes["rain_phase"].outputs[0].default_value != a


def test_plaza_loops_seamlessly(plaza):
    from wavegen.scene.loopcheck import loop_mismatches
    assert loop_mismatches(plaza) == []


def test_facade_frame_stands_proud_of_the_windows(plaza):
    """Brutalist relief: piers and floor beams stand ``relief`` metres in front of the window wall."""
    fc = plaza["plaza"]["facade"]
    frame = bpy.data.objects["Facade.frame"]
    wall = bpy.data.objects["Facade"]
    cam = __import__("mathutils").Vector(plaza["camera"]["location"])

    def nearest(o):
        return min((o.matrix_world @ v.co - cam).length for v in o.data.vertices)
    assert nearest(frame) < nearest(wall)
    # one pier per bay boundary, one beam per storey line above the ground floor
    length = ((fc["end"][0] - fc["start"][0]) ** 2 + (fc["end"][1] - fc["start"][1]) ** 2) ** 0.5
    assert len(frame.data.polygons) >= 6 * (int(length // fc["bay"]) + 1)


def test_a_flat_facade_has_no_frame():
    cfg = config.load("rain_plaza", ["plaza.facade.relief=0", "plaza.crt_window.enabled=false",
                                     "render.seconds=2", "render.fps=10"])
    build_scene(cfg)
    assert "Facade.frame" not in bpy.data.objects


def test_bollard_tops_glow_where_they_can_be_seen(plaza):
    b = plaza["plaza"]["bollard"]
    o = bpy.data.objects["Bollard.0"]
    glow = o.data.materials.find("BollardGlow")
    top = lambda faces: max((o.matrix_world @ o.data.vertices[v].co).z for f in faces for v in f.vertices)
    lit = [f for f in o.data.polygons if f.material_index == glow]
    body = [f for f in o.data.polygons if f.material_index != glow]
    assert top(lit) == pytest.approx(b["height"], abs=0.01)   # the glowing cap is the top of the bollard
    assert top(body) < top(lit)                                # not buried inside the body


def _bounds(name):
    o = bpy.data.objects[name]
    pts = [o.matrix_world @ v.co for v in o.data.vertices]
    return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]


def test_soffit_lamp_hangs_on_the_courtyard_side_of_the_lobby(plaza):
    # the camera looks up +y from the courtyard: the lamp must sit between it and the glass
    (lx0, ly0, _), _ = _bounds("Lobby")
    (cx0, cy0, _), (cx1, _, cz0) = _bounds("Cantilever")[0], _bounds("Cantilever")[1]
    for name in ("Lobby.lamp", "Lobby.lampshade"):
        x, y, _ = bpy.data.objects[name].location
        assert cy0 < y < ly0, name
        assert cx0 < x < cx1, name


def test_lobby_does_not_share_faces_with_the_soffit_or_the_ground(plaza):
    (_, _, lz0), (_, _, lz1) = _bounds("Lobby")
    (_, _, cz0), _ = _bounds("Cantilever")
    assert lz0 > 0.0                    # the ground's top is z = 0
    assert lz1 < cz0                    # the cantilever's underside


def test_rain_ripples_travel_round_a_circle_not_back_and_forth(plaza):
    nt = bpy.data.materials["WetPaving"].node_tree
    exprs = {fc.data_path: fc.driver.expression for fc in nt.animation_data.drivers}
    w = [e for p, e in exprs.items() if "rain_ripples" in p and "W" in p]
    other = [e for p, e in exprs.items() if "rain_ripples_orbit" in p]
    assert w and "cos(" in w[0]
    assert other and "sin(" in other[0]   # the second axis of the circle


def _build(*sets):
    cfg = config.load("rain_plaza", ["render.seconds=4", "render.fps=15", *sets])
    build_scene(cfg)
    return cfg


def test_ripple_depth_sets_how_far_the_ripples_bend_reflections():
    _build("plaza.ground.ripple_depth=0.06")
    bump = bpy.data.materials["WetPaving"].node_tree.nodes["rain_ripples_bump"]
    assert bump.inputs["Distance"].default_value == pytest.approx(0.06)


def test_ripple_depth_defaults_to_the_original_centimetre():
    assert config.DEFAULTS["plaza"]["ground"]["ripple_depth"] == 0.01


def test_facade_weather_streaks_only_when_asked():
    _build("plaza.facade.streaks=0.4")
    assert "weather_streaks" in bpy.data.materials["Facade"].node_tree.nodes
    _build("plaza.facade.streaks=0.0")
    assert "weather_streaks" not in bpy.data.materials["Facade"].node_tree.nodes


@pytest.mark.parametrize("res", [[640, 360], [512, 512], [360, 640]])
def test_rain_cards_reach_below_the_frame_at_any_aspect(res):
    from bpy_extras.object_utils import world_to_camera_view
    _build(f"render.resolution={res}", "camera.drift.amplitude=[0,0,0]", "camera.drift.target_amplitude=[0,0,0]")
    sc = bpy.context.scene
    sc.frame_set(1)
    for o in (o for o in bpy.data.objects if o.name.startswith("Rain.")):
        ys = [world_to_camera_view(sc, sc.camera, o.matrix_world @ v.co).y for v in o.data.vertices]
        xs = [world_to_camera_view(sc, sc.camera, o.matrix_world @ v.co).x for v in o.data.vertices]
        assert min(ys) < 0 and max(ys) > 1, (o.name, res)
        assert min(xs) < 0 and max(xs) > 1, (o.name, res)


def test_ripple_depth_leaves_the_slab_joints_at_their_own_depth():
    _build("plaza.ground.ripple_depth=0.05")
    nodes = bpy.data.materials["WetPaving"].node_tree.nodes
    # joints and puddle rims share the ripples' bump, so they are scaled back to 1 cm
    assert nodes["slab_relief_scale"].inputs[1].default_value == pytest.approx(0.01 / 0.05)


def _feeds(sock, seen=None):
    """Every (node name, output socket name) upstream of an input socket."""
    seen = set() if seen is None else seen
    for link in sock.links:
        key = (link.from_node.name, link.from_socket.name)
        if key not in seen:
            seen.add(key)
            for s in link.from_node.inputs:
                _feeds(s, seen)
    return seen


def test_weather_streaks_run_down_faces_facing_either_way():
    _build("plaza.facade.streaks=0.5")
    nodes = bpy.data.materials["FarFacade"].node_tree.nodes
    across = _feeds(nodes["weather_streaks"].inputs["Vector"])
    outs = {name for _, name in across}
    assert {"X", "Y", "Z"} <= outs        # along the face is x or y, whichever varies


def test_cantilever_concrete_can_be_darker_than_the_facade():
    cfg = _build("plaza.cantilever.shade=0.5")
    nodes = bpy.data.materials["Concrete"].node_tree.nodes
    base = [n for n in nodes if n.type == "BSDF_PRINCIPLED"][0].inputs["Base Color"]
    assert base.is_linked                 # the shaded mix, not the socket default, is what renders
    mix = base.links[0].from_node
    colour = [s for s in mix.inputs if s.name == "A" and s.type == "RGBA"][0].default_value
    want = [0.5 * v for v in cfg["plaza"]["facade"]["color"]]
    assert list(colour)[:3] == pytest.approx(want, abs=1e-4)


def test_cantilever_shade_defaults_to_the_facade_colour():
    assert config.DEFAULTS["plaza"]["cantilever"]["shade"] == 1.0


def test_lobby_overhang_sets_the_glass_further_back_from_the_front_edge_only():
    cfg = _build("plaza.cantilever.lobby_overhang=5.0")
    c = cfg["plaza"]["cantilever"]
    (_, ly0, _), (_, ly1, _) = _bounds("Lobby")
    (_, cy0, _), (_, cy1, _) = _bounds("Cantilever")
    assert ly0 == pytest.approx(cy0 + c["lobby_inset"] + 5.0, abs=1e-3)
    assert ly1 == pytest.approx(cy1 - c["lobby_inset"], abs=1e-3)   # the back stays put
    y = bpy.data.objects["Lobby.lamp"].location[1]
    assert cy0 < y < ly0                # the lamp still hangs in front of the glass


def test_lobby_overhang_defaults_to_none():
    assert config.DEFAULTS["plaza"]["cantilever"]["lobby_overhang"] == 0.0


def _base_colour_feeds(mat_name):
    nodes = bpy.data.materials[mat_name].node_tree.nodes
    names = set()
    for n in nodes:
        if n.type == "BSDF_PRINCIPLED":
            names |= {name for name, _ in _feeds(n.inputs["Base Color"])}
    return names


def _feeds_normal(mat_name):
    nodes = bpy.data.materials[mat_name].node_tree.nodes
    names = set()
    for n in nodes:
        if n.type == "BSDF_PRINCIPLED":
            names |= {name for name, _ in _feeds(n.inputs["Normal"])}
    return names


def test_concrete_grain_textures_the_facade_and_the_block():
    _build("plaza.facade.grain=0.5")
    for mat in ("Facade", "FacadeFrame", "Concrete"):
        assert "concrete_grain" in _base_colour_feeds(mat), mat
        assert "concrete_grain" in _feeds_normal(mat), mat      # pores read in the light too


def test_concrete_grain_is_off_by_default():
    assert config.DEFAULTS["plaza"]["facade"]["grain"] == 0.0
    _build("plaza.facade.grain=0.0")
    for mat in ("Facade", "FacadeFrame", "Concrete"):
        assert "concrete_grain" not in bpy.data.materials[mat].node_tree.nodes, mat


def test_window_interior_varies_the_glow_inside_lit_windows():
    _build("plaza.facade.interior=0.6")
    nodes = bpy.data.materials["Facade"].node_tree.nodes
    em = [n for n in nodes if n.type == "EMISSION"][0]
    assert "window_interior" in {name for name, _ in _feeds(em.inputs["Strength"])}


def test_window_interior_is_off_by_default():
    assert config.DEFAULTS["plaza"]["facade"]["interior"] == 0.0
    _build("plaza.facade.interior=0.0")
    assert "window_interior" not in bpy.data.materials["Facade"].node_tree.nodes


def test_paving_aggregate_speckles_the_stone():
    _build("plaza.ground.aggregate=0.4")
    assert "paving_aggregate" in _base_colour_feeds("WetPaving")


def test_paving_aggregate_is_off_by_default():
    assert config.DEFAULTS["plaza"]["ground"]["aggregate"] == 0.0
    _build("plaza.ground.aggregate=0.0")
    assert "paving_aggregate" not in bpy.data.materials["WetPaving"].node_tree.nodes


def _leaf_faces(name):
    me = bpy.data.objects[name].data
    return [p for p in me.polygons if me.materials[p.material_index].name.startswith("PlazaLeaves")]


def test_crown_detail_gives_finer_smooth_shaded_crowns():
    _build("plaza.crown_detail=0")
    coarse = len(_leaf_faces("Tree.0"))
    _build("plaza.crown_detail=1")
    fine = _leaf_faces("Tree.0")
    assert len(fine) > 2 * coarse
    assert all(p.use_smooth for p in fine)


def test_crown_detail_is_off_by_default():
    assert config.DEFAULTS["plaza"]["crown_detail"] == 0


def _mist_mix():
    ng = bpy.context.scene.compositing_node_group
    return next((n for n in ng.nodes if n.bl_idname == "ShaderNodeMix" and n.label == "Mist"), None)


def test_mist_fades_distance_toward_the_sky():
    cfg = _build("render.mist.strength=0.4", "render.mist.start=12", "render.mist.depth=90")
    mix = _mist_mix()
    assert mix is not None and bpy.context.view_layer.use_pass_mist
    ms = bpy.context.scene.world.mist_settings
    assert (ms.start, ms.depth) == pytest.approx((12, 90))
    # the factor comes from the mist pass, scaled by the strength
    fac = mix.inputs["Factor"].links[0].from_node
    assert fac.bl_idname == "ShaderNodeMath" and fac.inputs[1].default_value == pytest.approx(0.4)
    assert fac.inputs[0].links[0].from_socket.name == "Mist"
    # and it fades to the sky's own radiance, so far blocks sink into it rather than greying over
    sky = [c * cfg["lights"]["world_strength"] for c in cfg["palette"]["world"]]
    assert list(mix.inputs[7].default_value)[:3] == pytest.approx(sky, rel=1e-3)
    # in the image path: the render goes in, and the faded image goes on to bloom and the lens
    assert mix.inputs[6].links[0].from_socket.name == "Image"
    assert mix.outputs[2].links and mix.outputs[2].links[0].to_node.bl_idname == "CompositorNodeGlare"


def test_mist_is_off_by_default():
    _build("render.mist.strength=0")
    assert _mist_mix() is None
    assert not bpy.context.view_layer.use_pass_mist


def test_crt_window_puts_the_screensaver_crt_on_a_dark_window_sill():
    cfg = _build("plaza.crt_window.enabled=true", "plaza.crt_window.bay=5", "plaza.crt_window.floor=2")
    from wavegen.plaza_crt import place_crt, window
    placed = place_crt(cfg)
    rig = bpy.data.objects["Computer.rig"]
    assert tuple(rig.location) == pytest.approx(placed["computer"]["location"])
    assert "Computer.screen" in bpy.data.objects
    assert not any(o.name.startswith("Keyboard") for o in bpy.data.objects)
    assert "Desk" not in bpy.data.objects
    # an unlit office behind it: dark glass over that one window, just proud of the face
    pane = bpy.data.objects["Facade.crt_window"]
    w = window(cfg["plaza"]["facade"], cfg["camera"]["location"], 5, 2)
    lo, hi = _bounds("Facade.crt_window")
    assert hi[2] - lo[2] == pytest.approx(w["size"][1], abs=0.02)
    assert lo[2] == pytest.approx(w["sill"][2], abs=0.02)
    assert not any(n.type == "EMISSION" for n in pane.active_material.node_tree.nodes)


def test_crt_window_is_off_in_the_plaza_by_default():
    _build("plaza.crt_window.enabled=false")
    assert "Computer.rig" not in bpy.data.objects
    assert "Facade.crt_window" not in bpy.data.objects


def _out_from_glass(names, cfg):
    """How far the named meshes reach out from the window glass (min, max), in metres."""
    from wavegen.plaza_crt import place_crt, resolve, window
    f = cfg["plaza"]["facade"]
    w = window(f, cfg["camera"]["location"], *resolve(f, place_crt(cfg)["plaza"]["crt_window"]))
    (sx, sy, _), (nx, ny) = w["sill"], w["out"]
    dg = bpy.context.evaluated_depsgraph_get()
    ds = [(q.x - sx) * nx + (q.y - sy) * ny
          for o in bpy.data.objects if o.type == "MESH" and names(o.name) and not o.name.endswith("Cut")
          for q in (o.matrix_world @ v.co for v in o.evaluated_get(dg).to_mesh().vertices)]
    return min(ds), max(ds)


@pytest.mark.parametrize("yaw, scale", [(30, 1.2), (0, 1.0), (-40, 1.0)])
def test_the_window_crt_stays_in_front_of_the_glass_with_its_foot_on_the_beam(yaw, scale):
    cfg = _build("plaza.crt_window.enabled=true", f"plaza.crt_window.yaw={yaw}", f"plaza.crt_window.scale={scale}")
    near, _ = _out_from_glass(lambda n: n.startswith("Computer"), cfg)
    assert near > 0.015                       # clear of the dark pane, which stands 0.5-1.5 cm proud
    _, foot = _out_from_glass(lambda n: n == "Computer.foot", cfg)
    assert foot <= cfg["plaza"]["facade"]["relief"]


def test_the_lobby_has_depth_and_a_light_strip_only_when_asked():
    from wavegen.scene import build_scene
    off = ["plaza.facade.lobby_depth=0", "plaza.cantilever.strip.strength=0"]
    build_scene(config.load("rain_plaza", off))
    assert "Cantilever.strip" not in bpy.data.objects
    assert "lobby_pools" not in bpy.data.materials["LobbyGlass"].node_tree.nodes
    cfg = config.load("rain_plaza", ["plaza.facade.lobby_depth=0.8", "plaza.cantilever.strip.strength=9"])
    build_scene(cfg)
    assert "lobby_pools" in bpy.data.materials["LobbyGlass"].node_tree.nodes
    strip = bpy.data.objects["Cantilever.strip"]
    (_, y0, z0), (x1, _, _) = cfg["plaza"]["cantilever"]["min"], cfg["plaza"]["cantilever"]["max"]
    pts = [strip.matrix_world @ v.co for v in strip.data.vertices]
    assert max(p.z for p in pts) <= z0 + 0.2 and min(p.y for p in pts) < y0 and max(p.x for p in pts) > x1   # proud of both seen edges
