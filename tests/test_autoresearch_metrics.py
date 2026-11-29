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
