"""Assemble rendered frames + soundtrack into the final video with an ffmpeg
"vapor grade": pastel colour balance, halation glow, chroma fringe, grain,
vignette, and optionally the 'filmed off a CRT/TV with a phone' look of the
reference clip (scanlines, soft barrel, black top band)."""
from __future__ import annotations

import math
import re
import shutil
import subprocess
import wave
from pathlib import Path

from .frames import check_manifest, frame_files, loop_frame_count, read_manifest, usable_frame


class IncompleteLoopError(RuntimeError):
    """Not every frame of the loop (1..N) is on disk."""


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg not found on PATH (needed for post/analyze)")
    return exe


def wash_ramp(wash: dict, width: int) -> str:
    """ffmpeg expression for the wash level across the frame (1 = full tint, 0 = none), static per frame.

    Falls from 1 at the left edge to 0 at ``extent``. With ``peak`` (a fraction of the width) it
    instead rises from ``edge`` at the left edge to 1 at the peak, then falls to 0 at the extent.
    """
    x1 = max(1, round(width * wash.get("extent", 0.45)))
    xp = round(width * wash.get("peak", 0.0))
    if xp <= 0 or xp >= x1:
        return f"max(0\\,1-X/{x1})"
    e = float(wash.get("edge", 0.0))
    return f"if(lt(X\\,{xp})\\,{e:.4f}+{1 - e:.4f}*X/{xp}\\,max(0\\,1-(X-{xp})/{x1 - xp}))"


def filtergraph(pc: dict, width: int, height: int) -> str:
    # Blender writes 16-bit RGBA PNGs: drop alpha and settle on 8-bit planar RGB first, or the
    # screen blend below mixes the channels up (pink/green posterization when the grade is off)
    # deep keeps the renders' 16 bits through every filter: it works in float, because ffmpeg 6's
    # 16-bit blend overflows (A*B > 2^31) in multiply and screen and posterizes the highlights
    deep = int(pc.get("bit_depth", 8)) > 8
    rgb = "gbrpf32le" if deep else "gbrp"
    top = 1 if deep else 255
    # float levels run past 0 and 1 where 8 bits clip: a trip through 16-bit integers clamps them back
    clamp = ",format=gbrp16le,format=gbrpf32le" if deep else ""
    chain = [f"format={rgb}"]
    if pc["grade"]:
        chain += [
            # eq works in 8 bits: at 16 the same saturation and contrast come from a matrix and levels
            _saturate(1.06) + "," + _contrast(1.04) + clamp if deep else "eq=saturation=1.06:contrast=1.04:brightness=0.0:gamma=1.0",
            # lift shadows to lavender, keep mids cyan, warm the highlights a touch
            "colorbalance=rs=0.03:gs=-0.01:bs=0.07:rm=-0.01:gm=0.01:bm=0.02:rh=0.03:gh=0.01:bh=-0.01",
        ]
    if deep:
        chain.append(f"format={rgb}")   # colorbalance has no float path: come back before the blends
    pre = ",".join(chain)
    g = f"[0:v]{pre},split[base][glow];"
    if pc["halation"] > 0:
        sigma = max(4, round(height / 60))
        g += (f"[glow]gblur=sigma={sigma},colorlevels=rimin=0.75:gimin=0.75:bimin=0.75{clamp}[h];"
              f"[base][h]blend=all_mode=screen:all_opacity={pc['halation']}[v1];")
    else:
        g += "[glow]nullsink;[base]null[v1];"
    src = "[v1]"
    soft = min(1.0, float(pc.get("diffusion", 0) or 0))
    if soft > 0:
        # a mist filter: mix the frame with a wide blur of itself (edges soften, shadows turn milky)
        g += (f"{src}split[sharp][mist];[mist]gblur=sigma={max(3, round(height / 45))}[misty];"
              f"[misty][sharp]blend=all_mode=normal:all_opacity={soft:.3f}[v1s];")   # opacity belongs to the first input
        src = "[v1s]"
    wash = pc.get("pink_wash") or {}
    if wash.get("strength", 0) > 0:
        # multiply a left-to-right gradient (tint colour -> white) over the frame: tints, never brightens
        k = min(1.0, float(wash["strength"]))
        tint = [1 - k * (1 - c) for c in wash.get("color", (1.0, 0.8, 0.92))]
        ramp = wash_ramp(wash, width)
        ch = {c: f"{top}*(1-{1 - v:.4f}*{ramp})" for c, v in zip("rgb", tint)}
        g += (f"color=white:s={width}x{height},format={rgb},geq=r='{ch['r']}':g='{ch['g']}':b='{ch['b']}'[wash];"
              f"{src}format={rgb}[v1g];[v1g][wash]blend=all_mode=multiply:shortest=1[v1w];")
        src = "[v1w]"
    tail = []
    if pc["chroma_shift"]:
        s = int(pc["chroma_shift"])
        tail.append(f"chromashift=cbh={s}:crh={-s}")
    if pc["crt_on_tv"]:
        tail += [
            "geq=r='r(X,Y)*(0.93+0.07*sin(Y*1.9))':g='g(X,Y)*(0.93+0.07*sin(Y*1.9))':b='b(X,Y)*(0.93+0.07*sin(Y*1.9))'",
            "lenscorrection=k1=-0.035:k2=-0.01",
            f"crop={width}:{int(height * 0.975)}:0:{int(height * 0.025)}",
            f"pad={width}:{height}:0:{int(height * 0.025)}:black",
        ]
    grain = int(pc["grain"] or 0)
    if not deep:
        if grain:
            tail.append(f"noise=alls={grain}:allf=t+u")
        if pc["vignette"]:
            tail.append(f"vignette=angle={pc['vignette']}")
        tail.append("format=yuv420p")
        return g + f"{src}{','.join(tail)}[vout]"
    if pc["vignette"]:
        # the vignette filter works in 8 bits: multiply by the same cos^4 falloff built once in float
        a = float(pc["vignette"])
        fall = f"{top}*pow(cos({a:.4f}*hypot(X-W/2\\,Y-H/2)/hypot(W/2\\,H/2))\\,4)"
        g += (f"color=white:s={width}x{height}:d=1,format={rgb},geq=r='{fall}':g='{fall}':b='{fall}',"
              f"loop=loop=-1:size=1[vig];{src}format={rgb}[v1v];[v1v][vig]blend=all_mode=multiply:shortest=1[v1x];")
        src = "[v1x]"
    if tail:
        g += f"{src}{','.join(tail)},format={rgb}[v1t];"
        src = "[v1t]"
    if grain:
        g += _deep_grain(src, grain, rgb, gbrp=not pc["chroma_shift"])
        src = "[v1n]"
    return g + f"{src}format=yuv420p10le[vout]"


def _deep_grain(src: str, grain: int, rgb: str, gbrp: bool) -> str:
    """noise only works on 8-bit planes (on float it scrambles the bytes): grow the grain on an 8-bit
    grey copy, lift it to float and merge it in, so it keeps the strength 8-bit output has.

    The copy uses the format 8-bit output hands noise: yuv420p after chromashift (which only takes
    YUV), else gbrp. Subtracting the noiseless copy (grainextract) centres the grain exactly on zero."""
    grey = "gbrp,lutrgb=r=128:g=128:b=128" if gbrp else "yuv420p,lutyuv=y=128:u=128:v=128"
    return (f"{src}split[gf][gg];[gg]format={grey},split[g0][g1];"
            f"[g1]noise=alls={grain}:allf=t+u,format={rgb}[gn];[g0]format={rgb}[gz];"
            f"[gn][gz]blend=all_mode=grainextract[gr];[gf][gr]blend=all_mode=grainmerge[v1n];")


def _saturate(s: float) -> str:
    """eq's saturation as an RGB matrix about Rec.709 luma, so it runs at any bit depth."""
    lr, lg, lb = 0.2126, 0.7152, 0.0722
    k = 1 - s
    m = {"rr": lr * k + s, "rg": lg * k, "rb": lb * k,
         "gr": lr * k, "gg": lg * k + s, "gb": lb * k,
         "br": lr * k, "bg": lg * k, "bb": lb * k + s}
    return "colorchannelmixer=" + ":".join(f"{n}={v:.5f}" for n, v in m.items())


def _contrast(c: float) -> str:
    """eq's contrast about mid-grey as input levels, so it runs at any bit depth."""
    lo, hi = 0.5 - 0.5 / c, 0.5 + 0.5 / c
    return ("colorlevels=" + ":".join(f"{ch}imin={lo:.5f}" for ch in "rgb") + ":"
            + ":".join(f"{ch}imax={hi:.5f}" for ch in "rgb"))


AUDIO_MIX = {"bed": "bed.wav", "full": "mix.wav"}


def _stem_path(stems_dir: str | Path, audio_mix: str) -> Path:
    if audio_mix not in AUDIO_MIX:
        raise ValueError(f"audio_mix must be one of {', '.join(AUDIO_MIX)}, got {audio_mix!r}")
    path = Path(stems_dir) / AUDIO_MIX[audio_mix]
    if not path.exists():
        raise FileNotFoundError(f"{path} not found (run `wavegen audio --stems -o {stems_dir}`)")
    return path


def assemble(frames_dir: str | Path, out: str | Path, cfg: dict, stems_dir: str | Path | None = None,
             audio_mix: str = "bed") -> Path:
    """Grade + encode frames 1..N of the loop (N from the config), refusing gaps.

    With ``stems_dir``, mux ``bed.wav`` (room + crt, the default) or ``mix.wav``
    (``audio_mix="full"``) trimmed to exactly the loop length. If the folder has a
    manifest from another config, raises :class:`wavegen.frames.StaleFramesError`.
    """
    frames_dir, out = Path(frames_dir), Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    files = frame_files(frames_dir)
    if not files:
        raise FileNotFoundError(f"no frames in {frames_dir}")
    check_manifest(read_manifest(frames_dir), cfg, str(frames_dir))   # never encode another config's frames
    n = loop_frame_count(cfg)
    ext = files[0].suffix                    # ffmpeg reads one exact pattern: every frame must match it
    gone = [i for i in range(1, n + 1) if not usable_frame(frames_dir / f"frame_{i:05d}{ext}")]
    if gone:
        shown = ", ".join(map(str, gone[:20])) + (" ..." if len(gone) > 20 else "")
        raise IncompleteLoopError(f"{len(gone)} of {n} loop frames missing in {frames_dir}: {shown}")
    pattern = f"frame_%05d{ext}"
    rc, pc = cfg["render"], cfg["post"]
    w = int(rc["resolution"][0] * rc["percentage"] / 100)
    h = int(rc["resolution"][1] * rc["percentage"] / 100)
    wav = _stem_path(stems_dir, audio_mix) if stems_dir else None
    cmd = [_ffmpeg(), "-y", "-v", "error", "-framerate", str(rc["fps"]), "-start_number", "1",
           "-i", str(frames_dir / pattern)]
    if wav:
        cmd += ["-i", str(wav)]
    cmd += ["-filter_complex", filtergraph(pc, w, h), "-map", "[vout]", "-frames:v", str(n)]
    if wav:
        cmd += ["-map", "1:a", "-c:a", "aac", "-b:a", "256k", "-t", f"{n / rc['fps']:.6f}"]
    cmd += ["-c:v", "libx264", "-preset", "slow", "-crf", str(pc["crf"]), "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    return out


def parse_duration(s: str) -> float:
    """``"90s"``, ``"45m"``, ``"1h"``, ``"1h30m"`` or plain seconds -> seconds."""
    s = str(s).strip().lower()
    m = re.fullmatch(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m)?(?:(\d+(?:\.\d+)?)s?)?", s)
    if not s or not m or not any(m.groups()):
        raise ValueError(f"bad duration {s!r} (use e.g. 90s, 45m, 1h, 1h30m)")
    h, mi, se = (float(g) if g else 0.0 for g in m.groups())
    return h * 3600 + mi * 60 + se


def tile_wav(src: str | Path, dst: str | Path, n_frames: int, chunk_frames: int = 1 << 16) -> Path:
    """Write ``n_frames`` of ``src`` repeated end to end, streaming so an hour never sits in memory."""
    src, dst = Path(src), Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(src)) as r, wave.open(str(dst), "wb") as w:
        if r.getnframes() < 1:
            raise ValueError(f"{src} has no audio to repeat")
        w.setparams(r.getparams())
        frame_bytes = r.getsampwidth() * r.getnchannels()
        left, rewound = n_frames, False
        while left > 0:
            data = r.readframes(min(chunk_frames, left))
            got = len(data) // frame_bytes
            if not got:
                if rewound:                         # the header promised frames the file does not hold
                    raise ValueError(f"{src} has no audio to repeat (the file is cut short)")
                r.rewind()
                rewound = True
                continue
            rewound = False
            w.writeframes(data[:got * frame_bytes])
            left -= got
    return dst


def extend(loop_mp4: str | Path, stems_dir: str | Path, duration_s: float, out: str | Path,
           audio_mix: str = "bed") -> Path:
    """Repeat a loop to ``duration_s``. Video is stream-copied (no quality loss); the
    audio is rebuilt by tiling the sample-exact stem and encoding once, so the
    joins have no AAC priming clicks."""
    import tempfile

    loop_mp4, out = Path(loop_mp4).resolve(), Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    wav = _stem_path(stems_dir, audio_mix)
    with wave.open(str(wav)) as wf:
        sr, loop_frames = wf.getframerate(), wf.getnframes()
    if loop_frames < 1:
        raise ValueError(f"{wav} has no audio to repeat")
    loop_s = loop_frames / sr
    reps = max(1, math.ceil(duration_s / loop_s - 1e-9))
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        lst = td / "list.txt"
        quoted = loop_mp4.resolve().as_posix().replace("'", "'\\''")   # concat-list escaping
        lst.write_text("".join(f"file '{quoted}'\n" for _ in range(reps)))
        long_wav = tile_wav(wav, td / "long.wav", int(round(duration_s * sr)))
        subprocess.run([_ffmpeg(), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-i", str(long_wav), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                        "-c:a", "aac", "-b:a", "256k", "-t", f"{duration_s:.6f}",
                        "-movflags", "+faststart", str(out)], check=True)
    return out
