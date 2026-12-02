"""Deshojo maples with falling and floating leaves."""
import pytest

bpy = pytest.importorskip("bpy")

from mathutils import Vector  # noqa: E402

from wavegen import config  # noqa: E402
from wavegen.scene import build_scene  # noqa: E402
from wavegen.scene.loopcheck import loop_mismatches  # noqa: E402

LIGHT = ["atmosphere.dust_count=0", "atmosphere.haze_density=0", "computer.enabled=false"]
MAPLE = ["nature.trees.enabled=true", "nature.trees.spots=[[7.0,11.0,4.5]]", "nature.trees.leaves=300"]


def _build(*sets):
    cfg = config.load("poolrooms", LIGHT + list(sets))
    build_scene(cfg)
    bpy.context.view_layer.update()
    return cfg


def _verts(name):
    o = bpy.data.objects[name]
    return [o.matrix_world @ v.co for v in o.data.vertices]


def test_a_maple_stands_on_the_floor_and_is_scarlet():
    cfg = _build(*MAPLE)
    assert min(v.z for v in _verts("Maple.0.wood")) == pytest.approx(0.0, abs=0.02)
    assert max(v.z for v in _verts("Maple.0.leaves")) == pytest.approx(4.5, abs=0.3)
    mat = bpy.data.objects["Maple.0.leaves"].active_material
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    assert tuple(bsdf.inputs["Base Color"].default_value)[:3] == pytest.approx(tuple(cfg["palette"]["maple_leaf"]))


def test_a_maple_sways_from_its_foot():
    _build(*MAPLE)
    root = bpy.data.objects["Maple.0"]
    assert bpy.data.objects["Maple.0.leaves"].parent is root
    assert root.animation_data and len(root.animation_data.drivers) == 2


def test_a_maple_by_the_wall_keeps_its_leaves_inside():
    cfg = _build("nature.trees.enabled=true", "nature.trees.spots=[[7.6,11.0,4.5]]", "nature.trees.leaves=300")
    assert max(v.x for v in _verts("Maple.0.leaves")) < cfg["room"]["width"] / 2


def test_falling_leaves_loop_without_python():
    cfg = _build(*MAPLE, "nature.trees.falling.count=6")
    falls = [o for o in bpy.data.objects if o.name.startswith("MapleFall.")]
    assert len(falls) == 6
    drivers = [d for o in falls for d in o.animation_data.drivers]
    assert drivers and all(d.driver.is_simple_expression for d in drivers)
    assert loop_mismatches(cfg) == []


def test_falling_leaves_land_in_the_pool():
    cfg = _build(*MAPLE, "nature.trees.falling.count=6")
    (x0, x1), (y0, y1) = cfg["pool"]["x"], cfg["pool"]["y"]
    sc = bpy.context.scene
    for o in (o for o in bpy.data.objects if o.name.startswith("MapleFall.")):
        # find the frame it touches down: its height reaches the water
        for f in range(1, sc.frame_end + 1, 3):
            sc.frame_set(f)
            if o.location.z <= cfg["pool"]["water_level"] + 0.01:
                assert x0 < o.location.x < x1 and y0 < o.location.y < y1, o.name
                break
        else:
            pytest.fail(f"{o.name} never reaches the water")


def test_floating_leaves_rest_on_the_water_inside_the_pool():
    cfg = _build(*MAPLE, "nature.trees.floating.count=12")
    (x0, x1), (y0, y1) = cfg["pool"]["x"], cfg["pool"]["y"]
    floats = [o for o in bpy.data.objects if o.name.startswith("MapleFloat.")]
    assert len(floats) == 12
    for o in floats:
        assert x0 < o.location.x < x1 and y0 < o.location.y < y1
        assert o.location.z == pytest.approx(cfg["pool"]["water_level"], abs=0.02)
    assert loop_mismatches(cfg) == []


def test_no_maples_unless_asked():
    _build()
    assert not any(o.name.startswith("Maple") for o in bpy.data.objects)
