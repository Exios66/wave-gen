"""The atmosphere kit: underwater lamps, water-light on the walls, neon, the sunset disc, steam, glowing lilies.
Skipped automatically when bpy is unavailable."""
import pytest

bpy = pytest.importorskip("bpy")

from mathutils import Vector  # noqa: E402

from wavegen import config, layout  # noqa: E402
from wavegen.scene import build_scene  # noqa: E402
from wavegen.scene.loopcheck import driven_values, loop_mismatches  # noqa: E402

LIGHT = ["atmosphere.dust_count=0", "atmosphere.haze_density=0", "computer.enabled=false"]
KIT = ("PoolLamp", "Neon", "Sunset", "Steam")


def _build(*sets, preset="poolrooms"):
    cfg = config.load(preset, LIGHT + list(sets))
    build_scene(cfg)
    bpy.context.view_layer.update()
    return cfg


def _named(prefix, kind=None):
    return [o for o in bpy.data.objects if o.name.startswith(prefix) and (kind is None or o.type == kind)]


def _corners(o):
    return [o.matrix_world @ Vector(c) for c in o.bound_box]


def test_the_kit_is_off_by_default():
    _build()
    assert not any(_named(p) for p in KIT)
    water = bpy.data.materials["Water"].node_tree
    assert "shimmer" not in water.nodes                       # the approved look renders exactly as before


def test_pool_lamps_sit_under_water_and_face_into_the_pool():
    cfg = _build("lights.pool_lamps.power=100", "lights.pool_lamps.per_side=4")
    pool = cfg["pool"]
    lamps = _named("PoolLamp", "LIGHT")
    assert len(lamps) == 8 and len(_named("PoolLamp", "MESH")) == 8
    cx = sum(pool["x"]) / 2
    for o in lamps:
        x, y, z = o.matrix_world.translation
        assert -pool["depth"] < z < pool["water_level"]
        assert pool["x"][0] < x < pool["x"][1] and pool["y"][0] < y < pool["y"][1]
        aim = o.matrix_world.to_3x3() @ Vector((0, 0, -1))
        assert aim.x * (cx - x) > 0                            # across the water, away from its own wall


def test_pool_lamps_keep_clear_of_the_notch():
    cfg = _build("lights.pool_lamps.power=100", "lights.pool_lamps.per_side=5")
    nw, nd = cfg["pool"]["notch"]
    px0, py1 = cfg["pool"]["x"][0], cfg["pool"]["y"][1]
    for o in _named("PoolLamp"):
        x, y, _ = o.matrix_world.translation
        assert not (x < px0 + nw and y > py1 - nd)


def test_shimmer_moves_and_still_loops():
    cfg = _build("pool.shimmer=0.8")
    assert any('nodes["shimmer"]' in k for k in driven_values(1))
    assert loop_mismatches(cfg) == []


@pytest.mark.parametrize("wall", ["back", "left", "right"])
def test_neon_traces_each_arch_on_the_room_side_of_its_wall(wall):
    cfg = _build(f'lights.neon.walls=["{wall}"]')
    room = cfg["room"]
    tubes = _named("Neon")
    assert len(tubes) == len(room["back_arches"] if wall == "back" else room["side_arches"])
    x0, x1, y0, y1 = layout.room_box(cfg)
    for t in tubes:
        for c in _corners(t):
            assert x0 < c.x < x1 and y0 < c.y < y1 and 0 <= c.z < room["height"]


def test_neon_colours_take_turns_along_a_wall():
    _build('lights.neon.walls=["back"]', "lights.neon.colors=[[1,0,0],[0,0,1]]")
    cols = []
    for t in sorted(_named("Neon"), key=lambda o: o.matrix_world.translation.x + sum(c.x for c in _corners(o))):
        em = next(n for n in t.active_material.node_tree.nodes if n.type == "EMISSION")
        cols.append(tuple(round(v) for v in em.inputs["Color"].default_value[:3]))
    assert cols == [(1, 0, 0), (0, 0, 1), (1, 0, 0)]


def test_the_sunset_stands_in_its_arch_and_replaces_the_lamps_there():
    cfg = _build("lights.sunset.arch=1")
    sun = _named("Sunset", "MESH")[0]
    cs = _corners(sun)
    half = cfg["room"]["back_arches"][1] / 2
    assert min(c.x for c in cs) > -half and max(c.x for c in cs) < half
    assert min(c.y for c in cs) > cfg["room"]["depth"] + layout.Y0        # behind the wall, in the alcove
    centre = [o for o in bpy.data.objects if o.name.startswith(("Sconce.back.0.0", "AlcoveLight.back.0.0"))]
    assert centre == []
    assert [o for o in bpy.data.objects if o.name.startswith("Sconce.back.")]   # the other arches keep theirs


def test_a_sunset_wider_than_its_arch_is_refused():
    with pytest.raises(ValueError, match="sunset"):
        layout.check(config.load("poolrooms", ["lights.sunset.arch=0", "lights.sunset.radius=2.0"]))
    with pytest.raises(ValueError, match="sunset"):
        layout.check(config.load("poolrooms", ["lights.sunset.arch=7"]))


def test_steam_lies_on_the_water_and_loops():
    cfg = _build("atmosphere.steam.density=0.2")
    s = _named("Steam")[0]
    zs = [c.z for c in _corners(s)]
    assert cfg["pool"]["water_level"] < min(zs) and max(zs) == pytest.approx(
        cfg["pool"]["water_level"] + cfg["atmosphere"]["steam"]["height"], abs=0.02)
    assert not s.visible_shadow
    assert any('nodes["drift"]' in k for k in driven_values(1))
    assert loop_mismatches(cfg) == []


def test_glowing_lilies_shine_from_the_heart():
    _build("nature.lily_pads.enabled=true", "nature.lily_pads.glow=5")
    em = next(n for n in bpy.data.materials["LilyHeart"].node_tree.nodes if n.type == "EMISSION")
    assert em.inputs["Strength"].default_value > 5
    petal = next(n for n in bpy.data.materials["LilyPetal"].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    assert petal.inputs["Emission Strength"].default_value > 0


def test_the_sunset_is_seen_as_a_disc_and_lights_the_room_with_a_light_of_its_own():
    """The disc keeps its colours at a modest strength; an unseen light in front of it does the work."""
    cfg = _build("lights.sunset.arch=1", "lights.sunset.power=900")
    disc, lamp = _named("Sunset", "MESH")[0], _named("Sunset", "LIGHT")[0]
    assert disc.active_material.cycles.emission_sampling == "NONE"
    assert lamp.data.energy == 900 and not lamp.visible_camera and not lamp.visible_glossy
    assert lamp.matrix_world.translation.y < disc.matrix_world.translation.y
    aim = lamp.matrix_world.to_3x3() @ Vector((0, 0, -1))
    assert aim.y < -0.99                                       # out of the alcove, into the room
    top, bottom = cfg["lights"]["sunset"]["top"], cfg["lights"]["sunset"]["bottom"]
    assert lamp.data.color[1] == pytest.approx((top[1] + bottom[1]) / 2)


def test_a_sky_fills_the_sunset_alcove_behind_the_sun_and_nothing_else():
    cfg = _build("lights.sunset.arch=1", "lights.sunset.sky=[[0.05,0.02,0.2],[0.8,0.2,0.4]]")
    sky, disc = bpy.data.objects["SunsetSky"], bpy.data.objects["Sunset"]
    assert sky.active_material.cycles.emission_sampling == "NONE"
    assert min(c.y for c in _corners(sky)) > max(c.y for c in _corners(disc))      # behind the sun
    alcove = _corners(next(o for o in bpy.data.objects if o.name.startswith("Alcove.back.0.0")))
    for axis in (0, 2):                                                        # never into the next alcove
        assert min(c[axis] for c in _corners(sky)) >= min(c[axis] for c in alcove) - 1e-4
        assert max(c[axis] for c in _corners(sky)) <= max(c[axis] for c in alcove) + 1e-4
    assert cfg["lights"]["sunset"]["sky"]
    _build("lights.sunset.arch=1")
    assert "SunsetSky" not in bpy.data.objects


@pytest.mark.parametrize("preset", ["rose_natatorium", "lavender_hall"])
def test_a_computer_staged_across_the_room_stays_in_frame_all_loop(preset):
    from bpy_extras.object_utils import world_to_camera_view
    cfg = config.load(preset, ["atmosphere.dust_count=0"])
    build_scene(cfg)
    sc = bpy.context.scene
    (x, y, z), half = cfg["computer"]["location"], 0.25 * cfg["computer"]["scale"]
    for f in range(1, sc.frame_end + 1, 60):
        sc.frame_set(f)
        for a in (-half, half):
            for b in (-half, half):
                for h in (0.0, 2 * half):
                    p = world_to_camera_view(sc, sc.camera, Vector((x + a, y + b, z + h)))
                    assert 0.0 < p.x < 0.99 and 0.0 < p.y < 1.0 and p.z > 0, f"frame {f}"


def test_steam_stays_off_the_dry_step_in_the_pools_corner():
    cfg = _build("atmosphere.steam.density=0.2")
    (nw, nd), px0, py1 = cfg["pool"]["notch"], cfg["pool"]["x"][0], cfg["pool"]["y"][1]
    verts = [o.matrix_world @ v.co for o in _named("Steam") for v in o.data.vertices]
    assert verts and not any(v.x < px0 + nw - 1e-3 and v.y > py1 - nd + 1e-3 for v in verts)


def test_neon_follows_a_catenary_arch_at_an_even_distance():
    cfg = _build('lights.neon.walls=["back"]', "room.catenary=0.8", "room.nested_arch=null")
    ne, sur = cfg["lights"]["neon"], cfg["room"]["arch_surround"]["width"]
    grow = sur + ne["offset"]
    for tube in _named("Neon.back"):
        us = [p.co.x for p in tube.data.splines[0].points]
        w = max(us) - min(us) - 2 * grow
        crown = max(p.co.z for p in tube.data.splines[0].points)
        spring = min(cfg["room"]["spring_height"], cfg["room"]["height"] - 0.6 - 0.8 * w)
        assert crown == pytest.approx(spring + 0.8 * w + grow, abs=0.03)
