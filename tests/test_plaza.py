"""The rain plaza: an outdoor scene kind (brutalist courtyard at blue hour, in rain)."""
import pytest

from wavegen import config
from wavegen.loop import eval_expr, phase_expr


def test_phase_ramp_advances_whole_turns_per_loop():
    e = phase_expr(7, 120)
    assert eval_expr(e, 1) == 0
    assert eval_expr(e, 121) == pytest.approx(7)
    assert 0 < eval_expr(e, 60) < 7


def test_rain_plaza_preset_is_the_plaza_kind():
    cfg = config.load("rain_plaza")
    assert cfg["kind"] == "plaza"
    assert not cfg["computer"]["enabled"] and not cfg["desk"]["enabled"]


def test_an_unknown_scene_kind_is_refused():
    with pytest.raises(ValueError, match="kind"):
        config.load("poolrooms", ['kind="castle"'])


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


def test_plaza_variants_change_the_plaza_not_just_the_poolroom():
    base = config.load("rain_plaza")
    a, b = config.mutate(base, 7), config.mutate(base, 7)
    assert a == b                                           # deterministic per seed
    pa, pb = base["plaza"], a["plaza"]
    assert pb["facade"]["bay"] != pa["facade"]["bay"]
    assert pb["facade"]["lit"] != pa["facade"]["lit"]
    assert pb["cantilever"]["max"] != pa["cantilever"]["max"]
    assert pb["trees"] != pa["trees"]
    c = a["plaza"]["cantilever"]
    assert all(lo < hi for lo, hi in zip(c["min"], c["max"]))  # still a box
    assert 0 <= pb["facade"]["lit"] <= 1


def test_plaza_variants_at_zero_strength_keep_the_plaza():
    base = config.load("rain_plaza")
    assert config.mutate(base, 7, 0.0)["plaza"] == base["plaza"]
