"""Floor-plan arithmetic for things placed in the room: where the walls and the pool are.

Pure Python, so presets can be checked (and ``config.mutate`` can keep things in
place) without Blender.
"""
from __future__ import annotations

import math

Y0 = -3.5                       # the front wall; the room runs from here to Y0 + depth


def room_box(cfg: dict) -> tuple[float, float, float, float]:
    """(x0, x1, y0, y1) of the room's inner walls."""
    room = cfg["room"]
    return -room["width"] / 2, room["width"] / 2, Y0, Y0 + room["depth"]


def _rect_gap(x, y, x0, x1, y0, y1) -> float:
    return math.hypot(max(x0 - x, 0.0, x - x1), max(y0 - y, 0.0, y - y1))


def pool_gap(cfg: dict, x: float, y: float) -> float:
    """How far (x, y) is from the pool's coping; 0 on the coping or over the water.
    The notch (a step of floor in the far-left corner) is floor, not pool."""
    pool = cfg["pool"]
    (px0, px1), (py0, py1), c = pool["x"], pool["y"], pool["coping"]
    nw, nd = pool.get("notch") or (0.0, 0.0)
    # the water is two overlapping rectangles; the coping is a square-cornered band around each
    return min(_rect_gap(x, y, px0 + nw - c, px1 + c, py0 - c, py1 + c),
               _rect_gap(x, y, px0 - c, px1 + c, py0 - c, py1 - nd + c))


def check_spot(cfg: dict, what: str, x: float, y: float, r: float) -> None:
    """Refuse a round footprint of radius ``r`` at (x, y) that is in the pool or through a wall."""
    if pool_gap(cfg, x, y) < r:
        raise ValueError(f"{what} at ({x}, {y}) is in the pool; move it onto the floor")
    x0, x1, y0, y1 = room_box(cfg)
    if not (x0 + r <= x <= x1 - r and y0 + r <= y <= y1 - r):
        raise ValueError(f"{what} at ({x}, {y}) is outside the room; move it inside the walls")


def check_plants(cfg: dict) -> None:
    pl = cfg["nature"]["plants"]
    for i, (x, y, _) in enumerate(pl["spots"]):
        check_spot(cfg, f"plant {i}", x, y, pl["pot_radius"])


def check_tree_columns(cfg: dict) -> None:
    tc = cfg["nature"]["tree_columns"]
    for i, (x, y) in enumerate(tc["spots"]):
        check_spot(cfg, f"tree column {i}", x, y, tc["trunk_radius"] * 1.35)    # the flared foot


def reach_inside(cfg: dict, x: float, y: float, angle: float, reach: float, margin: float) -> float:
    """How far from (x, y) toward ``angle`` (radians) a branch may reach and still stay
    ``margin`` inside the walls: ``reach``, or less near a wall."""
    x0, x1, y0, y1 = room_box(cfg)
    dx, dy = math.cos(angle), math.sin(angle)
    for d, lo, hi, p in ((dx, x0, x1, x), (dy, y0, y1, y)):
        if d > 1e-9:
            reach = min(reach, (hi - margin - p) / d)
        elif d < -1e-9:
            reach = min(reach, (lo + margin - p) / d)
    return max(0.0, reach)


def fits(cfg: dict, x: float, y: float, r: float) -> bool:
    try:
        check_spot(cfg, "", x, y, r)
    except ValueError:
        return False
    return True


def _refit(old: dict, new: dict, spots: list, r: float) -> list[int]:
    """Indices of ``spots`` kept after moving them in place: each is scaled with the
    room from ``old`` to ``new``, and dropped if it then lands in the pool or a wall."""
    sx = new["room"]["width"] / old["room"]["width"]
    sy = new["room"]["depth"] / old["room"]["depth"]
    keep = []
    for i, (x, y, *rest) in enumerate(spots):
        x, y = round(x * sx, 3), round(Y0 + (y - Y0) * sy, 3)
        spots[i] = [x, y, *rest]
        if fits(new, x, y, r):
            keep.append(i)
    return keep


def refit_nature(old: dict, new: dict) -> None:
    """After ``new`` has redrawn the room and pool of ``old`` (``config.mutate``), move the
    natural features' spots with it so none ends up in the pool or through a wall."""
    pl = (new.get("nature") or {}).get("plants")
    if pl:
        keep = _refit(old, new, pl["spots"], pl["pot_radius"])
        kinds = pl["kinds"]
        pl["kinds"] = [kinds[i % len(kinds)] for i in keep] or kinds   # each plant keeps its kind
        pl["spots"] = [pl["spots"][i] for i in keep]
    tc = (new.get("nature") or {}).get("tree_columns")
    if tc:
        keep = _refit(old, new, tc["spots"], tc["trunk_radius"] * 1.35)
        tc["spots"] = [tc["spots"][i] for i in keep]


def refit_sunset(old: dict, new: dict) -> None:
    """After ``config.mutate`` redrew the arches: stand the sun in the widest one, shrunk to fit it,
    under its crown and between its sides, its lower edge as far above the floor as before."""
    sun, room = new["lights"]["sunset"], new["room"]
    if sun["arch"] is None:
        return
    arches = room["back_arches"]
    sun["arch"] = arches.index(max(arches))
    was = old["lights"]["sunset"]
    foot = was["height"] - was["radius"]
    sun["radius"] = round(min(was["radius"], _sunset_room(room, sun["arch"]) * 0.92,
                              (sunset_crown(room, sun["arch"]) - foot) * 0.49), 3)
    sun["height"] = foot + sun["radius"]


def refit_poolside(old: dict, new: dict) -> None:
    """A computer staged beside or beyond the pool is part of the composition, unlike one on the desk by the
    camera: after ``config.mutate`` keep its turn, its distance from the walls behind it and the
    pool's place in the room, and add no pier in front of it."""
    comp, desk, pool = old["computer"], old["desk"], old["pool"]
    if not comp["enabled"] or comp["location"][1] <= pool["y"][0]:
        return
    sx = new["room"]["width"] / old["room"]["width"]
    sy = new["room"]["depth"] / old["room"]["depth"]
    new["computer"]["rotation_z"] = comp["rotation_z"]
    new["room"]["column"] = old["room"]["column"]
    x, y = desk["center"]
    side = old["room"]["width"] / 2 - abs(x)                 # how far its centre stands from the nearer side wall
    back = Y0 + old["room"]["depth"] - y                     # and from the back wall
    dx = math.copysign(new["room"]["width"] / 2 - side, x) - x if side < 2.0 else x * sx - x
    dy = Y0 + new["room"]["depth"] - back - y if back < 4.0 else (y - Y0) * (sy - 1)
    new["desk"]["center"] = [x + dx, y + dy]
    new["computer"]["location"] = [comp["location"][0] + dx, comp["location"][1] + dy, comp["location"][2]]
    _keep_walkways(old, new)                                 # so the desk stays on dry floor


def _keep_walkways(old: dict, new: dict) -> None:
    """Fit the pool to the redrawn room with the old width of floor on every side of it. A pool too
    small to give up that much keeps its size instead, centred where it was."""
    (px0, px1), (py0, py1) = old["pool"]["x"], old["pool"]["y"]
    dw = (new["room"]["width"] - old["room"]["width"]) / 2
    dd = new["room"]["depth"] - old["room"]["depth"]
    if px1 - px0 + 2 * dw < min(2.0, px1 - px0):
        dw = 0.0
    if py1 - py0 + dd < min(2.0, py1 - py0):
        dd = 0.0
    new["pool"]["x"], new["pool"]["y"] = [px0 - dw, px1 + dw], [py0, py1 + dd]


LOUNGER = (2.0, 0.7)                                         # length (across the walkway), width
DAYBED_R = 0.85


def colonnade_spots(cfg: dict) -> list[tuple[float, float]]:
    """(x, y) of every column: pairs either side of the pool, evenly spaced along it."""
    co, (px0, px1), (py0, py1) = cfg["room"]["colonnade"], cfg["pool"]["x"], cfg["pool"]["y"]
    n = int(co["per_side"])
    return [(x, py0 + (py1 - py0) * (i + 0.5) / n) for x in (px0 - co["gap"], px1 + co["gap"]) for i in range(n)]


def lounger_spots(cfg: dict) -> list[tuple[float, float]]:
    """(x, y) of every sun lounger: one in each gap between columns, from the near end."""
    n = int(cfg["room"]["lounge"]["per_side"])
    if n <= 0:
        return []
    spots = colonnade_spots(cfg)
    row = len(spots) // 2
    return [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for side in (spots[:row], spots[row:])
            for a, b in list(zip(side, side[1:]))[:n]]


def daybed_spots(cfg: dict) -> list[tuple[float, float]]:
    """(x, y) of the round daybeds: a row across the floor beyond the pool."""
    n = int(cfg["room"]["lounge"]["daybeds"])
    (px0, px1), py1 = cfg["pool"]["x"], cfg["pool"]["y"][1]
    y = (py1 + cfg["pool"]["coping"] + room_box(cfg)[3]) / 2
    step = 2 * DAYBED_R + 1.1
    return [((px0 + px1) / 2 + (i - (n - 1) / 2) * step, y) for i in range(n)]


def check_bathhouse(cfg: dict) -> None:
    room = cfg["room"]
    co, lo = room["colonnade"], room["lounge"]
    foot = co["size"] * 0.7                                  # half the plinth, a little wider than the shaft
    if co["per_side"] > 0:
        if co["gap"] - foot < cfg["pool"]["coping"]:
            raise ValueError(f"room.colonnade.gap {co['gap']:g} m stands the columns in the pool")
        x0, x1, _, _ = room_box(cfg)
        if any(not x0 + foot < x < x1 - foot for x, _ in colonnade_spots(cfg)):
            raise ValueError(f"room.colonnade.gap {co['gap']:g} m stands the columns in a wall")
    if lo["per_side"] > max(0, co["per_side"] - 1):
        raise ValueError(f"room.lounge.per_side {lo['per_side']} is more than the gaps between "
                         f"{co['per_side']} columns a side")
    for i, (x, y) in enumerate(lounger_spots(cfg)):
        for end in (-LOUNGER[0] / 2, LOUNGER[0] / 2):        # its foot over the water, or its head in the wall
            check_spot(cfg, f"room.lounge lounger {i}", x + end, y, 0.05)
    for i, (x, y) in enumerate(daybed_spots(cfg)):
        check_spot(cfg, f"room.lounge daybed {i}", x, y, DAYBED_R)


def refit_colonnade(old: dict, new: dict) -> None:
    """After ``config.mutate``: columns, pool edge and roof opening were lined up, so keep the walkways'
    width, add no pier among the columns, and move the camera out or in with the walls."""
    if old["room"]["colonnade"]["per_side"] <= 0:
        return
    _keep_walkways(old, new)
    new["room"]["column"] = old["room"]["column"]
    k = new["room"]["width"] / old["room"]["width"]
    for key in ("location", "target"):
        new["camera"][key] = [new["camera"][key][0] * k, *new["camera"][key][1:]]


FLOOR_PATTERNS = ("square", "hex")


def check_lobby(cfg: dict) -> None:
    """The plaza's lobby glass runs from inset + overhang behind the cantilever's front edge to
    inset in front of its back edge: refuse a block too shallow to leave any glass between."""
    c = cfg["plaza"]["cantilever"]
    if not c["enabled"]:
        return
    depth = c["max"][1] - c["min"][1]
    need = 2 * c["lobby_inset"] + c["lobby_overhang"]
    if depth <= need:
        raise ValueError(f"plaza.cantilever is {depth:g} m deep, but its lobby needs more than "
                         f"2 x lobby_inset + lobby_overhang = {need:g} m")


def _sunset_room(room: dict, i: int) -> float:
    """Half the clear width of back arch ``i``, inside the nested arch if it has one."""
    na = room.get("nested_arch")
    return room["back_arches"][i] / 2 - (na["inset"] if na and na["arch"] == i else 0.0)


def arch_rise(width: float, room: dict) -> float:
    """How far an arch of ``width`` climbs above its spring line."""
    if room.get("catenary"):
        return room["catenary"] * width
    rc = room.get("arch_corner_radius")
    return width / 2 if rc is None else min(rc, width / 2)


def sunset_crown(room: dict, i: int) -> float:
    """Height of the top of back arch ``i``, or of the nested arch if it has one."""
    width, na = room["back_arches"][i], room.get("nested_arch")
    rise = arch_rise(width, room)
    spring = min(room["spring_height"], room["height"] - 0.6 - rise)
    if not (na and na["arch"] == i):
        return spring + rise
    rc = room.get("arch_corner_radius")
    inner = dict(room, arch_corner_radius=None if rc is None else max(rc - na["inset"], 0.0))
    return spring - na["drop"] + arch_rise(width - 2 * na["inset"], inner)


def check_sunset(cfg: dict) -> None:
    """The sunset disc has to fit inside the back arch it stands in (and inside the nested arch, if any)."""
    sun, room = cfg["lights"]["sunset"], cfg["room"]
    i, arches = sun["arch"], room["back_arches"]
    if i is None:
        return
    if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(arches):
        raise ValueError(f"lights.sunset.arch {i!r} is not one of the {len(arches)} back arches (0..{len(arches) - 1})")
    half = _sunset_room(room, i)
    if sun["radius"] > half:
        raise ValueError(f"lights.sunset.radius {sun['radius']:g} m is wider than back arch {i} ({half:g} m half-width)")
    crown = sunset_crown(room, i)
    if sun["height"] + sun["radius"] > crown + 1e-6:
        raise ValueError(f"lights.sunset reaches {sun['height'] + sun['radius']:g} m, over the crown of back arch {i} "
                         f"({crown:g} m); lower or shrink it")


NEON_WALLS = ("back", "left", "right")


def check(cfg: dict) -> None:
    """Refuse a layout that cannot be built, before any slow (or destructive) work starts."""
    pattern = cfg["room"].get("floor_pattern", "square")
    if pattern not in FLOOR_PATTERNS:
        raise ValueError(f"unknown floor_pattern {pattern!r} (have: {', '.join(FLOOR_PATTERNS)})")
    if cfg.get("kind") == "plaza":
        check_lobby(cfg)
    else:
        check_sunset(cfg)
        check_bathhouse(cfg)
        bad = [w for w in cfg["lights"]["neon"]["walls"] if w not in NEON_WALLS]
        if bad:
            raise ValueError(f"unknown lights.neon.walls {bad} (have: {', '.join(NEON_WALLS)})")
    nat = cfg.get("nature") or {}
    if nat.get("plants", {}).get("enabled"):
        check_plants(cfg)
    if nat.get("tree_columns", {}).get("enabled"):
        check_tree_columns(cfg)
