"""Undoing a phone recording of a TV: tone map, find the screen, flatten its perspective."""
import numpy as np
import pytest

from wavegen import tvcapture as tv


def _pattern(u, v):
    """A smooth test card in screen coordinates (0..1), bright enough to stand off a black bezel."""
    return 0.35 + 0.25 * np.sin(6 * u) * np.cos(4 * v) + 0.2 * u


def _filmed_tv(quad, h=540, w=960, bezel=0.02):
    """What a camera sees: the test card warped into ``quad`` (TL, TR, BR, BL) on a dark bezel."""
    rect = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], float)
    H = tv.homography(np.array(quad, float), rect)  # image -> screen
    ys, xs = np.mgrid[0:h, 0:w].astype(float)
    pts = np.stack([xs.ravel(), ys.ravel()], 1)
    uv = tv.apply_homography(H, pts)
    u, v = uv[:, 0].reshape(h, w), uv[:, 1].reshape(h, w)
    inside = (u >= 0) & (u <= 1) & (v >= 0) & (v <= 1)
    img = np.where(inside, _pattern(u, v), bezel)
    return np.repeat(img[..., None], 3, 2).astype(np.float32)


# a keystoned screen whose left side runs off the frame, like the reference clip: its left and right
# edges are parallel in the image (the phone was level), its top and bottom converge
QUAD = [(-60, -30), (905, 12), (880, 520), (-88, 545)]
# the same TV filmed from further back, every edge in frame
WHOLE = [(60, 40), (900, 70), (880, 500), (80, 520)]
CARD = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], float)


def _screen_uv(quad, xy):
    return tv.apply_homography(tv.homography(np.array(quad, float), CARD), xy.reshape(-1, 2)).reshape(xy.shape)


def test_homography_maps_the_four_corners():
    src = np.array([(10, 20), (300, 5), (320, 200), (0, 190)], float)
    H = tv.homography(src, CARD)
    assert np.allclose(tv.apply_homography(H, src), CARD, atol=1e-9)


def test_screen_edges_are_found_on_a_keystoned_tv():
    img = _filmed_tv(QUAD)
    q = tv.find_screen(img)
    assert q.right is not None and q.top is not None and q.bottom is not None
    for y in (50, 270, 500):
        assert abs(q.right.x_at(y) - (905 - 25 * (y - 12) / 508)) < 1.5
    for x in (400, 800):
        assert abs(q.top.y_at(x) - (-30 + 42 * (x + 60) / 965)) < 1.5
        assert abs(q.bottom.y_at(x) - (545 - 25 * (x + 88) / 968)) < 1.5


def test_an_edge_that_runs_off_the_frame_is_not_invented():
    assert tv.find_screen(_filmed_tv(QUAD)).left is None
    assert tv.find_screen(_filmed_tv(WHOLE)).left is not None


def test_rectify_recovers_the_whole_test_card():
    img = _filmed_tv(WHOLE)
    out, xy = tv.rectify(img, tv.find_screen(img), size=(480, 270), return_map=True, black_level=False)
    assert out.shape == (270, 480, 3) and xy.shape == (270, 480, 2)
    uv = _screen_uv(WHOLE, xy)
    # nearly the whole screen survives: only a thin trim at the bezel and to reach 16:9
    assert uv[..., 0].min() < 0.05 and uv[..., 0].max() > 0.95
    assert np.abs(out[..., 0] - _pattern(uv[..., 0], uv[..., 1])).mean() < 0.01


def test_rectify_straightens_a_screen_cut_off_by_the_frame():
    img = _filmed_tv(QUAD)
    out, xy = tv.rectify(img, tv.find_screen(img), size=(480, 270), return_map=True, black_level=False)
    uv = _screen_uv(QUAD, xy)
    # keystone removed: each output column is one screen column, each row one screen row
    assert uv[..., 0].std(0).max() < 0.003
    assert uv[..., 1].std(1).max() < 0.003
    assert uv[..., 0].max() > 0.97  # the filmed right edge is kept
    assert np.abs(out[..., 0] - _pattern(uv[..., 0], uv[..., 1])).mean() < 0.01


def test_rectify_keeps_sixteen_by_nine_and_no_bezel():
    img = _filmed_tv(QUAD)
    out = tv.rectify(img, tv.find_screen(img), size=(960, 540))
    assert out.shape == (540, 960, 3)
    assert out.min() > 0.05  # nothing of the dark bezel or the off-frame area left in


def _with_disk(img, cx, cy, r, level=0.01):
    ys, xs = np.mgrid[0:img.shape[0], 0:img.shape[1]]
    img = img.copy()
    img[(xs - cx) ** 2 + (ys - cy) ** 2 < r * r] = level
    return img


def test_something_in_front_of_the_screen_is_cropped_away():
    # a chair back in front of the TV's corner: as dark as the bezel, inside the panel's edges
    img = _with_disk(_filmed_tv(QUAD), 880, 540, 90)
    out = tv.rectify(img, tv.find_screen(img), size=(960, 540))
    assert out.min() > 0.05


def test_dark_picture_at_the_edge_is_not_mistaken_for_an_occluder():
    # a night sky along the top of the picture is content: keep it
    img = _filmed_tv(WHOLE)
    sky = (np.mgrid[0:540, 0:960][0] < 200) & (img[..., 0] > 0.05)
    img[sky] = 0.03
    out, xy = tv.rectify(img, tv.find_screen(img, threshold=0.025), size=(480, 270),
                         return_map=True, black_level=False)
    assert _screen_uv(WHOLE, xy)[..., 1].min() < 0.05


def test_black_level_from_the_bezel_is_removed():
    img = _filmed_tv(QUAD, bezel=0.08)  # camera flare lifts the TV's black
    q = tv.find_screen(img, threshold=0.12)
    lifted = tv.rectify(img, q, size=(480, 270), black_level=False)
    fixed = tv.rectify(img, q, size=(480, 270))
    assert fixed.mean() < lifted.mean()
    assert tv.bezel_black(img, q) == pytest.approx(0.08, abs=0.01)


@pytest.mark.parametrize("transfer,tonemapped", [("arib-std-b67", True), ("smpte2084", True),
                                                 ("bt709", False), (None, False)])
def test_hdr_recordings_are_tone_mapped(transfer, tonemapped):
    chain = tv.decode_filter(transfer, width=960)
    assert ("tonemap" in chain) is tonemapped
    assert "scale=960:-2" in chain


def test_tvref_writes_rectified_references_from_a_recording(tmp_path, capsys):
    import json
    import subprocess

    from wavegen import cli
    card = (_filmed_tv(WHOLE) * 255).astype(np.uint8)
    video = tmp_path / "tv.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "960x540",
                    "-r", "10", "-i", "-", "-pix_fmt", "yuv420p", str(video)],
                   input=card.tobytes() * 20, check=True)
    cli.main(["tvref", str(video), "--at", "0.5", "1.2", "-o", str(tmp_path / "refs")])
    report = json.loads(capsys.readouterr().out)
    assert [r["t"] for r in report] == [0.5, 1.2]
    for r in report:
        assert sorted(r["edges"]) == ["bottom", "left", "right", "top"]
        got = tv.decode_frame(r["path"], 0, width=960)
        assert got.shape == (540, 960, 3) and got.min() > 0.03


def test_a_time_past_the_end_of_the_recording_is_a_clear_error(tmp_path):
    still = tmp_path / "still.jpg"
    tv.save_jpeg(_filmed_tv(WHOLE), still)
    assert tv.decode_frame(still, 0, width=480).shape == (270, 480, 3)
    with pytest.raises(ValueError, match="no frame at 5"):
        tv.decode_frame(still, 5)
