"""Autoresearch eval: render a preset's look and score it against reference frames.

    .venv/bin/python autoresearch/eval.py                       # target "poolrooms"
    .venv/bin/python autoresearch/eval.py --target poolrooms --device GPU

Prints ``SCORE: X.XXXX`` (higher is better, 0..1) plus guard lines. Targets live in
``autoresearch/targets.json``: preset file, reference frames, frame to render.

Deterministic: Cycles runs with a fixed seed, so the same preset gives the same score.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wavegen import config, lookdev  # noqa: E402
from wavegen.analyze import _palette  # noqa: E402

HERE = Path(__file__).resolve().parent
EVAL_SETS = ["render.resolution=[480,270]", "render.percentage=100", "render.samples=24"]
PALETTE_SEEDS = range(8)      # k-means seeds averaged: one seed alone swings palette by ~0.016
_PALETTE_CACHE: dict = {}    # (image digest, seed) -> palette; one render is scored against several references


def _palette_cached(px: np.ndarray, seed: int) -> list[dict]:
    key = (hashlib.sha1(np.ascontiguousarray(px).tobytes()).hexdigest(), px.shape, seed)
    if key not in _PALETTE_CACHE:
        _PALETTE_CACHE[key] = _palette(px, seed=seed)
    return _PALETTE_CACHE[key]


WEIGHTS = {"palette": 0.25, "histogram": 0.20, "layout": 0.20, "detail": 0.15,
           "brightness": 0.10, "contrast": 0.10}
# A mood board is never framed like our camera, so where light and dark sit (layout) says nothing.
MOODBOARD_WEIGHTS = {"palette": 0.35, "histogram": 0.25, "layout": 0.0, "detail": 0.10,
                     "brightness": 0.15, "contrast": 0.15}
KINDS = {"reference": WEIGHTS, "moodboard": MOODBOARD_WEIGHTS}
CALM_LIMITS = {"clipped": 0.02, "crushed": 0.02}     # shares of blown (luma >= 0.98) and crushed (<= 0.02) pixels


# ---------- metrics (pure numpy; tested in tests/test_autoresearch_metrics.py) ----------

def crop_dark_border(a: np.ndarray, thresh: float = 0.08) -> np.ndarray:
    """Drop near-black rows/columns at the edges (a TV bezel in the reference)."""
    l = lookdev._luma(a)
    rows = np.where(l.mean(1) > thresh)[0]
    cols = np.where(l.mean(0) > thresh)[0]
    if len(rows) < a.shape[0] // 2 or len(cols) < a.shape[1] // 2:
        return a
    return a[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]


def _area_weights(size: int, n: int) -> np.ndarray:
    """(n, size) matrix: row ``i`` holds the share of each source pixel that output pixel ``i`` covers."""
    lo = np.arange(n)[:, None] * size / n
    px = np.arange(size)[None, :]
    overlap = np.clip(np.minimum(lo + size / n, px + 1) - np.maximum(lo, px), 0, None)
    return overlap * n / size


def _resize(a: np.ndarray, w: int, h: int) -> np.ndarray:
    """Area-average when shrinking (each source pixel weighted by the area it covers, so
    uneven ratios such as 720 -> 480 stay exact); nearest sample when enlarging."""
    if a.shape[:2] == (h, w):
        return a
    for axis, n in ((0, h), (1, w)):
        size = a.shape[axis]
        if n < size:
            a = np.moveaxis(np.tensordot(_area_weights(size, n), a, axes=(1, axis)), 0, axis)
        elif n > size:
            a = np.take(a, (np.arange(n) * size / n).astype(int), axis=axis)
    return a


def sbs_path(out_dir: Path, target: str, i: int) -> Path:
    """Side-by-side image against reference ``i``; the first keeps the plain name."""
    return Path(out_dir) / (f"{target}_sbs.jpg" if i == 0 else f"{target}_sbs_{i + 1}.jpg")


def _grid(l: np.ndarray, gx: int = 8, gy: int = 5) -> np.ndarray:
    h, w = l.shape
    return np.array([[l[j * h // gy:(j + 1) * h // gy, i * w // gx:(i + 1) * w // gx].mean()
                      for i in range(gx)] for j in range(gy)]).ravel()


def _hist(a: np.ndarray, bins: int = 8) -> np.ndarray:
    q = np.minimum((a * bins).astype(int), bins - 1)
    idx = q[..., 0] * bins * bins + q[..., 1] * bins + q[..., 2]
    hgram = np.bincount(idx.ravel(), minlength=bins ** 3).astype(np.float64)
    return hgram / hgram.sum()


def _edge_density(l: np.ndarray) -> float:
    gx = np.abs(np.diff(l, axis=1)).mean()
    gy = np.abs(np.diff(l, axis=0)).mean()
    return float(gx + gy)


def components(render: np.ndarray, ref: np.ndarray, crop: bool = True) -> dict:
    """Each component in 0..1, 1 = matches the reference. ``crop`` drops a TV bezel from the
    reference (video frames); a mood-board photo is used whole."""
    if crop:
        ref = crop_dark_border(ref)
    a, b = _resize(render, 480, 270), _resize(ref, 480, 270)
    la, lb = lookdev._luma(a), lookdev._luma(b)
    palette = float(np.mean([max(0.0, 1 - lookdev.palette_distance(_palette_cached(a, s), _palette_cached(b, s)) / 0.5)
                             for s in PALETTE_SEEDS]))
    ga, gb = _grid(la), _grid(lb)
    if ga.std() > 1e-6 and gb.std() > 1e-6:
        corr = float(np.corrcoef(ga, gb)[0, 1])
    else:  # a flat grid has no correlation; identical flat grids still match exactly
        corr = 1.0 if np.allclose(ga, gb, atol=1e-6) else 0.0
    ea, eb = _edge_density(la), _edge_density(lb)
    return {
        "palette": palette,
        "histogram": float(np.minimum(_hist(a), _hist(b)).sum()),
        "layout": max(0.0, corr),
        "detail": max(0.0, 1 - abs(np.log((ea + 1e-6) / (eb + 1e-6))) / np.log(3)),
        "brightness": max(0.0, 1 - abs(la.mean() - lb.mean()) / 0.25),
        "contrast": max(0.0, 1 - abs(la.std() - lb.std()) / 0.1),
    }


def score(comp: dict, weights: dict = WEIGHTS) -> float:
    return float(sum(weights[k] * comp[k] for k in weights))


def calm(img: np.ndarray) -> dict:
    """Shares of blown highlights and crushed blacks in a graded frame."""
    l = lookdev._luma(img)
    return {"clipped": float((l >= 0.98).mean()), "crushed": float((l <= 0.02).mean())}


def calm_ok(c: dict) -> bool:
    return all(c[k] <= CALM_LIMITS[k] for k in CALM_LIMITS)


def load_target(name: str, targets: dict | None = None) -> dict:
    """The target's entry with ``kind`` and ``weights`` filled in; a bad entry is a CRASH."""
    if targets is None:
        targets = json.loads((HERE / "targets.json").read_text())
    if name not in targets:
        raise SystemExit(f"CRASH: no target {name!r} (have: {', '.join(targets)})")
    t = dict(targets[name])
    kind = t.setdefault("kind", "reference")
    if kind not in KINDS:
        raise SystemExit(f"CRASH: target {name!r} has kind {kind!r} (have: {', '.join(KINDS)})")
    w = t.setdefault("weights", dict(KINDS[kind]))
    if set(w) != set(WEIGHTS):
        raise SystemExit(f"CRASH: target {name!r} weights must name exactly {', '.join(WEIGHTS)}")
    if abs(sum(w.values()) - 1.0) > 1e-6:
        raise SystemExit(f"CRASH: target {name!r} weights sum to {sum(w.values()):.4f}, not 1")
    return t


def log_dir(target: str) -> Path:
    """Where a target's log, dashboard and report live: poolrooms keeps the original top-level files."""
    return HERE if target == "poolrooms" else HERE / target


# ---------- harness ----------

unknown_keys = config.unknown_keys          # one rule for what a preset may set, shared with the loader


def device_label(device: str, remote: str = "", gpu: str = "L4") -> str:
    """What a log line records as ``device``: scores only compare within one label."""
    if remote:
        return f"GPU:{gpu}"
    return (device or "AUTO").upper()


def run(target: str, device: str, out_dir: Path, remote: str = "", gpu: str = "L4") -> dict:
    t = load_target(target)
    preset = ROOT / t["preset"]
    try:
        config.load(str(preset))                  # refuses unknown keys anywhere in the preset's lineage
    except (ValueError, FileNotFoundError) as e:
        raise SystemExit(f"CRASH: {e}") from None
    out_dir = Path(out_dir).resolve()  # the render runs with cwd=ROOT
    out_dir.mkdir(parents=True, exist_ok=True)
    still = out_dir / f"{target}.png"
    sets = EVAL_SETS + ([f"render.device={json.dumps(device)}"] if device else [])
    cmd = [sys.executable, "-m", "wavegen", "still", "--preset", str(preset), "--frame", str(t.get("frame", 1)),
           "-o", str(still)] + sum((["--set", s] for s in sets), [])
    if remote:
        cmd += ["--remote", remote, "--gpu", gpu]
    t0 = time.time()
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    secs = time.time() - t0
    if p.returncode:
        raise SystemExit(f"CRASH: render failed\n{p.stderr[-2000:]}")
    cfg = config.load(str(preset), sets)
    graded = lookdev.grade_still(still, out_dir / f"{target}_graded.png", cfg)
    img = lookdev._load(graded)
    per_ref = []
    for r in t["refs"]:
        per_ref.append(components(img, lookdev._load(ROOT / r), crop=t["kind"] == "reference"))
    comp = {k: float(np.mean([c[k] for c in per_ref])) for k in WEIGHTS}
    sbs = [sbs_path(out_dir, target, i) for i in range(len(t["refs"]))]
    for r, path in zip(t["refs"], sbs):                 # one per reference, so each can be eyeballed
        lookdev.compare(graded, ROOT / r, path)
    return {"score": score(comp, t["weights"]), "components": comp, "render_seconds": secs,
            "kind": t["kind"], "weights": t["weights"], "calm": calm(img),
            "device": device_label(device, remote, gpu),
            "sbs": str(sbs[0]), "sbs_all": [str(s) for s in sbs]}


def loopcheck(target: str) -> bool:
    t = load_target(target)
    p = subprocess.run([sys.executable, "-m", "wavegen", "loopcheck", "--preset", str(ROOT / t["preset"]),
                        "--set", "render.resolution=[160,90]"], cwd=ROOT, capture_output=True, text=True)
    return p.returncode == 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="poolrooms")
    ap.add_argument("--device", default="", help="CPU or GPU (default: config's)")
    ap.add_argument("--out", default=str(ROOT / "out" / "autoresearch"))
    ap.add_argument("--no-loopcheck", action="store_true")
    ap.add_argument("--remote", choices=["modal"], help="render the still on a cloud GPU; scoring stays local")
    ap.add_argument("--gpu", default="L4", help="cloud GPU type for --remote (default: L4)")
    a = ap.parse_args()
    r = run(a.target, a.device, Path(a.out), a.remote or "", a.gpu)
    for k, v in r["components"].items():
        print(f"  {k:<10} {v:.4f}")
    print(f"DEVICE: {r['device']}")
    print(f"RENDER_SECONDS: {r['render_seconds']:.1f}")
    c = r["calm"]
    print(f"CLIPPED: {c['clipped']:.4f}")
    print(f"CRUSHED: {c['crushed']:.4f}")
    print(f"CALM: {'PASS' if calm_ok(c) else 'FAIL'}" + (" (advisory)" if r["kind"] == "reference" else ""))
    if not a.no_loopcheck:
        print(f"LOOPCHECK: {'PASS' if loopcheck(a.target) else 'FAIL'}")
    print(f"SBS: {' '.join(r['sbs_all'])}")
    print(f"SCORE: {r['score']:.4f}")


if __name__ == "__main__":
    main()
