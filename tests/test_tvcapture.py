"""Undoing a phone recording of a TV: tone map, find the screen, flatten its perspective."""
import shutil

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


needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg on PATH")


@needs_ffmpeg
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


@needs_ffmpeg
def test_a_time_past_the_end_of_the_recording_is_a_clear_error(tmp_path):
    still = tmp_path / "still.jpg"
    tv.save_jpeg(_filmed_tv(WHOLE), still)
    assert tv.decode_frame(still, 0, width=480).shape == (270, 480, 3)
    with pytest.raises(ValueError, match="no frame at 5"):
        tv.decode_frame(still, 5)


def _camera_quad(yaw_deg, pitch_deg, f=900.0, w=960, h=540, dist=1.6):
    """Corners (TL, TR, BR, BL) of a 16:9 screen, 1 unit wide, filmed by a pinhole camera turned by
    ``yaw``/``pitch``: real perspective, so image edge lengths are not in the screen's proportions."""
    a, b = np.radians(yaw_deg), np.radians(pitch_deg)
    ry = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    rx = np.array([[1, 0, 0], [0, np.cos(b), -np.sin(b)], [0, np.sin(b), np.cos(b)]])
    corners = np.array([[-0.5, -0.28125, 0], [0.5, -0.28125, 0], [0.5, 0.28125, 0], [-0.5, 0.28125, 0]])
    world = corners @ (rx @ ry).T + [0, 0, dist]
    return [(f * x / z + w / 2, f * y / z + h / 2) for x, y, z in world]


# a level phone (pitch 0) leaves the focal length unsolvable, so it is a phone's (~70 degrees across);
# a tilted one gives two vanishing points and the focal length is solved, whatever it is
@pytest.mark.parametrize("yaw,pitch,f", [(35, 0, 680), (30, 12, 900), (20, -15, 900), (30, 12, 680)])
def test_rectify_keeps_the_screen_in_proportion_under_strong_perspective(yaw, pitch, f):
    quad = _camera_quad(yaw, pitch, f=f)
    img = _filmed_tv(quad)
    out, xy = tv.rectify(img, tv.find_screen(img), size=(480, 270), return_map=True, black_level=False)
    uv = _screen_uv(quad, xy)
    # a 16:9 screen into a 16:9 picture: almost all of it in both directions, not one side cropped
    assert np.ptp(uv[..., 0]) > 0.93 and np.ptp(uv[..., 1]) > 0.93


def test_a_steep_top_or_bottom_does_not_bend_the_side_edges():
    quad = np.array(_camera_quad(30, 12, f=680))   # the bottom edge drops 80 px across the screen
    found = tv.find_screen(_filmed_tv(quad)).quad()
    assert np.abs(found - quad).max() < 1.5


def test_frame_whose_first_pixel_bytes_look_like_whitespace_decodes(tmp_path, monkeypatch):
    import subprocess
    img = np.full((4, 6, 3), 32, np.uint8)   # 32 is a space, 10 a newline
    img[0, 0] = (10, 13, 9)
    ppm = b"P6\n6 4\n255\n" + img.tobytes()
    monkeypatch.setattr(tv, "_transfer", lambda video: None)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, ppm, b""))
    got = tv.decode_frame(tmp_path / "x.mp4", 0)
    assert got.shape == (4, 6, 3)
    assert np.allclose(got * 255, img, atol=0.01)


def test_close_times_get_their_own_reference_files(tmp_path, monkeypatch):
    monkeypatch.setattr(tv, "decode_frame", lambda video, t, width=1920: _filmed_tv(WHOLE))
    monkeypatch.setattr(tv, "save_jpeg", lambda img, path: None)
    found = tv.references(tmp_path / "x.mp4", [1.000001, 1.000002, 4.0], tmp_path)
    names = [r["path"] for r in found]
    assert len(set(names)) == 3
    assert names[2].endswith("tv4.jpg")   # round times keep their short names


def test_a_frame_without_a_screen_is_a_clear_error(tmp_path, monkeypatch):
    monkeypatch.setattr(tv, "decode_frame", lambda video, t, width=1920: np.zeros((540, 960, 3), np.float32))
    with pytest.raises(ValueError, match="no screen"):
        tv.references(tmp_path / "x.mp4", [1.0], tmp_path)


def test_a_negative_time_is_refused():
    with pytest.raises(ValueError, match="time"):
        tv.decode_frame("x.mp4", -1)
