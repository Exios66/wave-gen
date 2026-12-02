import importlib.util
from pathlib import Path

import numpy as np

spec = importlib.util.spec_from_file_location("ar_eval", Path(__file__).parent.parent / "autoresearch" / "eval.py")
ar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ar)


def _scene(seed=0):
    rng = np.random.default_rng(seed)
    a = np.zeros((270, 480, 3), np.float32)
    a[:] = (0.55, 0.85, 0.92)
    a[100:200, 150:330] = (0.95, 0.84, 0.64)                      # warm alcove
    a[::12] *= 0.85                                              # tile lines
    return np.clip(a + rng.normal(0, 0.01, a.shape), 0, 1).astype(np.float32)


def test_identical_images_score_one():
    a = _scene()
    assert ar.score(ar.components(a, a)) > 0.99


def test_unlike_image_scores_lower():
    a = _scene()
    b = 1 - a[:, ::-1]
    assert ar.score(ar.components(b, a)) < ar.score(ar.components(a, a)) - 0.3


def test_reference_bezel_is_ignored():
    a = _scene()
    framed = np.zeros((300, 480, 3), np.float32)
    framed[30:] = a
    assert ar.score(ar.components(a, framed)) > 0.95


def test_unknown_preset_keys_are_reported():
    base = {"name": "", "render": {"samples": 1}, "palette": {"water": [0, 0, 0]}}
    assert ar.unknown_keys({"name": "x", "render": {"samples": 2, "bogus": 1}, "nope": 1}, base) == \
        ["render.bogus", "nope"]


def test_identical_flat_images_score_one():
    flat = np.full((270, 480, 3), 0.5, np.float32)
    assert ar.components(flat, flat)["layout"] == 1.0


def test_relative_out_dir_is_resolved_before_render(tmp_path, monkeypatch):
    seen = {}

    def fake_run(cmd, cwd=None, **kw):
        seen["out"] = cmd[cmd.index("-o") + 1]
        raise SystemExit("stop after capturing the render command")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ar.subprocess, "run", fake_run)
    try:
        ar.run("poolrooms", "", Path("rel_out"))
    except SystemExit:
        pass
    assert Path(seen["out"]).is_absolute() and Path(seen["out"]).parent == tmp_path / "rel_out"


def test_downsizing_averages_instead_of_picking_single_pixels():
    a = np.zeros((8, 8, 3))
    a[::2, ::2] = 1.0
    a[1::2, 1::2] = 1.0                           # one-pixel checkerboard
    small = ar._resize(a, 4, 4)
    assert small.shape == (4, 4, 3) and np.allclose(small, 0.5)


def test_uneven_shrink_weights_each_pixel_by_the_area_it_covers():
    row = np.tile([0.2, 0.8], 3)[None, :, None] * np.ones((1, 1, 3))      # 6 columns -> 4
    small = ar._resize(row, 4, 1)
    assert np.allclose(small[0, :, 0], [0.4, 0.4, 0.6, 0.6])
    ramp = np.arange(5.0)[:, None] * np.ones((1, 2))                       # 5 rows -> 3, no channel axis
    assert np.allclose(ar._resize(ramp, 2, 3)[:, 0], [0.4, 2.0, 3.6])


def test_resize_to_the_same_size_changes_nothing():
    a = np.random.default_rng(0).random((6, 9, 3))
    assert np.array_equal(ar._resize(a, 9, 6), a)


def test_every_reference_gets_its_own_side_by_side():
    from pathlib import Path
    paths = [ar.sbs_path(Path("o"), "poolrooms", i) for i in range(3)]
    assert paths[0] == Path("o/poolrooms_sbs.jpg") and len(set(paths)) == 3


def test_palette_component_is_averaged_over_kmeans_seeds():
    """One k-means seed moves the palette score by ~0.016, five times the loop's min delta."""
    from wavegen.analyze import _palette
    from wavegen import lookdev
    a, b = _scene(0), 1 - _scene(1)[:, ::-1] * 0.5
    assert len(ar.PALETTE_SEEDS) >= 8
    ra, rb = ar._resize(a, 480, 270), ar._resize(ar.crop_dark_border(b), 480, 270)
    per_seed = [max(0.0, 1 - lookdev.palette_distance(_palette(ra, seed=s), _palette(rb, seed=s)) / 0.5)
                for s in ar.PALETTE_SEEDS]
    assert abs(ar.components(a, b)["palette"] - float(np.mean(per_seed))) < 1e-9


def test_one_render_is_clustered_once_across_references(monkeypatch):
    """eval.run scores one render against three references; its k-means fits are the costly part (~1 s each)."""
    calls = []
    real = ar._palette
    monkeypatch.setattr(ar, "_palette", lambda px, seed=0: calls.append(seed) or real(px, seed=seed))
    ar._PALETTE_CACHE.clear()
    a = _scene(0)
    for ref in (_scene(1), _scene(2)):
        ar.components(a, ref)
    assert len(calls) == 3 * len(ar.PALETTE_SEEDS)     # the render once, then each reference


# ---------- round 3: mood-board targets, calm guards, per-target logs ----------

import pytest  # noqa: E402

dspec = importlib.util.spec_from_file_location("ar_dashboard", Path(__file__).parent.parent / "autoresearch" / "dashboard.py")


def _dashboard():
    mod = importlib.util.module_from_spec(dspec)
    dspec.loader.exec_module(mod)
    return mod


def test_moodboard_targets_default_to_moodboard_weights():
    t = ar.load_target("m", {"m": {"preset": "p", "refs": ["r"], "kind": "moodboard"}})
    assert t["weights"] == ar.MOODBOARD_WEIGHTS and t["weights"]["layout"] == 0.0


def test_reference_targets_keep_todays_weights():
    t = ar.load_target("r", {"r": {"preset": "p", "refs": ["r"]}})
    assert t["kind"] == "reference" and t["weights"] == ar.WEIGHTS


@pytest.mark.parametrize("w", [{**ar.WEIGHTS, "palette": 0.5}, {**ar.WEIGHTS, "sharpness": 0.0},
                               {k: v for k, v in ar.WEIGHTS.items() if k != "detail"}])
def test_bad_weights_are_refused(w):
    with pytest.raises(SystemExit, match="CRASH"):
        ar.load_target("m", {"m": {"preset": "p", "refs": ["r"], "kind": "moodboard", "weights": w}})


def test_an_unknown_kind_or_target_is_refused():
    with pytest.raises(SystemExit, match="CRASH"):
        ar.load_target("m", {"m": {"preset": "p", "refs": ["r"], "kind": "vibes"}})
    with pytest.raises(SystemExit, match="CRASH.*have: m"):
        ar.load_target("x", {"m": {"preset": "p", "refs": ["r"]}})


def test_a_portrait_reference_scores():
    rng = np.random.default_rng(0)
    c = ar.components(rng.random((270, 480, 3)), rng.random((900, 600, 3)), crop=False)
    assert set(c) == set(ar.WEIGHTS) and all(0.0 <= v <= 1.0 for v in c.values())


def test_moodboard_images_are_not_cropped():
    ref = np.full((90, 160, 3), 0.75)
    ref[:20] = 0.0                    # a dark band that is part of the photo, not a TV bezel
    assert ar.components(ref, ref, crop=False)["brightness"] == 1.0
    assert ar.components(ref, ref)["brightness"] < 1.0       # a video frame would lose the band as a bezel


def test_calm_counts_blown_and_crushed_pixels():
    img = np.full((10, 10, 3), 0.5)
    img[0] = 1.0
    img[1, :5] = 0.0
    c = ar.calm(img)
    assert c == pytest.approx({"clipped": 0.10, "crushed": 0.05})
    assert not ar.calm_ok(c)


def test_a_soft_image_is_calm():
    assert ar.calm_ok(ar.calm(np.full((10, 10, 3), 0.6)))


def test_logs_live_beside_each_target():
    assert ar.log_dir("poolrooms") == ar.HERE
    assert ar.log_dir("moss_onsen_court") == ar.HERE / "moss_onsen_court"


def test_dashboard_uses_the_latest_baseline_per_device():
    lines = [{"type": "config", "target": "t", "baseline": 0.80},
             {"type": "rebaseline", "score": 0.81},
             {"type": "rebaseline", "score": 0.70, "device": "GPU:L4"},
             {"type": "iteration", "iter": 1, "status": "keep", "score": 0.82, "desc": "a"},
             {"type": "iteration", "iter": 2, "status": "discard", "score": 0.71, "device": "GPU:L4", "desc": "b"}]
    md = _dashboard().render(lines)
    assert "| 1 | keep | 0.8200 | +0.0100 | unrecorded | a |" in md
    assert "| 2 | discard | 0.7100 | +0.0100 | GPU:L4 | b |" in md


def test_dashboard_measures_each_iteration_against_the_baseline_in_force_then():
    lines = [{"type": "config", "target": "t", "baseline": 0.80},
             {"type": "iteration", "iter": 1, "status": "discard", "score": 0.79, "desc": "a"},
             {"type": "rebaseline", "score": 0.85},
             {"type": "iteration", "iter": 2, "status": "keep", "score": 0.86, "desc": "b"}]
    md = _dashboard().render(lines)
    assert "| 1 | discard | 0.7900 | -0.0100 | unrecorded | a |" in md
    assert "| 2 | keep | 0.8600 | +0.0100 | unrecorded | b |" in md


def test_dashboard_reads_round_ones_baseline_key():
    lines = [{"type": "config", "target": "t", "baseline": 0.80},
             {"type": "rebaseline", "baseline": 0.84},
             {"type": "iteration", "iter": 1, "status": "discard", "score": 0.845, "desc": "a"}]
    assert "| 1 | discard | 0.8450 | +0.0050 | unrecorded | a |" in _dashboard().render(lines)


def test_a_keep_raises_the_bar_on_its_device_only():
    lines = [{"type": "config", "target": "t", "baseline": 0.80, "device": "CPU"},
             {"type": "rebaseline", "score": 0.70, "device": "GPU:L4"},
             {"type": "iteration", "iter": 1, "status": "keep", "score": 0.82, "device": "CPU", "desc": "a"},
             {"type": "iteration", "iter": 2, "status": "discard", "score": 0.821, "device": "CPU", "desc": "b"},
             {"type": "iteration", "iter": 3, "status": "discard", "score": 0.71, "device": "GPU:L4", "desc": "c"}]
    md = _dashboard().render(lines)
    assert "| 2 | discard | 0.8210 | +0.0010 | CPU | b |" in md
    assert "| 3 | discard | 0.7100 | +0.0100 | GPU:L4 | c |" in md
    assert "- Bar to beat (CPU): 0.8200" in md


def test_each_rebaseline_starts_a_section_with_its_reason():
    lines = [{"type": "config", "target": "t", "baseline": 0.80},
             {"type": "iteration", "iter": 1, "status": "discard", "score": 0.79, "desc": "a"},
             {"type": "rebaseline", "score": 0.85, "round": 2, "reason": "palette now averaged"}]
    md = _dashboard().render(lines)
    assert "### Re-baselined at 0.8500 (unrecorded), round 2\npalette now averaged" in md
    assert md.index("| 1 | discard") < md.index("### Re-baselined")


def test_the_device_label_separates_cpu_and_cloud_gpus():
    assert ar.device_label("CPU") == "CPU"
    assert ar.device_label("", "modal", "A10G") == "GPU:A10G"
    assert ar.device_label("") == "AUTO"
