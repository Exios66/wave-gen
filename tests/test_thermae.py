"""The bathhouse kit: a colonnade with uplights, a glass roof under the stars, marble, pool steps, loungers and daybeds.
Skipped automatically when bpy is unavailable."""
import copy

import pytest

from wavegen import config, layout

ROOM = ["room.column=false", "pool.notch=null", "pool.x=[-3.1,3.1]", "pool.y=[1.4,17.0]", "room.width=17.0"]
COLS = ROOM + ["room.colonnade.per_side=4", "room.colonnade.gap=1.6"]


def _cfg(*sets):
    return config.load("poolrooms", list(sets))


# ---- floor plan (no Blender needed) ----------------------------------------

def test_the_colonnade_runs_down_both_sides_of_the_pool_on_dry_floor():
    cfg = _cfg(*COLS)
    layout.check(cfg)
    spots = layout.colonnade_spots(cfg)
    assert len(spots) == 8 and layout.colonnade_spots(_cfg()) == []
    half = cfg["room"]["colonnade"]["size"] / 2
    for x, y in spots:
        assert abs(x) == pytest.approx(3.1 + 1.6)
        assert layout.pool_gap(cfg, x, y) > half
    assert {y for x, y in spots if x < 0} == {y for x, y in spots if x > 0}          # they stand in pairs


@pytest.mark.parametrize("bad, word", [("room.colonnade.gap=0.5", "pool"), ("room.colonnade.gap=5.2", "wall")])
def test_a_colonnade_in_the_pool_or_the_wall_is_refused(bad, word):
    with pytest.raises(ValueError, match=f"colonnade.*{word}"):
        layout.check(_cfg(*COLS, bad))


def test_loungers_need_gaps_between_columns_and_daybeds_need_floor_beyond_the_pool():
    cfg = _cfg(*COLS, "room.lounge.per_side=3", "room.lounge.daybeds=2")
    layout.check(cfg)
    beds, day = layout.lounger_spots(cfg), layout.daybed_spots(cfg)
    assert len(beds) == 6 and len(day) == 2
    for x, y in beds:
        assert min(abs(y - cy) for cx, cy in layout.colonnade_spots(cfg)) > 1.0
    for x, y in day:
        assert layout.pool_gap(cfg, x, y) > layout.DAYBED_R
    with pytest.raises(ValueError, match="lounge"):
        layout.check(_cfg(*COLS, "room.lounge.per_side=4"))
    with pytest.raises(ValueError, match="daybed"):
        layout.check(_cfg(*COLS, "room.lounge.daybeds=2", "pool.y=[1.4,21.5]"))


def test_loungers_over_the_water_and_daybeds_in_a_wall_are_refused():
    with pytest.raises(ValueError, match="lounger.*pool"):
        layout.check(_cfg(*COLS, "room.colonnade.gap=0.95", "room.lounge.per_side=3"))
    with pytest.raises(ValueError, match="daybed.*outside the room"):
        layout.check(_cfg(*COLS, "room.lounge.daybeds=7"))


def test_variants_keep_the_bathhouse_standing():
    base = _cfg(*COLS, "room.lounge.per_side=3", "room.lounge.daybeds=2", "room.glass_roof.enabled=true",
                "room.ceiling_tray.inset=4.2")
    for seed in range(40):
        v = config.mutate(copy.deepcopy(base), seed)
        layout.check(v)
        assert v["pool"]["x"][0] == pytest.approx(-v["pool"]["x"][1])                # still symmetrical
        assert v["room"]["column"] is False                                         # no pier among the columns


# ---- the built scene --------------------------------------------------------

bpy = pytest.importorskip("bpy")
from mathutils import Vector  # noqa: E402

from wavegen.scene import build_scene  # noqa: E402
from wavegen.scene.loopcheck import loop_mismatches  # noqa: E402

LIGHT = ["atmosphere.dust_count=0", "atmosphere.haze_density=0", "computer.enabled=false", "desk.enabled=false"]
KIT = ("Column.", "ColumnUplight", "GlassRoof", "NightSky", "MoonLight", "PoolStep", "Lounger", "Daybed", "Impost")


def _build(*sets):
    cfg = _cfg(*LIGHT, *sets)
    build_scene(cfg)
    bpy.context.view_layer.update()
    return cfg


def _named(prefix, kind=None):
    return [o for o in bpy.data.objects if o.name.startswith(prefix) and (kind is None or o.type == kind)]


def _bounds(objs):
    pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    return [min(p[k] for p in pts) for k in range(3)], [max(p[k] for p in pts) for k in range(3)]


def test_the_kit_is_off_by_default():
    _build()
    assert not any(_named(p) for p in KIT)
    assert "vein" not in bpy.data.materials["Plaster"].node_tree.nodes


def test_columns_stand_from_the_floor_to_the_ceiling_each_with_its_uplight():
    cfg = _build(*COLS, "room.colonnade.uplight.power=80")
    cols = _named("Column.", "MESH")
    assert len(cols) == 8 and len({o.data.name for o in cols}) == 1                  # one shared mesh
    lo, hi = _bounds(cols[:1])
    assert lo[2] == pytest.approx(0, abs=0.01) and hi[2] == pytest.approx(cfg["room"]["height"], abs=0.02)
    ups = _named("ColumnUplight", "LIGHT")
    assert len(ups) == 8
    for o in ups:
        x, y, z = o.matrix_world.translation
        assert layout.pool_gap(cfg, x, y) > 0 and 0 < z < 0.3
        assert (o.matrix_world.to_3x3() @ Vector((0, 0, -1))).z > 0.9                # shining up the shaft


def test_the_glass_roof_opens_the_ceiling_to_a_night_sky():
    cfg = _build(*COLS, "room.glass_roof.enabled=true", "room.glass_roof.moon_power=300", "room.ceiling_tray.inset=4.2")
    dg = bpy.context.evaluated_depsgraph_get()
    pool_mid = Vector((0.31, sum(cfg["pool"]["y"]) / 2 + 0.17, 1.0))
    ok, _, _, _, hit, _ = bpy.context.scene.ray_cast(dg, pool_mid, Vector((0.02, 0.01, 1)).normalized())
    assert ok and hit.name.startswith(("NightSky", "GlassRoof"))                      # nothing of the ceiling in the way
    ok, _, _, _, hit, _ = bpy.context.scene.ray_cast(dg, Vector((-7.9, 8.0, 1.0)), Vector((0, 0, 1)))
    assert ok and not hit.name.startswith("NightSky")                                # the aisles stay roofed
    lo, hi = _bounds(_named("GlassRoof"))
    assert lo[2] >= cfg["room"]["height"] and hi[2] - lo[2] >= cfg["room"]["glass_roof"]["rise"]
    assert bpy.data.objects["NightSky"].active_material.cycles.emission_sampling == "NONE"
    assert not bpy.data.objects["MoonLight"].visible_glossy
    assert loop_mismatches(cfg) == []                                                # the stars twinkle in a loop


def test_marble_veins_the_plaster():
    _build("room.marble.amount=0.7")
    assert "vein" in bpy.data.materials["Plaster"].node_tree.nodes


def test_steps_lead_down_into_the_far_end_of_the_pool():
    cfg = _build(*ROOM, "pool.steps=4")
    steps = sorted(_named("PoolStep"), key=lambda o: -_bounds([o])[1][2])
    assert len(steps) == 4
    tops = [_bounds([o])[1][2] for o in steps]
    fronts = [_bounds([o])[0][1] for o in steps]
    assert tops == sorted(tops, reverse=True) and fronts == sorted(fronts, reverse=True)   # lower ones reach further out
    assert tops[0] < cfg["pool"]["water_level"] and tops[-1] > -cfg["pool"]["depth"]


def test_loungers_and_daybeds_rest_on_the_floor():
    _build(*COLS, "room.lounge.per_side=3", "room.lounge.daybeds=2")
    assert all([m.type for m in o.modifiers] == ["BEVEL"] for o in _named("Lounger"))      # every one, not just the first
    assert len(_named("Lounger")) == 6 and len(_named("Daybed.")) == 2
    for o in _named("Lounger") + _named("Daybed."):
        lo, hi = _bounds([o])
        assert -0.02 <= lo[2] < 0.05 and hi[2] < 1.4


def test_imposts_cap_the_piers_where_arches_spring():
    cfg = _build("room.imposts=true")
    n = len(cfg["room"]["back_arches"]) + 2 * len(cfg["room"]["side_arches"])
    assert len(_named("Impost")) == 2 * n


def test_steam_can_spread_over_the_floor_around_the_pool():
    cfg = _build(*ROOM, "atmosphere.steam.density=0.2", "atmosphere.steam.spread=2.0")
    lo, hi = _bounds(_named("Steam"))
    assert lo[0] == pytest.approx(cfg["pool"]["x"][0] - 2.0, abs=0.05) and hi[1] == pytest.approx(cfg["pool"]["y"][1] + 2.0, abs=0.05)


def test_wobble_bends_the_caustic_web_only_when_asked():
    _build()
    assert "caustics.wobble" not in bpy.data.materials["PoolTile"].node_tree.nodes
    cfg = _build("pool.caustics.wobble=0.4")
    assert "caustics.wobble" in bpy.data.materials["PoolTile"].node_tree.nodes
    assert loop_mismatches(cfg) == []


def test_no_sky_shows_through_the_floor_under_the_arches():
    """The walls stand on the floor's edge, so each archway needs a sill or the sky dome glows up through it."""
    cfg = _build(*COLS, "room.glass_roof.enabled=true", "room.ceiling_tray.inset=4.2")
    x0, x1, _, y1 = layout.room_box(cfg)
    t = cfg["room"]["wall_thickness"]
    dg = bpy.context.evaluated_depsgraph_get()
    arch_y = next(o for o in bpy.data.objects if o.name.startswith("Alcove.left"))
    ay = sum((arch_y.matrix_world @ Vector(c)).y for c in arch_y.bound_box) / 8
    for p in ((x0 - t / 2, ay), (x1 + t / 2, ay), (0.0, y1 + t / 2)):
        ok, _, _, _, hit, _ = bpy.context.scene.ray_cast(dg, Vector((*p, 1.0)), Vector((0, 0, -1)))
        assert ok and hit.name.startswith("Floor"), p
