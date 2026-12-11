"""Turn a phone recording of a TV back into the picture that was on the TV.

A reference filmed off a screen carries the camera's transform on top of the scene:
an HDR (HLG/PQ) encoding, the phone's rotation flag, keystone from filming at an
angle, the dark bezel around the panel, a black level lifted by room light, and
moiré from the panel's pixel grid. Comparing a render against that frame scores
the transform, not the scene. This module undoes it.

1. ``decode_frame`` tone-maps HDR to SDR BT.709. ffmpeg applies the rotation flag.
2. ``find_screen`` finds the panel's edges against the bezel and fits a line to each.
   An edge that runs off the frame is reported as missing, never guessed.
3. ``rectify`` maps the panel back to a rectangle and crops to the largest 16:9
   window that holds only picture. It subtracts the bezel's black and samples with
   area averaging, which also smooths the moiré.

A missing edge is taken to be parallel to the opposite edge, as when the phone is
held level. It is placed at the frame border, so only what was filmed is kept.
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

HDR_TRANSFERS = {"arib-std-b67", "smpte2084"}


# ---------------------------------------------------------------- geometry

def homography(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """3x3 matrix taking the four ``src`` points to the four ``dst`` points."""
    A = []
    for (x, y), (u, v) in zip(src, dst):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y, -u])
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y, -v])
    H = np.linalg.svd(np.asarray(A, float))[2][-1].reshape(3, 3)
    return H / H[2, 2]


def apply_homography(H: np.ndarray, pts: np.ndarray) -> np.ndarray:
    p = np.c_[pts, np.ones(len(pts))] @ H.T
    return p[:, :2] / p[:, 2:]


@dataclass
class Edge:
    """A straight edge. ``horizontal``: y = slope * x + offset. Otherwise x = slope * y + offset."""
    slope: float
    offset: float
    horizontal: bool

    def y_at(self, x):
        assert self.horizontal
        return self.slope * x + self.offset

    def x_at(self, y):
        assert not self.horizontal
        return self.slope * y + self.offset


def _cross(h: Edge, v: Edge) -> tuple[float, float]:
    x = (v.slope * h.offset + v.offset) / (1 - v.slope * h.slope)
    return x, h.y_at(x)


@dataclass
class Screen:
    top: Edge | None
    bottom: Edge | None
    left: Edge | None
    right: Edge | None
    shape: tuple[int, int]  # (h, w) of the frame the edges were found in

    def quad(self) -> np.ndarray:
        """Corners TL, TR, BR, BL. Missing edges are parallel to their opposite edge, at the frame border."""
        h, w = self.shape
        top, bottom = self.top, self.bottom
        if top is None and bottom is None:
            top, bottom = Edge(0, 0, True), Edge(0, h - 1, True)
        elif top is None:
            top = Edge(bottom.slope, bottom.offset - min(bottom.y_at(0), bottom.y_at(w - 1)), True)
        elif bottom is None:
            bottom = Edge(top.slope, top.offset + (h - 1) - max(top.y_at(0), top.y_at(w - 1)), True)
        left, right = self.left, self.right
        if left is None and right is None:
            left, right = Edge(0, 0, False), Edge(0, w - 1, False)
        elif left is None:
            left = Edge(right.slope, right.offset - min(right.x_at(0), right.x_at(h - 1)), False)
        elif right is None:
            right = Edge(left.slope, left.offset + (w - 1) - max(left.x_at(0), left.x_at(h - 1)), False)
        return np.array([_cross(top, left), _cross(top, right), _cross(bottom, right), _cross(bottom, left)])


# ---------------------------------------------------------------- edges

def _luma(img: np.ndarray) -> np.ndarray:
    return img[..., :3] @ np.array([0.2126, 0.7152, 0.0722], np.float32)


def _last_run_end(mask: np.ndarray, run: int) -> np.ndarray:
    """Per row: index of the last True that ends a run of at least ``run`` Trues, or -1."""
    c = np.zeros(mask.shape, np.int32)
    acc = np.zeros(mask.shape[0], np.int32)
    for j in range(mask.shape[1]):
        acc = np.where(mask[:, j], acc + 1, 0)
        c[:, j] = acc
    ok = c >= run
    last = mask.shape[1] - 1 - np.argmax(ok[:, ::-1], 1)
    last = np.where(ok.any(1), last, -1)
    # the run ends at the last bright pixel after it
    out = last.copy()
    for i in np.flatnonzero(last >= 0):
        j = last[i]
        while j + 1 < mask.shape[1] and mask[i, j + 1]:
            j += 1
        out[i] = j
    return out


def _fit(t: np.ndarray, s: np.ndarray, horizontal: bool, need: int) -> Edge | None:
    """Line s = a t + b through the points, dropping outliers. None if too few points agree."""
    keep = np.ones(len(t), bool)
    for _ in range(5):
        if keep.sum() < need:
            return None
        a, b = np.polyfit(t[keep], s[keep], 1)
        r = np.abs(s - (a * t + b))
        tol = max(1.0, 3 * np.median(r[keep]))
        keep = r <= tol
    return Edge(float(a), float(b), horizontal) if keep.sum() >= need else None


def find_screen(img: np.ndarray, threshold: float = 0.06, run: int | None = None) -> Screen:
    """Find the panel's edges: where picture (luma above ``threshold``) meets the dark bezel."""
    h, w = img.shape[:2]
    bright = _luma(img) > threshold
    run = run or max(8, w // 100)

    def scan(mask: np.ndarray, flip: bool) -> tuple[np.ndarray, np.ndarray]:
        m = mask[:, ::-1] if flip else mask
        end = _last_run_end(m, run).astype(float)
        n = m.shape[1]
        valid = (end >= 0) & (end < n - 1)  # bright up to the frame border: the edge is off-frame
        pos = (n - 1 - end - 0.5) if flip else (end + 0.5)
        return np.flatnonzero(valid).astype(float), pos[valid]

    def edge(mask, flip, horizontal, lo, hi):
        t, s = scan(mask, flip)
        sel = (t >= lo) & (t <= hi)
        return _fit(t[sel], s[sel], horizontal, need=max(20, (hi - lo) // 10))

    right = edge(bright, False, False, 0, h - 1)
    left = edge(bright, True, False, 0, h - 1)
    # scan columns only between the side edges, clear of the bezel
    x_lo = 0 if left is None else int(max(left.x_at(0), left.x_at(h - 1))) + run
    x_hi = w - 1 if right is None else int(min(right.x_at(0), right.x_at(h - 1))) - run
    bottom = edge(bright.T, False, True, x_lo, x_hi)
    top = edge(bright.T, True, True, x_lo, x_hi)
    # refit the sides on rows between the top and bottom only: a steep top or bottom edge would
    # otherwise lend the side scans points that belong to it
    xs = (0, w - 1)
    y_lo = 0 if top is None else int(max(top.y_at(x) for x in xs)) + run
    y_hi = h - 1 if bottom is None else int(min(bottom.y_at(x) for x in xs)) - run
    if y_hi - y_lo > max(40, h // 10):
        right = edge(bright, False, False, y_lo, y_hi) if right is not None else None
        left = edge(bright, True, False, y_lo, y_hi) if left is not None else None
    return Screen(top, bottom, left, right, (h, w))


def bezel_black(img: np.ndarray, screen: Screen, margin: float = 4) -> float:
    """Median level of the bezel beyond the filmed edges: the black the camera recorded."""
    h, w = img.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w].astype(float)
    out = np.zeros((h, w), bool)
    if screen.top is not None:
        out |= ys < screen.top.y_at(xs) - margin
    if screen.bottom is not None:
        out |= ys > screen.bottom.y_at(xs) + margin
    if screen.left is not None:
        out |= xs < screen.left.x_at(ys) - margin
    if screen.right is not None:
        out |= xs > screen.right.x_at(ys) + margin
    return float(np.median(_luma(img)[out])) if out.any() else 0.0


# ---------------------------------------------------------------- rectify

def _sample(img: np.ndarray, xy: np.ndarray) -> np.ndarray:
    """Bilinear lookup of ``img`` at float coordinates ``xy`` (..., 2)."""
    h, w = img.shape[:2]
    x = np.clip(xy[..., 0], 0, w - 1)
    y = np.clip(xy[..., 1], 0, h - 1)
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    x1, y1 = np.minimum(x0 + 1, w - 1), np.minimum(y0 + 1, h - 1)
    fx, fy = (x - x0)[..., None], (y - y0)[..., None]
    return ((img[y0, x0] * (1 - fx) + img[y0, x1] * fx) * (1 - fy)
            + (img[y1, x0] * (1 - fx) + img[y1, x1] * fx) * fy)


def _valid_window(valid: np.ndarray) -> tuple[int, int, int, int]:
    """Shrink a box from the outside until it holds only valid cells: (y0, y1, x0, x1), inclusive."""
    y0, x0, (y1, x1) = 0, 0, (n - 1 for n in valid.shape)
    while y0 < y1 and x0 < x1:
        sides = {"t": (~valid[y0, x0:x1 + 1]).mean(), "b": (~valid[y1, x0:x1 + 1]).mean(),
                 "l": (~valid[y0:y1 + 1, x0]).mean(), "r": (~valid[y0:y1 + 1, x1]).mean()}
        worst = max(sides, key=sides.get)
        if sides[worst] == 0:
            break
        if worst == "t":
            y0 += 1
        elif worst == "b":
            y1 -= 1
        elif worst == "l":
            x0 += 1
        else:
            x1 -= 1
    return y0, y1, x0, x1


def _grow(m: np.ndarray) -> np.ndarray:
    """``m`` plus its four-neighbours."""
    g = m.copy()
    g[1:] |= m[:-1]
    g[:-1] |= m[1:]
    g[:, 1:] |= m[:, :-1]
    g[:, :-1] |= m[:, 1:]
    return g


def _window_without_occluders(valid: np.ndarray, luma: np.ndarray, black: float,
                              keep: float = 0.85) -> tuple[int, int, int, int]:
    """``_valid_window``, also clear of things in front of the screen.

    An occluder (a chair back, a head) is as dark as the bezel and reaches in from the
    picture's border. Such dark regions are cropped too, unless that costs more than
    ``1 - keep`` of the picture: then the dark is content (a night sky), and it stays.
    """
    dark = valid & (luma < black + 0.03)
    # seed at the grid border and next to unfilmed cells, then grow through dark cells
    filmed = np.zeros((valid.shape[0] + 2, valid.shape[1] + 2), bool)
    filmed[1:-1, 1:-1] = valid
    occ = _grow(~filmed)[1:-1, 1:-1] & dark
    while True:
        g = _grow(occ) & dark
        if (g == occ).all():
            break
        occ = g

    def area(win):
        y0, y1, x0, x1 = win
        return (y1 - y0 + 1) * (x1 - x0 + 1)

    base = _valid_window(valid)
    clear = _valid_window(valid & ~occ) if occ.any() else base
    return clear if area(clear) >= keep * area(base) else base


def _vanishing_point(a0, a1, b0, b1):
    """Where lines a0-a1 and b0-b1 meet, or None when they are (nearly) parallel in the image."""
    h = lambda p: np.array([p[0], p[1], 1.0])
    v = np.cross(np.cross(h(a0), h(a1)), np.cross(h(b0), h(b1)))
    span = max(np.abs(np.asarray([a0, a1, b0, b1])).max(), 1.0)
    return None if abs(v[2]) < 1e-9 * span * span else v[:2] / v[2]


def focal_length(quad: np.ndarray, shape: tuple[int, int]) -> float:
    """The camera's focal length in pixels, from a filmed rectangle: its two vanishing points are
    perpendicular directions. With an edge pair parallel in the image (or a missing edge) that
    can't be solved, so fall back to a phone's main camera, about 70 degrees across."""
    h, w = shape[:2]
    c = np.array([w / 2, h / 2])
    default = 0.71 * max(w, h)
    v1 = _vanishing_point(quad[0], quad[1], quad[3], quad[2])
    v2 = _vanishing_point(quad[0], quad[3], quad[1], quad[2])
    if v1 is None or v2 is None:
        return default
    f2 = -np.dot(v1 - c, v2 - c)
    f = np.sqrt(f2) if f2 > 0 else 0.0
    return f if 0.3 * max(w, h) < f < 5 * max(w, h) else default


def panel_aspect(quad: np.ndarray, shape: tuple[int, int], focal: float | None = None) -> float:
    """Width / height of the real rectangle filmed as ``quad`` (TL, TR, BR, BL). Under perspective
    the image's edge lengths are not in that proportion; the camera's focal length recovers it."""
    h, w = shape[:2]
    f = focal or focal_length(quad, shape)
    H = homography(np.array([[0, 0], [1, 0], [1, 1], [0, 1]], float), np.asarray(quad, float))
    Kinv = np.array([[1 / f, 0, -w / (2 * f)], [0, 1 / f, -h / (2 * f)], [0, 0, 1]])
    m = Kinv @ H
    return float(np.linalg.norm(m[:, 0]) / np.linalg.norm(m[:, 1]))


def rectify(img: np.ndarray, screen: Screen, size: tuple[int, int] = (960, 540), *,
            black_level: bool = True, inset: float = 0.01, return_map: bool = False):
    """The panel as a flat ``size`` (w, h) picture. With ``return_map``, also the source (x, y) of each pixel."""
    h, w = img.shape[:2]
    quad = screen.quad()
    rw = int(round((np.linalg.norm(quad[1] - quad[0]) + np.linalg.norm(quad[2] - quad[3])) / 2))
    rh = int(round(rw / panel_aspect(quad, (h, w))))  # true proportions, not the image's edge lengths
    H = homography(np.array([[0, 0], [rw, 0], [rw, rh], [0, rh]], float), quad)  # flat -> frame

    # which flat pixels were actually filmed (land inside the frame), on a coarse grid
    step = max(1, max(rw, rh) // 480)
    gy, gx = (np.mgrid[0:rh // step, 0:rw // step].astype(float) + 0.5) * step
    src = apply_homography(H, np.c_[gx.ravel(), gy.ravel()]).reshape(*gx.shape, 2)
    valid = (src[..., 0] >= 0) & (src[..., 0] <= w - 1) & (src[..., 1] >= 0) & (src[..., 1] <= h - 1)
    black = bezel_black(img, screen)
    y0, y1, x0, x1 = _window_without_occluders(valid, _luma(_sample(img, src)), black)
    fx0, fx1, fy0, fy1 = x0 * step, (x1 + 1.0) * step, y0 * step, (y1 + 1.0) * step
    # inset away from the bezel's blurred boundary, then trim to the output aspect around the centre
    dx, dy = inset * rw, inset * rh
    fx0, fx1, fy0, fy1 = fx0 + dx, fx1 - dx, fy0 + dy, fy1 - dy
    aspect = size[0] / size[1]
    if (fx1 - fx0) / (fy1 - fy0) > aspect:
        cut = (fx1 - fx0) - (fy1 - fy0) * aspect
        fx0, fx1 = fx0 + cut / 2, fx1 - cut / 2
    else:
        cut = (fy1 - fy0) - (fx1 - fx0) / aspect
        fy0, fy1 = fy0 + cut / 2, fy1 - cut / 2

    # area-average: sample a few sub-pixels per output pixel (also tames the panel's moiré)
    ow, oh = size
    ss = max(1, int(np.ceil(max((fx1 - fx0) / ow, (fy1 - fy0) / oh))))
    acc = np.zeros((oh, ow, img.shape[2]), np.float32)
    for sy in range(ss):
        for sx in range(ss):
            u = fx0 + (fx1 - fx0) * (np.arange(ow) + (sx + 0.5) / ss) / ow
            v = fy0 + (fy1 - fy0) * (np.arange(oh) + (sy + 0.5) / ss) / oh
            uu, vv = np.meshgrid(u, v)
            xy = apply_homography(H, np.c_[uu.ravel(), vv.ravel()]).reshape(oh, ow, 2)
            acc += _sample(img, xy)
    out = acc / ss ** 2
    if black_level:
        out = np.clip((out - black) / (1 - black), 0, 1)
    if not return_map:
        return out
    u = fx0 + (fx1 - fx0) * (np.arange(ow) + 0.5) / ow
    v = fy0 + (fy1 - fy0) * (np.arange(oh) + 0.5) / oh
    uu, vv = np.meshgrid(u, v)
    return out, apply_homography(H, np.c_[uu.ravel(), vv.ravel()]).reshape(oh, ow, 2)


# ---------------------------------------------------------------- decode

def decode_filter(transfer: str | None, width: int) -> str:
    """ffmpeg filter chain to SDR BT.709 at ``width``. HLG/PQ are tone-mapped (Hable, no desaturation)."""
    scale = f"scale={width}:-2"
    if transfer not in HDR_TRANSFERS:
        return scale
    return ("zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
            f"zscale=t=bt709:m=bt709:r=tv,format=yuv420p,{scale}")


def _transfer(video: Path) -> str | None:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=color_transfer", "-of", "json", str(video)],
                         capture_output=True, text=True, check=True).stdout
    streams = json.loads(out).get("streams") or [{}]
    return streams[0].get("color_transfer")


def decode_frame(video: Path, t: float, width: int = 1920) -> np.ndarray:
    """The frame at ``t`` seconds as SDR float RGB (H, W, 3), upright (ffmpeg applies the rotation flag)."""
    if not t >= 0:
        raise ValueError(f"a time in the recording can't be negative, got {t}")
    seek = ["-ss", str(t)] if t > 0 else []  # a seek, even to 0, yields nothing from a single image
    raw = subprocess.run(["ffmpeg", "-v", "error", *seek, "-i", str(video), "-frames:v", "1",
                          "-vf", decode_filter(_transfer(video), width), "-f", "image2pipe",
                          "-vcodec", "ppm", "-"], capture_output=True, check=True).stdout
    if not raw:
        raise ValueError(f"no frame at {t:g}s in {video}")
    # PPM: P6\n<w> <h>\n<max>\n<bytes>; exactly one whitespace byte follows <max>, and the
    # pixel bytes after it may themselves be whitespace values, so don't split them off
    header = re.match(rb"P6\s+(\d+)\s+(\d+)\s+(\d+)\s", raw)
    w, h = int(header[1]), int(header[2])
    data = raw[header.end(): header.end() + w * h * 3]
    return np.frombuffer(data, np.uint8).reshape(h, w, 3).astype(np.float32) / 255


def save_jpeg(img: np.ndarray, path: Path) -> None:
    h, w = img.shape[:2]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    data = (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                    "-i", "-", "-q:v", "2", str(path)], input=data.tobytes(), check=True)


def references(video: Path, times: list[float], out_dir: Path, size=(960, 540)) -> list[dict]:
    """Rectified reference stills from a TV recording, one per time. Returns what was found per frame."""
    found = []
    for t in times:
        img = decode_frame(video, t)
        scr = find_screen(img)
        if all(getattr(scr, k) is None for k in ("top", "bottom", "left", "right")):
            raise ValueError(f"no screen found at {t}s in {video}: nothing stands out from the dark")
        stamp = f"{t:g}" if float(f"{t:g}") == t else repr(t)   # tv4.jpg, but 1.000001 and 1.000002 apart
        path = Path(out_dir) / f"tv{stamp}.jpg"
        save_jpeg(rectify(img, scr, size), path)
        found.append({"t": t, "path": str(path), "black": round(bezel_black(img, scr), 4),
                      "edges": [k for k in ("top", "bottom", "left", "right") if getattr(scr, k) is not None]})
    return found
