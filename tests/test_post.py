"""post.assemble with stems, and extend (needs ffmpeg)."""
import shutil
import subprocess

import numpy as np
import pytest

from wavegen import audio, config, post

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg missing")


def _cfg():
    return config.load("poolrooms", ["render.fps=30", "render.seconds=2", "render.resolution=[64,36]",
                                     "audio.sample_rate=16000", "post.halation=0", "post.grain=0"])


@pytest.fixture(scope="module")
def loop(tmp_path_factory):
    d = tmp_path_factory.mktemp("loop")
    cfg = _cfg()
    (d / "frames").mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=64x36:r=30:d=2",
                    str(d / "frames" / "frame_%05d.png")], check=True)
    audio.write_stems(cfg, d / "stems")
    mp4 = post.assemble(d / "frames", d / "loop.mp4", cfg, stems_dir=d / "stems")
    return cfg, d, mp4


def _probe(path, entries, stream="a:0"):
    return subprocess.run(["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries", entries,
                           "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout.strip()


def _decode(path, sr=16000):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768


def _read_wav_mono(path):
    import wave
    with wave.open(str(path)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32).reshape(-1, 2) / 32768
    return x.mean(1)


def test_assemble_default_bed(loop):
    cfg, d, mp4 = loop
    dur = float(_probe(mp4, "stream=duration"))
    assert dur == pytest.approx(2.0, abs=0.05)
    got, ref = _decode(mp4), _read_wav_mono(d / "stems" / "bed.wav")
    m = min(len(got), len(ref))
    # AAC delay is trimmed by ffmpeg; allow a small lag search
    best = max(np.corrcoef(got[k:m], ref[:m - k])[0, 1] for k in range(0, 1200, 8))
    assert best > 0.9


def test_assemble_full_mix_differs(loop):
    cfg, d, _ = loop
    full = post.assemble(d / "frames", d / "full.mp4", cfg, stems_dir=d / "stems", audio_mix="full")
    ref = _read_wav_mono(d / "stems" / "mix.wav")
    got = _decode(full)
    m = min(len(got), len(ref))
    assert max(np.corrcoef(got[k:m], ref[:m - k])[0, 1] for k in range(0, 1200, 8)) > 0.9


def test_extend_duration_and_no_reencode(loop, tmp_path):
    cfg, d, mp4 = loop
    out = post.extend(mp4, d / "stems", 7.0, tmp_path / "long.mp4")
    fmt = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
                         capture_output=True, text=True, check=True).stdout
    assert float(fmt) == pytest.approx(7.0, abs=0.1)
    assert _probe(out, "stream=codec_name,profile,width,height", "v:0") == \
        _probe(mp4, "stream=codec_name,profile,width,height", "v:0")
    x = _decode(out)
    typical = np.percentile(np.abs(np.diff(x)), 99.9)
    for join in (2.0, 4.0, 6.0):
        i = int(join * 16000)
        assert np.abs(np.diff(x[i - 40:i + 40])).max() <= 1.5 * typical, join  # no click at the join


def test_parse_duration():
    assert post.parse_duration("1h30m") == 5400
    assert post.parse_duration("90s") == 90
    assert post.parse_duration("45m") == 2700
    assert post.parse_duration("1h") == 3600
    assert post.parse_duration("120") == 120
    with pytest.raises(ValueError):
        post.parse_duration("x")


def test_grade_keeps_high_key_contrast(tmp_path):
    """The vapor grade must not wash a bright room out (no milky veil from halation)."""
    rng = np.random.default_rng(0)
    h, w = 180, 320
    img = np.repeat(np.repeat(rng.uniform(0.5, 0.95, (h // 20, w // 20, 1)), 20, 0), 20, 1)
    img = np.repeat(img, 3, 2)
    raw = (img * 255).astype(np.uint8).tobytes()
    cfg = _cfg()
    pc = {**cfg["post"], "grain": 0, "chroma_shift": 0, "vignette": 0, "crt_on_tv": False, "halation": 0.22}
    out = subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-i", "-",
                          "-filter_complex", post.filtergraph(pc, w, h), "-map", "[vout]", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         input=raw, capture_output=True, check=True).stdout
    got = np.frombuffer(out, np.uint8).reshape(h, w, 3).astype(np.float32).mean(2) / 255
    src = img.mean(2)
    assert got.mean() <= src.mean() + 0.03
    assert got.std() >= 0.9 * src.std()


def test_assemble_rejects_mixed_extensions(tmp_path):
    cfg = config.load("poolrooms", ["render.fps=2", "render.seconds=2", "render.resolution=[64,36]"])
    d = tmp_path / "frames"
    d.mkdir()
    for i, ext in ((1, "png"), (2, "png"), (3, "jpg"), (4, "jpg")):
        (d / f"frame_{i:05d}.{ext}").write_bytes(b"x")
    with pytest.raises(post.IncompleteLoopError):
        post.assemble(d, tmp_path / "o.mp4", cfg)


def test_extend_handles_apostrophe_in_path(loop, tmp_path):
    cfg, d, mp4 = loop
    odd = tmp_path / "Alice's room"
    odd.mkdir()
    src = odd / "loop.mp4"
    shutil.copy(mp4, src)
    out = post.extend(src, d / "stems", 3.0, odd / "long.mp4")
    assert out.exists()


def _grade_flat(pc, h=90, w=160, level=0.6):
    raw = (np.full((h, w, 3), level) * 255).astype(np.uint8).tobytes()
    out = subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-i", "-",
                          "-filter_complex", post.filtergraph(pc, w, h), "-map", "[vout]", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         input=raw, capture_output=True, check=True).stdout
    return np.frombuffer(out, np.uint8).reshape(h, w, 3).astype(np.float32) / 255


def test_pink_wash_tints_the_left_of_frame_only():
    """The reference carries a pink-lavender wash over its left side that fades out toward the middle."""
    pc = {**_cfg()["post"], "grade": False, "halation": 0, "grain": 0, "chroma_shift": 0, "vignette": 0,
          "crt_on_tv": False, "pink_wash": {"strength": 1.0, "color": [1.0, 0.78, 0.92], "extent": 0.5}}
    img = _grade_flat(pc)
    w = img.shape[1]
    left, right = img[:, : w // 10].mean((0, 1)), img[:, -w // 10:].mean((0, 1))
    assert left[0] - left[1] >= 0.08                 # red over green: pink
    assert abs(right[0] - right[1]) <= 0.01          # the right side is untouched
    assert left.mean() <= right.mean() + 0.01       # a tint, not a light: it never brightens


def test_pink_wash_off_by_default_is_identity():
    pc = {**config.DEFAULTS["post"], "grade": False, "halation": 0, "grain": 0, "chroma_shift": 0, "vignette": 0, "crt_on_tv": False}
    img = _grade_flat(pc)
    assert np.ptp(img[..., 0] - img[..., 1]) <= 0.01


def test_tile_wav_repeats_the_loop_and_cuts_to_length(tmp_path):
    import wave
    sr = 8000
    x = np.stack([np.linspace(-0.5, 0.5, 100), np.linspace(0.5, -0.5, 100)], 1)
    src = audio.write_wav(tmp_path / "loop.wav", x, sr)
    dst = post.tile_wav(src, tmp_path / "long.wav", 250, chunk_frames=64)
    with wave.open(str(src)) as w:
        one = np.frombuffer(w.readframes(100), "<i2").reshape(-1, 2)
    with wave.open(str(dst)) as w:
        assert (w.getframerate(), w.getnchannels(), w.getnframes()) == (sr, 2, 250)
        got = np.frombuffer(w.readframes(250), "<i2").reshape(-1, 2)
    assert np.array_equal(got, np.tile(one, (3, 1))[:250])


def test_tile_wav_rejects_a_source_whose_audio_is_cut_short(tmp_path):
    import wave
    src = audio.write_wav(tmp_path / "loop.wav", np.zeros((100, 2)), 8000)
    raw = src.read_bytes()
    src.write_bytes(raw[:-400])                    # header still promises 100 frames; the payload is gone
    with wave.open(str(src)) as w:
        w.readframes(100)
        assert w.readframes(1) == b""
    src.write_bytes(raw[:44])                      # header only: every read comes back empty
    with pytest.raises(ValueError, match="no audio"):
        post.tile_wav(src, tmp_path / "long.wav", 250, chunk_frames=64)


def _grade(pc, img):
    h, w = img.shape[:2]
    raw = (np.clip(img, 0, 1) * 255).astype(np.uint8).tobytes()
    out = subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-i", "-",
                          "-filter_complex", post.filtergraph(pc, w, h), "-map", "[vout]", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         input=raw, capture_output=True, check=True).stdout
    return np.frombuffer(out, np.uint8).reshape(h, w, 3).astype(np.float32) / 255


_PLAIN = {"grade": False, "halation": 0, "grain": 0, "chroma_shift": 0, "vignette": 0, "crt_on_tv": False}


def test_diffusion_softens_edges_and_lifts_shadows_without_changing_exposure():
    """The reference looks shot through a mist filter: soft edges, milky shadows, same overall level."""
    img = np.full((180, 320, 3), 0.15, np.float32)
    img[:, 160:] = 0.85                                   # a hard dark/bright edge down the middle
    plain = _grade({**config.DEFAULTS["post"], **_PLAIN, "diffusion": 0.0}, img)
    soft = _grade({**config.DEFAULTS["post"], **_PLAIN, "diffusion": 0.35}, img)
    step = lambda a: np.abs(np.diff(a[90, :, 1])).max()   # noqa: E731
    assert step(soft) < 0.8 * step(plain)                 # the edge is gentler
    assert step(soft) > 0.55 * step(plain)                # but still an edge: mostly the sharp frame
    assert soft[90, 157, 1] > plain[90, 157, 1] + 0.02    # light spills into the dark side
    assert abs(soft[90, 20, 1] - plain[90, 20, 1]) < 0.02  # far from the edge nothing changes
    assert abs(soft.mean() - plain.mean()) < 0.01


def test_diffusion_is_off_by_default_and_on_in_poolrooms():
    assert config.DEFAULTS["post"]["diffusion"] == 0.0
    off = post.filtergraph({**config.DEFAULTS["post"], "halation": 0}, 1280, 720)
    assert "gblur" not in off
    assert 0.1 <= config.load("poolrooms")["post"]["diffusion"] <= 0.5
    assert "gblur" in post.filtergraph({**config.load("poolrooms")["post"], "halation": 0}, 1280, 720)


def test_ungraded_16bit_rgba_png_is_not_posterized(tmp_path):
    # Blender writes 16-bit RGBA PNGs; with the grade off nothing converted them before the
    # screen blend, which then posterized smooth gradients into pink and green bands
    w, h = 160, 90
    src = tmp_path / "frame.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"gradients=s={w}x{h}:c0=0x8899aa:c1=0xd09060:x0=0:y0=0:x1={w}:y1={h}",
                    "-frames:v", "1", "-pix_fmt", "rgba64be", str(src)], check=True)
    pc = {**config.DEFAULTS["post"], "grade": False, "grain": 0, "vignette": 0, "chroma_shift": 0}
    dec = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    ref = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), *dec], capture_output=True, check=True).stdout
    got = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-filter_complex", post.filtergraph(pc, w, h),
                          "-map", "[vout]", *dec], capture_output=True, check=True).stdout
    a = np.frombuffer(ref, np.uint8).reshape(h, w, 3).astype(int)
    b = np.frombuffer(got, np.uint8).reshape(h, w, 3).astype(int)
    # the halation screen-blend only brightens, a little; it never swaps hues
    assert np.abs(b - a).max() < 40


def _levels_across_a_shallow_ramp(pc, w=512, h=8):
    """Push a 16-bit ramp from 0.40 to 0.44 through the filtergraph; count the distinct luma steps."""
    ramp = np.linspace(0.40, 0.44, w)
    img = np.repeat(np.repeat(ramp[None, :, None], h, 0), 3, 2)
    raw = (img * 65535).astype("<u2").tobytes()
    out = subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb48le", "-s", f"{w}x{h}", "-i", "-",
                          "-filter_complex", post.filtergraph(pc, w, h), "-map", "[vout]",
                          "-f", "rawvideo", "-pix_fmt", "gray16le", "-"],
                         input=raw, capture_output=True, check=True).stdout
    row = np.frombuffer(out, "<u2").reshape(h, w)[h // 2]
    return len(np.unique(row))


@pytest.mark.parametrize("grade,halation", [(False, 0.2), (True, 0.22)])
def test_ten_bit_output_keeps_a_shallow_gradient_smooth(grade, halation):
    base = dict(config.DEFAULTS["post"], grade=grade, halation=halation, grain=0, vignette=0.3, chroma_shift=2)
    eight = _levels_across_a_shallow_ramp(dict(base, bit_depth=8))
    ten = _levels_across_a_shallow_ramp(dict(base, bit_depth=10))
    assert ten >= 3 * eight                 # 10 bits all the way through: no filter drops back to 8


def test_bit_depth_defaults_to_eight():
    assert config.DEFAULTS["post"]["bit_depth"] == 8


@pytest.mark.parametrize("grade", [False, True])
def test_ten_bit_output_looks_like_eight_bit(grade):
    pc = dict(config.DEFAULTS["post"], grade=grade, halation=0.2, grain=0, vignette=0.3, chroma_shift=2,
              diffusion=0.3, pink_wash={"strength": 0.5})
    w, h = 160, 90

    def run(depth):
        # a full ramp, so highlights cross the halation threshold and the blends see large values
        ramp = np.broadcast_to(np.linspace(0.02, 0.98, w)[None, :, None], (h, w, 3))
        raw = (ramp * 65535).astype("<u2").tobytes()
        out = subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb48le", "-s", f"{w}x{h}",
                              "-i", "-", "-filter_complex", post.filtergraph(dict(pc, bit_depth=depth), w, h),
                              "-map", "[vout]", "-f", "rawvideo", "-pix_fmt", "rgb48le", "-"],
                             input=raw, capture_output=True, check=True).stdout
        return np.frombuffer(out, "<u2").reshape(h, w, 3) / 65535

    # same grade, vignette and halation, just finer steps; eq's own 8-bit YUV round trip tints grey by
    # about 0.015 a channel, which the 16-bit matrix does not, so allow a little more than that
    assert np.abs(run(10) - run(8)).max() < 0.05


def test_assemble_writes_a_ten_bit_stream(tmp_path):
    cfg = config.load("poolrooms", ["render.fps=2", "render.seconds=2", "render.resolution=[64,36]",
                                    "post.bit_depth=10"])
    (tmp_path / "frames").mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=64x36:r=2:d=2",
                    "-pix_fmt", "rgb48be", str(tmp_path / "frames" / "frame_%05d.png")], check=True)
    mp4 = post.assemble(tmp_path / "frames", tmp_path / "o.mp4", cfg)
    assert _probe(mp4, "stream=pix_fmt", "v:0") == "yuv420p10le"


def _grain_on_flat_grey(pc, w=160, h=90, frames=2):
    """Push flat mid-grey through the filtergraph; return the last frame as floats."""
    raw = (np.full((frames, h, w, 3), 0.5) * 65535).astype("<u2").tobytes()
    out = subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb48le", "-s", f"{w}x{h}", "-i", "-",
                          "-filter_complex", post.filtergraph(pc, w, h), "-map", "[vout]",
                          "-f", "rawvideo", "-pix_fmt", "rgb48le", "-"],
                         input=raw, capture_output=True, check=True).stdout
    return np.frombuffer(out, "<u2").reshape(-1, h, w, 3)[-1] / 65535


@pytest.mark.parametrize("chroma_shift", [0, 2])
def test_ten_bit_grain_matches_eight_bit_grain(chroma_shift):
    pc = dict(config.DEFAULTS["post"], grade=False, halation=0, grain=5, vignette=0, chroma_shift=chroma_shift,
              diffusion=0, pink_wash={})
    eight = _grain_on_flat_grey(dict(pc, bit_depth=8))
    ten = _grain_on_flat_grey(dict(pc, bit_depth=10))
    # the same film grain, measured in 8-bit units, at either depth: not scrambled, not lost
    assert eight.std() > 0.004
    assert abs(ten.std() - eight.std()) < 0.25 * eight.std()
    assert abs(ten.mean() - eight.mean()) < 0.01
