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


def test_a_cantilever_too_shallow_for_its_lobby_is_refused_before_the_build():
    from wavegen import layout
    # 14 m deep: 2 x 2.5 m of inset plus 13 m of overhang leaves no room for the glass
    cfg = config.load("rain_plaza", ["plaza.cantilever.lobby_overhang=13"])
    with pytest.raises(ValueError, match="lobby_overhang"):
        layout.check(cfg)


def test_the_shipped_plaza_lobby_fits_under_its_cantilever():
    from wavegen import layout
    layout.check(config.load("rain_plaza"))
