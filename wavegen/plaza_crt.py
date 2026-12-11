"""The plaza's nod to the poolrooms: the same CRT, sitting in one office window of the facade.

Pure geometry (no bpy): it resolves ``plaza.crt_window`` into the ``computer`` block the props
builder already reads, so the plaza shows the very model, screensaver and all."""
from __future__ import annotations

import copy
import math

SILL_CLEAR = 0.5      # the CRT's housing is 0.48 m deep: the frame's beams must stand out at least this far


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
    highest = max(lowest, int((f["height"] - fh) // fh))            # the whole window below the roof
    return max(0, min(int(cw["bay"]), bays - 1)), max(lowest, min(int(cw["floor"]), highest))


def place_crt(cfg: dict) -> dict:
    """A copy of ``cfg`` with the computer on the chosen window's sill, when the plaza asks for it."""
    cw = cfg.get("plaza", {}).get("crt_window") or {}
    if cfg.get("kind") != "plaza" or not cw.get("enabled"):
        return cfg
    cfg = copy.deepcopy(cfg)
    f = cfg["plaza"]["facade"]
    if f["relief"] < SILL_CLEAR:
        raise ValueError(f"plaza.crt_window needs plaza.facade.relief >= {SILL_CLEAR} m: "
                         f"the CRT sits on a floor beam (relief is {f['relief']}); "
                         f"or set plaza.crt_window.enabled=false")
    bay, floor = resolve(f, cw)
    cfg["plaza"]["crt_window"].update(bay=bay, floor=floor)
    w = window(f, cfg["camera"]["location"], bay, floor)
    (x, y, z), (nx, ny) = w["sill"], w["out"]
    d = f["relief"] / 2                                             # the middle of the beam's top
    cc = cfg["computer"]
    cc["enabled"] = True
    cc["location"] = [x + nx * d, y + ny * d, z]
    # the model's screen looks down its -Y: turn that onto the outward normal, then off square
    cc["rotation_z"] = math.degrees(math.atan2(nx, -ny)) + float(cw.get("yaw", 0.0))
    cc["scale"] = float(cw.get("scale", 1.0))
    cc["keyboard"] = {**cc["keyboard"], "enabled": False}
    return cfg
