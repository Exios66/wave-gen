"""The plaza's nod to the poolrooms: the same CRT, sitting in one office window of the facade.

Pure geometry (no bpy): it resolves ``plaza.crt_window`` into the ``computer`` block the props
builder already reads, so the plaza shows the very model, screensaver and all."""
from __future__ import annotations

import copy
import math

GLASS_CLEAR = 0.025   # the housing's nearest point to the glass (the dark pane stands 0.5-1.5 cm proud)
# the model's plan in its own frame at scale 1 (x across, y back; the screen looks down -Y), for the
# default 0.48 m housing; a deeper housing grows back. tests/test_plaza_scene.py checks it against the mesh
HOUSING = {"x": 0.169, "front": -0.188, "back": 0.300}
FOOT = {"x": 0.14, "front": -0.11, "back": 0.26}
DEFAULT_DEPTH = 0.48


def window(f: dict, cam, bay: int, floor: int) -> dict:
    """Where one window of the facade is: the middle of its sill on the face, the unit vector
    along the face, the outward normal (toward ``cam``), and the opening's width and height."""
    (sx, sy), (ex, ey) = f["start"], f["end"]
    length = math.dist(f["start"], f["end"])
    ux, uy = (ex - sx) / length, (ey - sy) / length
    nx, ny = -uy, ux
    if nx * (cam[0] - sx) + ny * (cam[1] - sy) < 0:
        nx, ny = -nx, -ny
    fh = f["floor_height"]
    along = (bay + 0.5) * f["bay"]
    return {"sill": (sx + ux * along, sy + uy * along, floor * fh + fh * (1 - f["window"][1]) / 2),
            "along": (ux, uy), "out": (nx, ny),
            "size": (f["bay"] * f["window"][0], fh * f["window"][1])}


def resolve(f: dict, cw: dict) -> tuple[int, int]:
    """The bay and floor asked for, kept to windows that exist and stand on a floor beam."""
    fh = f["floor_height"]
    bays = int(math.dist(f["start"], f["end"]) // f["bay"])
    lowest = math.ceil(f["ground_floor"] / fh)                      # first storey line with a beam
    highest = int((f["height"] - fh) // fh)                         # the whole window below the roof
    if highest < lowest:
        raise ValueError(f"plaza.crt_window: the facade ({f['height']} m) has no window over a floor beam "
                         f"for the CRT to sit on; raise plaza.facade.height or set plaza.crt_window.enabled=false")
    return max(0, min(int(cw["bay"]), bays - 1)), max(lowest, min(int(cw["floor"]), highest))


def place_crt(cfg: dict) -> dict:
    """A copy of ``cfg`` with the computer on the chosen window's sill, when the plaza asks for it."""
    cw = cfg.get("plaza", {}).get("crt_window") or {}
    if cfg.get("kind") != "plaza" or not cw.get("enabled"):
        return cfg
    cfg = copy.deepcopy(cfg)
    f = cfg["plaza"]["facade"]
    bay, floor = resolve(f, cw)
    cfg["plaza"]["crt_window"].update(bay=bay, floor=floor)
    w = window(f, cfg["camera"]["location"], bay, floor)
    (x, y, z), (nx, ny) = w["sill"], w["out"]
    cc = cfg["computer"]
    # the model's screen looks down its -Y: turn that onto the outward normal, then off square
    rz = math.degrees(math.atan2(nx, -ny)) + float(cw.get("yaw", 0.0))
    scale = float(cw.get("scale", 1.0))
    grow = float(cc.get("depth", DEFAULT_DEPTH)) - DEFAULT_DEPTH
    # set the rig back from the glass until the turned, scaled housing clears it ...
    near, _ = _reach(HOUSING, grow, rz, scale, (nx, ny))
    d = GLASS_CLEAR - near
    # ... and refuse a sill too shallow for the foot to stand on (the head may overhang, as on a desk)
    _, foot = _reach(FOOT, grow, rz, scale, (nx, ny))
    if d + foot > f["relief"]:
        raise ValueError(f"plaza.crt_window: the CRT's foot needs {d + foot:.2f} m of sill, but "
                         f"plaza.facade.relief is {f['relief']} m; deepen the relief, shrink or turn "
                         f"the CRT less, or set plaza.crt_window.enabled=false")
    cc["enabled"] = True
    cc["location"] = [x + nx * d, y + ny * d, z]
    cc["rotation_z"] = rz
    cc["scale"] = scale
    cc["keyboard"] = {**cc["keyboard"], "enabled": False}
    return cfg


def _reach(plan: dict, grow: float, rz: float, scale: float, out) -> tuple[float, float]:
    """How far a plan rectangle in the model's frame reaches along ``out`` (nearest, farthest),
    once turned by ``rz`` degrees and scaled, measured from the model's origin."""
    a = math.radians(rz)
    ax = (math.cos(a) * out[0] + math.sin(a) * out[1]) * scale      # the model's +X along out
    ay = (-math.sin(a) * out[0] + math.cos(a) * out[1]) * scale     # the model's +Y along out
    ds = [px * ax + py * ay for px in (-plan["x"], plan["x"]) for py in (plan["front"], plan["back"] + grow)]
    return min(ds), max(ds)
