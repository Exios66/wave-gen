"""Stone lanterns, basins and boulders built in code."""
import json

import pytest

bpy = pytest.importorskip("bpy")

from mathutils import Vector  # noqa: E402

from wavegen import config  # noqa: E402
from wavegen.scene import build_scene  # noqa: E402

LIGHT = ["atmosphere.dust_count=0", "atmosphere.haze_density=0", "computer.enabled=false"]
ITEMS = [{"kind": "toro_lantern", "at": [-4.5, 9.0, 0.0], "yaw": 20, "height": 1.6},
         {"kind": "stone_basin", "at": [-5.0, 4.0, 0.0], "height": 0.5},
         {"kind": "boulder", "at": [7.2, 4.5, 0.0], "height": 0.6}]


def _build(items=ITEMS, *sets):
    cfg = config.load("poolrooms", LIGHT + [f"scenery.objects={json.dumps(items)}", *sets])
    build_scene(cfg)
    bpy.context.view_layer.update()
    return cfg


def _bounds(root):
    pts = [o.matrix_world @ Vector(c) for o in root.children_recursive if o.type == "MESH"
           for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


def test_each_scenery_item_stands_where_asked_at_its_height():
    _build()
    for i, item in enumerate(ITEMS):
        root = bpy.data.objects[f"Scenery.{i}.{item['kind']}"]
        assert root["kind"] == item["kind"]
        lo, hi = _bounds(root)
        x, y, z = item["at"]
        assert lo.z == pytest.approx(z, abs=0.02), item["kind"]
        assert hi.z == pytest.approx(z + item["height"], abs=0.02), item["kind"]
        assert abs((lo.x + hi.x) / 2 - x) < 0.1 and abs((lo.y + hi.y) / 2 - y) < 0.1, item["kind"]


def test_a_lantern_glows_warm():
    cfg = _build()
    root = bpy.data.objects["Scenery.0.toro_lantern"]
    lights = [o for o in root.children_recursive if o.type == "LIGHT"]
    assert lights
    assert tuple(lights[0].data.color) == pytest.approx(tuple(cfg["palette"]["warm_light"]))


def test_moss_grows_on_top_of_stones():
    _build()
    stone = bpy.data.objects["Scenery.2.boulder"].children[0].active_material
    assert "moss_mask" in stone.node_tree.nodes


def test_no_scenery_unless_asked():
    build_scene(config.load("poolrooms", LIGHT))
    assert not any(o.name.startswith("Scenery.") for o in bpy.data.objects)
