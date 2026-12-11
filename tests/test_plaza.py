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


@pytest.mark.parametrize("key", ["plaza.rain.cycles", "plaza.ground.ripple_cycles"])
def test_plaza_loop_cycles_must_be_whole(key):
    with pytest.raises(ValueError, match="whole number"):
        config.load("rain_plaza", [f"{key}=30.5"])
    config.load("rain_plaza", [f"{key}=30.0"])          # a whole float is fine


def test_plaza_variants_keep_room_for_the_lobby():
    tight = config.load("rain_plaza", ["plaza.cantilever.max=[-3.0,16.2,18.0]"])   # 4.2 deep, inset 2
    for seed in range(60):
        c = config.mutate(tight, seed, 1.0)["plaza"]["cantilever"]
        i = c["lobby_inset"]
        assert c["max"][0] - c["min"][0] - i > 0.5, seed
        assert c["max"][1] - c["min"][1] - 2 * i > 0.5, seed


def test_plaza_variants_keep_room_for_the_lobby_behind_an_overhang():
    tight = config.load("rain_plaza", ["plaza.cantilever.max=[-3.0,20.2,18.0]",
                                       "plaza.cantilever.lobby_overhang=4.0"])   # 8.2 deep
    for seed in range(60):
        c = config.mutate(tight, seed, 1.0)["plaza"]["cantilever"]
        depth = c["max"][1] - c["min"][1] - 2 * c["lobby_inset"] - c["lobby_overhang"]
        assert depth > 0.5, seed


def _crt(*sets):
    from wavegen.plaza_crt import place_crt
    return place_crt(config.load("rain_plaza", list(sets)))


def test_crt_window_is_off_by_default():
    assert config.DEFAULTS["plaza"]["crt_window"]["enabled"] is False
    assert _crt("plaza.crt_window.enabled=false")["computer"]["enabled"] is False


def test_crt_window_sits_the_computer_on_a_window_sill_facing_the_plaza():
    import math
    cfg = _crt("plaza.crt_window.enabled=true", "plaza.crt_window.bay=5", "plaza.crt_window.floor=2",
               "plaza.crt_window.yaw=0")
    f, cc = cfg["plaza"]["facade"], cfg["computer"]
    assert cc["enabled"] and cc["keyboard"]["enabled"] is False     # no keyboard hanging off a sill
    (sx, sy), (ex, ey) = f["start"], f["end"]
    length = math.dist(f["start"], f["end"])
    ux, uy = (ex - sx) / length, (ey - sy) / length
    x, y, z = cc["location"]
    # half way along bay 5, on the floor beam that is the sill of the storey-2 window
    assert (x - sx) * ux + (y - sy) * uy == pytest.approx(5.5 * f["bay"])
    assert z == pytest.approx(2 * f["floor_height"] + f["floor_height"] * (1 - f["window"][1]) / 2)
    # in front of the glass, inside the frame's recess, on the camera's side of the face
    off = (x - sx) * -uy + (y - sy) * ux
    cam = cfg["camera"]["location"]
    side = (cam[0] - sx) * -uy + (cam[1] - sy) * ux
    assert 0.2 < abs(off) < f["relief"] - 0.2 and off * side > 0
    # the screen (the model's -Y) looks straight out of the window
    a = math.radians(cc["rotation_z"])
    fx, fy = math.sin(a), -math.cos(a)
    assert fx * -uy + fy * ux == pytest.approx(math.copysign(1.0, side))


def test_crt_window_yaw_turns_the_screen_off_square():
    a = _crt("plaza.crt_window.enabled=true", "plaza.crt_window.yaw=0")["computer"]["rotation_z"]
    b = _crt("plaza.crt_window.enabled=true", "plaza.crt_window.yaw=25")["computer"]["rotation_z"]
    assert b - a == pytest.approx(25.0)


def test_crt_window_keeps_to_a_window_the_facade_has():
    cfg = _crt("plaza.crt_window.enabled=true", "plaza.crt_window.bay=999", "plaza.crt_window.floor=99")
    f = cfg["plaza"]["facade"]
    assert cfg["computer"]["location"][2] + 0.5 < f["height"]
    assert cfg["plaza"]["crt_window"]["bay"] < math_floor_bays(f)


def math_floor_bays(f):
    import math
    return int(math.dist(f["start"], f["end"]) // f["bay"])


def test_crt_window_refuses_a_crt_too_big_for_its_sill():
    with pytest.raises(ValueError, match="foot needs"):
        _crt("plaza.crt_window.enabled=true", "plaza.crt_window.yaw=-45", "plaza.crt_window.scale=1.4")


def test_crt_window_refuses_a_facade_with_no_window_over_a_beam():
    # 4.2 m of shopfront and one 3.6 m storey up to 7 m: the first beam (7.2 m) is above the roof
    with pytest.raises(ValueError, match="no window"):
        _crt("plaza.crt_window.enabled=true", "plaza.facade.height=7")


def test_crt_window_needs_a_frame_to_sit_on():
    with pytest.raises(ValueError, match="relief"):
        _crt("plaza.crt_window.enabled=true", "plaza.facade.relief=0")

def test_a_cantilever_too_shallow_for_its_lobby_is_refused_before_the_build():
    from wavegen import layout
    # 14 m deep: 2 x 2.5 m of inset plus 13 m of overhang leaves no room for the glass
    cfg = config.load("rain_plaza", ["plaza.cantilever.lobby_overhang=13"])
    with pytest.raises(ValueError, match="lobby_overhang"):
        layout.check(cfg)


def test_the_shipped_plaza_lobby_fits_under_its_cantilever():
    from wavegen import layout
    layout.check(config.load("rain_plaza"))
