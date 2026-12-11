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
    for n in ("Water", "Computer.body", "Wall.back", "Ceiling"):
        assert n not in names, n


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
    cfg = config.load("rain_plaza", ["plaza.facade.relief=0", "render.seconds=2", "render.fps=10"])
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
