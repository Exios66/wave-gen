"""Preset / configuration handling.

A preset is a JSON file of nested sections that lists only what it changes.
``"extends": "<preset>"`` builds it on another preset (which may itself extend
one); the chain ends on ``DEFAULTS``. Values can be overridden from the CLI
with dotted keys, e.g. ``--set render.samples=32``.

Library notes (``extends``, ``description``, ``tags`` and any ``_``-prefixed
key) describe a preset and never reach the config, so rewording them does not
invalidate rendered frames. Any other key the config does not have is refused.
"""
from __future__ import annotations

import copy
import json
import os
import random
from pathlib import Path

from . import layout

PRESET_DIR = Path(__file__).parent / "presets"

# Colors are linear-ish RGB in 0..1 (Blender takes scene-linear values).
DEFAULTS: dict = {
    "name": "poolrooms",
    "seed": 4290,
    "kind": "poolroom",               # poolroom (the interior rooms) | plaza (outdoor courtyard in rain)
    "render": {
        "engine": "cycles",          # cycles | eevee
        "device": "AUTO",            # AUTO | CPU | GPU  (Cycles only)
        "resolution": [1920, 1080],
        "percentage": 100,
        "fps": 30,
        "seconds": 60.0,            # loop length; every motion completes whole cycles
        "samples": 96,
        "denoise": True,
        "max_bounces": 6,
        "view_transform": "AgX",
        "look": "AgX - Medium High Contrast",
        "exposure": -1.3,
        "gamma": 1.0,
        "motion_blur": 0.5,          # shutter in frames; 0 disables (smooth dust / camera motion)
        "bloom": {"threshold": 1.4, "strength": 0.4, "size": 0.7},   # only lamps bloom; no milky veil
        "lens": {"distortion": -0.012, "dispersion": 0.012},
        # distance fade toward the sky's own colour (world colour x strength), from start over depth
        # metres; 0 adds no pass and no node
        "mist": {"strength": 0.0, "start": 15.0, "depth": 120.0},
        "format": "PNG",             # PNG frames -> post.py assembles MP4
    },
    "palette": {
        "tile": [0.90, 0.93, 0.94],
        "tile_jitter": 0.035,
        "floor_tile": None,                    # None = same as tile
        "grout": [0.34, 0.42, 0.46],
        "alcove_tile": [0.92, 0.91, 0.88],     # white square tile inside the alcoves (lit warm)
        "alcove_grout": [0.55, 0.56, 0.58],
        "alcove_plaster": [0.94, 0.91, 0.86],  # warm white above the alcove tile
        "plaster": [0.56, 0.86, 0.93],
        "ceiling": [0.42, 0.80, 0.92],
        "pool_tile": [0.16, 0.72, 0.76],
        "water": [0.45, 0.95, 0.90],
        "water_absorb": [0.25, 0.80, 0.78],
        "beige": [0.70, 0.50, 0.34],
        "key_cap": [0.70, 0.57, 0.45],
        "desk": [0.74, 0.70, 0.86],
        "screen": [0.02, 0.04, 0.30],
        "screen_glow": [0.06, 0.12, 0.62],
        "warm_light": [1.0, 0.72, 0.42],
        "cool_light": [0.52, 0.88, 1.0],
        "accent_light": [0.82, 0.42, 1.0],
        "world": [0.38, 0.72, 0.92],
        "haze": [0.78, 0.90, 1.0],
        "dust": [1.0, 0.97, 0.95],
        "sun": [1.0, 0.9, 0.74],
        "leaf": [0.2, 0.42, 0.14],
        "planter": [0.93, 0.9, 0.86],
        "column": None,                         # tree columns; None = plaster
        "lily_pad": [0.11, 0.3, 0.09],
        "lily_flower": [1.0, 0.72, 0.86],
        "cushion": [0.75, 0.8, 0.82],           # loungers and daybeds
        "wicker": [0.1, 0.07, 0.05],
        "icon": [[1.0, 0.45, 0.65], [1.0, 0.85, 0.35], [0.45, 1.0, 0.65],
                 [0.40, 0.75, 1.0], [0.75, 0.50, 1.0], [1.0, 0.60, 0.40]],
    },
    "room": {
        "width": 16.0,
        "depth": 26.0,
        "height": 6.4,
        "wall_thickness": 0.45,
        "tile_size": 0.13,
        "floor_tile_size": 0.30,    # big square floor tiles, as in the video
        "grout_width": 0.022,       # wide enough to resolve at 1080p across the room
        "bevel": 0.05,
        "spring_height": 3.6,       # height where an arch starts curving
        "alcove_depth": 3.2,
        "alcove_tile_size": None,   # None = same as tile_size; the clip's alcove tiles are larger
        "alcove_wainscot": 2.4,     # alcove walls: tile below this height, plaster above
        "wall_wainscot": 0.0,       # room walls and pier: tile below this height; 0 = plain plaster
        "arch_corner_radius": None,  # None = round-topped arches; a radius gives flat tops with rounded corners
        "catenary": None,                  # None = as above; a ratio = Gaudi hanging-chain arches rising ratio x width
        "floor_pattern": "square",         # square | hex (a honeycomb floor, floor_tile_size flat-to-flat)
        "arch_surround": {"width": 0.22, "depth": 0.12},   # moulded reveal around each arch
        # a second, smaller arch set inside one back alcove: {"arch": index into back_arches,
        # "inset": m narrower per side, "drop": m lower, "depth": m behind the wall, "thickness": m, "color": optional plaster colour}
        "nested_arch": None,
        "back_arches": [3.0, 5.4, 3.0],   # widths, left -> right
        "side_arches": [3.2, 3.2],       # per side wall
        "ceiling_tray": {"inset": 2.0, "steps": 3, "step_height": 0.28},
        "column": True,             # the pier + tiled passage behind the computer
        "pier": {"xy": [-3.0, 6.2], "width": 1.1, "depth": 1.0},   # rounded front faces the camera
        # lit passage left of the pier; sconce_power > 0 adds a visible wall lamp on its back wall
        "bay": {"width": 2.2, "depth": 3.4, "height": 3.0, "wainscot": 1.9, "sconce_power": 0.0, "sconce_at": 0.5,
                "sconce_height": None},   # sconce_at: 0..1 across the back wall; height None = alcove lamp height
        # ---- the bathhouse kit (all off by default) ----
        "marble": {"amount": 0.0, "scale": 0.55, "vein": [0.2, 0.3, 0.32]},   # veins in the plaster, ceiling and columns
        "imposts": False,           # stepped stone capitals on the piers where each arch springs
        # square marble columns down both sides of the pool; gap = pool edge to column centre (m).
        # uplight: a lamp in the floor at each foot, washing up the shaft (power 0 = none)
        "colonnade": {"per_side": 0, "size": 0.75, "gap": 1.6,
                      "uplight": {"power": 0.0, "color": [0.35, 0.65, 1.0], "strength": 30.0}},
        # the tray ceiling opens to a hipped glass roof under a twinkling night sky
        "glass_roof": {"enabled": False, "rise": 2.4, "bay": 2.4, "bar": 0.08,
                       "sky": [[0.03, 0.02, 0.32], [0.1, 0.07, 0.75]],    # overhead, near the horizon
                       "sky_strength": 1.0, "stars": 0.5, "star_strength": 6.0,   # stars: share of the possible stars lit
                       "moon_power": 0.0, "moon_color": [0.35, 0.4, 1.0]},        # soft light falling through it (W)
        "lounge": {"per_side": 0, "daybeds": 0},   # sun loungers between the columns; round daybeds beyond the pool
    },
    "pool": {
        "x": [-2.6, 6.2],
        "y": [3.6, 18.5],          # long pool; a tiled walkway runs on to the back wall
        "depth": 0.9,
        "water_level": -0.10,
        "coping": 0.30,             # width of the raised tiled lip
        "kerb": {"height": 0.05, "pool_tile": False},   # lip height; pool_tile = clad it in the pool's tile
        "steps": 0,                 # wide steps under water, down from the far end
        "notch": None,              # [width, depth] of a step filling the far-left corner; None = plain rectangle
        "wave_scale": 1.6,
        "wave_strength": 0.18,
        "wave_cycles": 1,           # ripple evolutions per loop (whole number)
        # 0..1: light crossing the surface gathers into a moving web, so lamps above ripple on the pool
        # floor and lamps under water (lights.pool_lamps) throw water-light over the walls and ceiling
        "shimmer": 0.0,
        "shimmer_scale": 1.1,       # webs per metre on the surface
        # light lines on the pool floor; wobble > 0 bends their straight edges (m), as real water-light curves
        "caustics": {"scale": 1.8, "strength": 0.9, "color": [0.80, 1.0, 0.97], "wobble": 0.0},
    },
    "computer": {
        "enabled": True,
        "location": [-1.0, 0.32, 0.86],    # sits on the desk
        "rotation_z": 55.0,                # degrees
        "scale": 1.0,
        "depth": 0.48,                     # housing depth (m); the front stays put, the tube grows back
        "tilt": 0.0,                       # degrees the monitor head leans back on its foot
        "keyboard": {"enabled": True, "offset": [-0.10, -0.44], "yaw": -10.0},   # in the computer's own frame: x right, y back (m, degrees)
        "screen_strength": 2.4,
        "scanlines": 240,
        "screensaver": "emblem",           # emblem | flower
        "emblem": {
            "text": "WAVE GEN",
            "shape": "sun",                # sun | triangle | orb
            "font": None,                  # path to a .ttf/.otf; None = Blender's built-in font
            "scale": 0.56,                 # emblem width as a fraction of the screen width (the text spans it)
            "speed": 0.06,                 # screen widths per second (rounded to whole bounces per loop)
            "margin": 0.04,                # keep clear of the bezel (fraction of the screen)
            "palette": [                   # disc gradient [top, bottom]; steps on every wall hit.
                [[1.0, 0.45, 0.72], [0.52, 0.26, 0.95]],   # pink -> violet
                [[0.40, 0.88, 1.0], [0.58, 0.34, 1.0]],    # cyan -> purple
                [[1.0, 0.70, 0.55], [0.78, 0.32, 0.88]],   # peach -> magenta-purple
                [[0.80, 0.66, 1.0], [0.40, 0.30, 0.90]],   # lavender -> indigo
            ],
        },
        "icon_spin_period": 5.0,           # flower mode: seconds per turn
        "icon_tumble_period": 7.5,
    },
    "desk": {"enabled": True, "size": [1.5, 1.30, 0.06], "top": 0.86, "center": [-1.04, 0.175],
             "roughness": 0.3, "coat": 0.0},      # laminate gloss; the clip's desk is a polished top
    "lights": {
        "alcove_type": "SPOT",       # SPOT (wall-wash hotspot) | AREA
        "alcove_power": 260.0,
        "alcove_radius": 0.08,
        "alcove_height": 0.6,        # sconce height as a fraction of room.spring_height
        "alcove_fill": 120.0,        # soft warm point light filling each alcove
        "sconces": True,
        "halo_radius": 0.0,          # > 0: a soft glow disc of this radius on the wall behind each alcove lamp
        "halo_strength": 4.0,
        # small bright discs in the flat ceiling over the right walkway; span = where the row
        # starts and ends as fractions of the room's depth
        "downlights": {"count": 0, "radius": 0.06, "strength": 25.0, "span": [0.3, 0.9]},
        "cove_power": 2200.0,
        "cove_spread": 180.0,        # degrees; narrower aims the cove down at the pool and off the side walls
        "accent_power": 2400.0,
        "accent_size": 4.5,
        "accent_location": [-3.4, -0.2, 1.9],
        "world_strength": 0.35,
        # round lamps set in the pool's long walls under water: the water glows from within
        # (power 0 = none). colors take turns down each side.
        "pool_lamps": {"power": 0.0, "per_side": 4, "depth": 0.45, "radius": 0.11, "strength": 40.0,
                       "colors": [[0.35, 0.9, 1.0]]},
        # a glowing tube around every arch of the listed walls (back | left | right); colors take turns
        "neon": {"walls": [], "colors": [[1.0, 0.12, 0.55], [0.1, 0.75, 1.0]], "strength": 14.0,
                 "radius": 0.02, "offset": 0.1},   # offset: how far outside the arch's moulding it runs (m)
        # a setting sun standing in one back alcove, in place of its lamps: arch = index into
        # room.back_arches, None = no sun
        "sunset": {"arch": None, "radius": 1.7, "height": 2.3, "slits": 5,
                   "strength": 1.6, "power": 600.0,    # how bright the disc looks; the light it throws (W)
                   "top": [1.0, 0.72, 0.25], "bottom": [1.0, 0.08, 0.42],
                   # [overhead, horizon] colours of a dusk sky filling the alcove behind the sun; None = its tile
                   "sky": None},
    },
    "nature": {
        # an opening in the ceiling with sun falling through a swaying leaf canopy above it
        "skylight": {
            "enabled": False,
            "center": [3.0, 13.0],      # x, y of the opening's centre (m)
            "size": [3.5, 8.0],         # width (x) and depth (y) of the opening (m)
            "sun_strength": 40.0,       # sunlight irradiance; the room's own lights add up to ~13
            "sun_elevation": 48.0,      # degrees above the horizon
            "sun_azimuth": 270.0,       # 0 = behind the camera, 90 = right, 180 = beyond the far wall, 270 = left
            "sun_angle": 1.2,           # apparent sun diameter in degrees: larger = softer dapples
            "canopy": {"height": 2.0, "coverage": 0.4, "scale": 1.4, "sway": 0.12},
            # a haze filling only the sun's shaft, unlit by the room's lights (bounced light and the
            # sky still reach it, faintly), so the shaft stands out of the room's own glow; 0 = none.
            # Strongest looking toward the sun: put it beyond the far wall (azimuth ~180).
            "beams": {"density": 0.0, "anisotropy": 0.65},
        },
        # potted plants grown from the seed: [x, y, height] per spot, kinds used in turn
        "plants": {
            "enabled": False,
            "spots": [[7.1, 9.5, 2.3], [7.1, 15.5, 2.7], [-1.2, 20.8, 1.9], [3.6, 20.8, 1.0]],
            "kinds": ["palm", "palm", "palm", "fern"],   # palm | fern
            "pot_radius": 0.32,
            "sway": 0.025,              # radians of slow sway (0 = still)
            "sway_period": 9.0,         # seconds, rounded to whole cycles per loop
        },
        # branching columns that hold the ceiling up like trees (after the Sagrada Familia nave)
        "tree_columns": {
            "enabled": False,
            "spots": [[7.25, 12.5], [7.25, 19.0]],   # between the default palms on the right walkway
            "trunk_radius": 0.22,
            "split": 0.5,               # where the trunk branches, as a share of the room height
            "branches": 4,              # limbs from the trunk; each forks once more toward the ceiling
            "spread": 1.5,              # how far the branch tips reach from the trunk (m)
        },
        # water lilies drifting in loose clusters on the pool
        "lily_pads": {
            "enabled": False,
            "count": 22,
            "clusters": 3,
            "size": [0.25, 0.55],       # pad radius range (m)
            "flowers": 0.25,            # share of pads with a flower
            "bob": 0.003,               # metres of slow rise and fall (0 = still)
            "glow": 0.0,                # > 0: the flowers are lit from the heart, like floating lanterns
        },
    },
    "atmosphere": {
        "haze_density": 0.0022,      # 0 disables the volume (much faster)
        "haze_anisotropy": 0.35,
        "dust_count": 220,
        "dust_size": [0.002, 0.006],
        "dust_strength": [1.0, 3.0],
        "dust_speed": 0.06,
        # warm-pool mist lying on the water, thinning to nothing at ``height`` metres; 0 = none
        # spread: how far (m) it creeps over the floor around the pool
        "steam": {"density": 0.0, "height": 0.7, "scale": 0.7, "drift": 0.5, "spread": 0.0},
    },
    "camera": {
        "location": [-0.5, -1.02, 1.05],
        "target": [-0.4, 12.0, 1.6],
        "lens": 26.0,
        "dof": False,               # the reference is sharp front to back
        "fstop": 5.6,
        "focus_on": "computer",       # computer | target | <distance in m>
        "drift": {                      # slow "floating" camera
            "amplitude": [0.04, 0.025, 0.012],
            "period": [26.0, 17.0, 11.0],
            "target_amplitude": [0.13, 0.08, 0.05],
            "target_period": [31.0, 19.0, 13.0],
        },
        # one slow swing per loop: the camera slides sideways while its target pans with it, so the
        # nearby CRT stays put and the pier, arches and pool slide past behind it
        "sweep": {"amplitude": [0.22, 0.10, 0.02], "target_amplitude": [-1.6, 0.0, 0.15], "cycles": 1},
    },
    "audio": {
        "enabled": True,
        "sample_rate": 48000,
        "tempo_slow": 0.975,          # the source audio is ~2.5% "slowed"
        "chords": [                   # one pass per loop: each chord lasts loop / len(chords)
            ["G2", "D3", "F#3", "B3", "A4", "D5"],
            ["E2", "B2", "G3", "D4", "F#4", "B4"],
            ["C3", "G3", "B3", "E4", "F#4", "D5"],
            ["D2", "A2", "E3", "F#3", "C4", "G4"],
        ],
        "reverb_seconds": 4.8,
        "reverb_mix": 0.45,
        "wow_depth": 0.0025,
        # Each layer renders into a stem. Add your own with wavegen.audio.layers.register.
        "layers": [
            {"type": "room_tone", "stem": "room", "level": 0.10, "hiss": 0.12},
            {"type": "water", "stem": "room", "level": 0.16},
            {"type": "drips", "stem": "room", "level": 0.10, "per_minute": 8},
            {"type": "crt_hum", "stem": "crt", "level": 0.03, "hum_hz": 60, "whine_hz": 15734},
            {"type": "bells", "stem": "bells", "level": 0.15, "density": 0.55},
            {"type": "pad", "stem": "pad", "level": 0.55},
        ],
    },
    # outdoor courtyard ("kind": "plaza"); metres, ground at z=0, the camera looks roughly +Y
    "plaza": {
        "ground": {
            "size": [90.0, 140.0],
            "slab": 1.2, "joint": 0.018,
            "color": [0.16, 0.17, 0.18], "joint_color": [0.04, 0.045, 0.05], "jitter": 0.04,
            "puddles": 0.5,            # share of the ground under standing water, 0..1
            "puddle_scale": 0.12,      # puddle noise frequency (1/m)
            "roughness": 0.32,         # wet stone outside the puddles
            "ripple_scale": 35.0, "ripple_strength": 0.12, "ripple_cycles": 12,
            "ripple_depth": 0.01,      # how far (m) the ripples bump the water: deeper bends reflections more
            "aggregate": 0.0,          # fine stone speckle in the slabs, 0..1
        },
        "facade": {
            "start": [17.0, 0.0], "end": [-1.0, 90.0],   # the face toward the plaza, left to right as seen
            "height": 22.0, "depth": 3.0,
            "relief": 0.7,             # piers and floor beams stand this far proud of the windows (0 = flat)
            "ground_floor": 4.2, "floor_height": 3.6, "bay": 3.2,
            "window": [0.62, 0.5],     # share of a bay (wide, tall) that is glass
            "lit": 0.3,                # share of upper windows lit from inside
            "color": [0.2, 0.22, 0.23],
            "glass": [0.02, 0.025, 0.03],
            "window_light": [1.0, 0.5, 0.2], "window_strength": 5.0,
            "lobby_light": [1.0, 0.55, 0.28], "lobby_strength": 3.0,
            "lobby_depth": 0.0,        # lamps pool light down the lobby walls instead of one even glow, 0..1
            "streaks": 0.0,            # dark rain staining running down the concrete, 0..1
            "grain": 0.0,              # fine pores and aggregate in the concrete, colour and bump, 0..1
            "interior": 0.0,           # lit windows vary inside: brighter toward the ceiling, uneven, 0..1
        },
        "cantilever": {
            "enabled": True,
            "min": [-24.0, 4.0, 4.6], "max": [-3.5, 21.0, 18.0],
            "lobby_inset": 2.5,        # the glass lobby sits this far in under the block
            "lobby_overhang": 0.0,     # and this much further back from the block's front edge only
            "lamp_power": 400.0, "lamp_color": [1.0, 0.75, 0.45],
            # a line of light along the block's lower edges (strength 0 = none), mirrored in the wet slabs
            "strip": {"strength": 0.0, "color": [1.0, 0.2, 0.55], "power": 60.0},
            "shade": 1.0,              # the block's concrete is the facade colour times this (under 1 = darker)
        },
        "far_blocks": [[-34.0, 95.0, 14.0, 12.0, 34.0], [-14.0, 110.0, 16.0, 10.0, 26.0]],  # x, y, w, d, h
        "trees": [[8.5, 32.0, 6.0], [-4.5, 46.0, 5.0], [10.0, 58.0, 5.5]],                   # x, y, height
        # the poolrooms' CRT in one office window (bay along the face, storey from the ground): it
        # sits on the floor beam under that window, screen out, yaw degrees off square
        "crt_window": {"enabled": False, "bay": 5, "floor": 2, "yaw": 20.0, "scale": 1.0},
        "crown_detail": 0,             # 0 = a few faceted leaf clumps; 1-2 = more, finer, smooth-shaded
        "planter": {"size": [3.2, 3.2, 0.55], "uplight": 120.0},
        "bollards": [[4.0, 20.0], [6.5, 30.0], [3.0, 40.0], [-8.0, 22.0], [-2.0, 30.0], [1.0, 52.0]],
        "bollard": {"height": 0.9, "radius": 0.11, "power": 25.0, "color": [0.85, 0.92, 1.0]},
        "rain": {
            "layers": [3.0, 6.0, 12.0],  # distance in front of the camera
            "columns": 90.0,             # streak columns across a layer
            "length": 0.18, "width": 0.06, "strength": 0.35, "cycles": 30,
            "color": [0.75, 0.82, 0.9],
        },
    },
    "post": {
        "grade": True,
        "halation": 0.22,
        "diffusion": 0.0,             # 0..1 mist-filter softness: mixes in a wide blur of the whole frame
        "grain": 5,
        "vignette": 0.30,
        "chroma_shift": 2,
        # left-side tint, strength 0 = off; peak > 0 moves the strongest tint in from the edge, where it is `edge`
        "pink_wash": {"strength": 0.0, "color": [1.0, 0.80, 0.92], "extent": 0.45, "peak": 0.0, "edge": 0.0},
        "crt_on_tv": False,           # re-photograph look (moire/scan + bezel)
        "crf": 16,
        "bit_depth": 8,               # 8 | 10: 10 keeps smooth skies and wet reflections free of banding
    },
}


def deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


LIBRARY_KEYS = ("extends", "description", "tags")
KINDS = ("poolroom", "plaza")
# counts of repeats per loop that a shader multiplies straight into its pattern: a fraction leaves a seam
WHOLE_CYCLES = ("plaza.ground.ripple_cycles", "plaza.rain.cycles")


def library_dirs() -> list[Path]:
    """Where presets are looked up: the folders in ``WAVEGEN_PRESET_PATH`` (your own
    library, searched first), then the bundled presets."""
    extra = [Path(p).expanduser() for p in os.environ.get("WAVEGEN_PRESET_PATH", "").split(os.pathsep) if p]
    return extra + [PRESET_DIR]


def list_presets() -> list[str]:
    names: list[str] = []
    for d in library_dirs():
        names += [p.stem for p in d.glob("*.json") if p.stem not in names]
    return sorted(names)


def find_preset(ref: str, near: Path | None = None) -> Path:
    """Path of preset ``ref``: a path as given, else ``<ref>.json`` beside the preset that
    asked for it (``near``), else in your library folders, else a bundled preset."""
    path = Path(ref)
    if path.suffix == ".json" and path.exists():
        return path
    for d in ([Path(near)] if near else []) + library_dirs():
        cand = d / (ref if ref.endswith(".json") else f"{ref}.json")
        if cand.exists():
            return cand
    if path.exists():
        return path
    raise FileNotFoundError(f"preset '{ref}' not found (have: {', '.join(list_presets())})")


def diff_config(cfg: dict, base: dict) -> dict:
    """The smallest override that turns ``base`` into ``cfg``: nested keys whose values
    differ (lists and non-dict values are compared and kept whole)."""
    out = {}
    for k, v in cfg.items():
        if k not in base:
            out[k] = copy.deepcopy(v)
        elif isinstance(v, dict) and isinstance(base[k], dict):
            sub = diff_config(v, base[k])
            if sub:
                out[k] = sub
        elif v != base[k]:
            out[k] = copy.deepcopy(v)
    return out


def _read(path: Path) -> dict:
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        raise ValueError(f"preset {path} must be a JSON object")
    return data


def _chain(ref: str, near: Path | None = None) -> list[tuple[Path, dict]]:
    """``[(path, body), ...]`` from the named preset back to its root ancestor."""
    out: list[tuple[Path, dict]] = []
    seen: list[str] = []
    child = None
    while ref is not None:
        try:
            path = find_preset(ref, near)
        except FileNotFoundError:
            if child is None:
                raise
            raise FileNotFoundError(f"preset '{child.stem}' extends '{ref}', which was not found "
                                    f"(have: {', '.join(list_presets())})") from None
        key = str(path.resolve())
        if key in seen:
            names = [p.stem for p, _ in out] + [path.stem]
            raise ValueError(f"presets extend each other in a loop: {' -> '.join(names)}")
        seen.append(key)
        body = _read(path)
        out.append((path, body))
        child, near, ref = path, path.parent, body.get("extends")
    return out


def unknown_keys(over: dict, base: dict, path: str = "") -> list[str]:
    """Dotted keys in ``over`` that ``base`` does not define (library notes excepted)."""
    bad = []
    for k, v in over.items():
        p = f"{path}{k}"
        if str(k).startswith("_") or (not path and k in LIBRARY_KEYS):
            continue
        if k not in base:
            bad.append(p)
        elif isinstance(v, dict) and isinstance(base[k], dict):
            bad += unknown_keys(v, base[k], p + ".")
    return bad


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def wrong_types(cfg: dict, base: dict, path: str = "") -> list[str]:
    """Dotted keys whose default in ``base`` is a number but whose value in ``cfg`` is not
    (null, a word, a bool), and sections replaced by something that is not an object.
    Defaults of None, strings, bools and lists are free-form."""
    bad = []
    for k, d in base.items():
        if k not in cfg:
            continue
        v, p = cfg[k], f"{path}{k}"
        if isinstance(d, dict) and isinstance(v, dict):
            bad += wrong_types(v, d, p + ".")
        elif isinstance(d, dict):
            bad.append(f"{p}={json.dumps(v)}")
        elif _is_number(d) and not _is_number(v):
            bad.append(f"{p}={json.dumps(v)}")
    return bad


def _strip_notes(node):
    if isinstance(node, dict):
        return {k: _strip_notes(v) for k, v in node.items() if not str(k).startswith("_")}
    return node


def lineage(preset: str) -> list[str]:
    """Names from ``preset`` back to its root ancestor, e.g. ``["dusk", "poolrooms"]``."""
    return [p.stem for p, _ in _chain(preset)]


def preset_info(preset: str) -> dict:
    """The library notes of one preset (not its parents')."""
    path, body = _chain(preset)[0]
    return {"name": body.get("name", path.stem), "extends": body.get("extends"),
            "description": body.get("description", ""), "tags": list(body.get("tags", [])), "path": str(path)}


def load(preset: str | None = None, overrides: list[str] | None = None) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    if preset:
        chain = _chain(preset)
        for path, body in chain:
            bad = unknown_keys(body, DEFAULTS)
            if bad:
                raise ValueError(f"preset '{path.stem}' sets keys the config does not have: {', '.join(bad)}")
        for path, body in reversed(chain):          # root ancestor first, the named preset last
            over = {k: v for k, v in _strip_notes(body).items() if k not in LIBRARY_KEYS}
            cfg = deep_merge(cfg, over)
        leaf_path, leaf = chain[0]
        cfg["name"] = leaf.get("name", leaf_path.stem)
    for item in overrides or []:
        set_dotted(cfg, item)
    if cfg.get("kind") not in KINDS:
        raise ValueError(f"unknown scene kind {cfg.get('kind')!r} (have: {', '.join(KINDS)})")
    bad = wrong_types(cfg, DEFAULTS)
    if bad:
        raise ValueError(f"these settings need a number (a section, an object): {', '.join(bad)}")
    for key in WHOLE_CYCLES:
        v = cfg
        for part in key.split("."):
            v = v[part]
        if float(v) != int(v):
            raise ValueError(f"{key}={v} must be a whole number: the loop has to end where it began")
    return cfg


def set_dotted(cfg: dict, assignment: str) -> None:
    """Apply ``a.b.c=value``; value is parsed as JSON when possible."""
    key, _, raw = assignment.partition("=")
    if not _:
        raise ValueError(f"override must look like key=value, got {assignment!r}")
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        value = raw
    node = cfg
    parts = key.split(".")
    for p in parts[:-1]:
        node = node[int(p)] if isinstance(node, list) else node.setdefault(p, {})
    if isinstance(node, list):
        node[int(parts[-1])] = value
    else:
        node[parts[-1]] = value


def min_wall_for(widths: list[float], pier: float = 0.6) -> float:
    """Shortest wall that fits openings of ``widths`` with ``pier`` between/around them."""
    return sum(widths) + pier * (len(widths) + 1)


def _fit(widths: list[float], wall: float, pier: float = 0.6, margin: float = 0.05) -> list[float]:
    """Drop arches, then shrink the rest proportionally, until they fit ``wall`` with full
    piers. A wall too short for one opening between two piers gets none (``[]``)."""
    widths = list(widths)
    while len(widths) > 1 and sum(widths) * 0.6 + pier * (len(widths) + 1) > wall:
        widths.pop(0 if len(widths) % 2 == 0 else -1)  # keep the wide centre arch
    room = wall - pier * (len(widths) + 1) - margin
    if room <= 0.1:
        # one opening at most; none if even a 0.1 m opening can't sit between two full piers
        w = round(wall - 2 * pier - margin, 2)
        return [w] if w >= 0.1 else []
    if sum(widths) > room:
        k = room / sum(widths)
        widths = [round(w * k - 0.005, 2) for w in widths]
    return widths


def _jitter(rng: random.Random, color, amount):
    return [min(1.0, max(0.0, c + rng.uniform(-amount, amount))) for c in color]


def mutate(cfg: dict, seed: int, strength: float = 1.0) -> dict:
    """Make a 'parallel version' of a scene: same language, new layout/colors.

    Deterministic for a given seed, so a good variant can be re-rendered. ``strength``
    scales the continuous changes (sizes, colours, camera); the layout choices (arch
    count, pool position, lens) are redrawn at any strength above zero, and zero
    returns the scene unchanged apart from its seed and name.
    """
    rng = random.Random(seed)
    c = copy.deepcopy(cfg)
    c["seed"] = seed
    c["name"] = f"{cfg['name']}-v{seed}"
    s = strength
    if s <= 0:
        return c
    room = c["room"]
    room["width"] *= 1 + rng.uniform(-0.15, 0.2) * s
    room["depth"] *= 1 + rng.uniform(-0.15, 0.25) * s
    room["height"] *= 1 + rng.uniform(-0.1, 0.2) * s
    room["spring_height"] = min(room["height"] - 2.0, room["spring_height"] * (1 + rng.uniform(-0.1, 0.15) * s))
    n_back = rng.choice([3, 3, 4, 5])
    widths = [round(rng.uniform(2.0, 3.0), 2) for _ in range(n_back)]
    widths[n_back // 2] = round(rng.uniform(3.4, 4.6), 2)
    room["back_arches"] = _fit(widths, room["width"])
    if room.get("nested_arch"):                 # keep the nested arch in the wide opening of the new layout
        room["nested_arch"]["arch"] = room["back_arches"].index(max(room["back_arches"]))
    side = [round(rng.uniform(2.4, 3.6), 2) for _ in range(rng.choice([1, 1, 2]))]
    room["side_arches"] = _fit(side, room["depth"] - 6.0)
    room["column"] = rng.random() < 0.75
    pool = c["pool"]
    w = room["width"]
    pool["x"] = [round(-w * rng.uniform(0.12, 0.22), 2), round(w * rng.uniform(0.3, 0.42), 2)]
    pool["y"] = [round(rng.uniform(3.2, 4.4), 2), round(room["depth"] * rng.uniform(0.6, 0.72), 2)]
    pal = c["palette"]
    for k in ("plaster", "ceiling", "pool_tile", "water", "world", "cool_light"):
        pal[k] = _jitter(rng, pal[k], 0.06 * s)
    pal["warm_light"] = _jitter(rng, pal["warm_light"], 0.05 * s)
    pal["accent_light"] = _jitter(rng, pal["accent_light"], 0.12 * s)
    c["lights"]["cove_power"] *= rng.uniform(0.8, 1.25)
    c["lights"]["alcove_power"] *= rng.uniform(0.8, 1.3)
    cam = c["camera"]
    cam["location"] = [cam["location"][0] + rng.uniform(-0.4, 0.4) * s,
                       cam["location"][1] + rng.uniform(-0.3, 0.3) * s,
                       cam["location"][2] + rng.uniform(-0.1, 0.2) * s]
    cam["lens"] = rng.choice([22.0, 24.0, 24.0, 28.0])
    c["computer"]["rotation_z"] = rng.uniform(18, 36)
    c["audio"]["chords"] = rng.sample(cfg["audio"]["chords"], len(cfg["audio"]["chords"]))
    if c.get("kind") == "plaza":
        _mutate_plaza(c, rng, s)
    layout.refit_sunset(cfg, c)                 # the sun moves to the widest arch and shrinks to fit it
    layout.refit_poolside(cfg, c)               # a computer staged beyond the pool's near edge stays staged
    layout.refit_colonnade(cfg, c)              # columns, pool and roof opening stay in line
    layout.refit_nature(cfg, c)                 # plants follow the new walls and pool
    return c


def _mutate_plaza(c: dict, rng: random.Random, s: float) -> None:
    """The plaza's own layout: facade rhythm and lit windows, the cantilever's footprint,
    where the trees stand, how wet the ground is."""
    pz = c["plaza"]
    fac = pz["facade"]
    fac["bay"] = round(fac["bay"] * (1 + rng.uniform(-0.2, 0.25) * s), 3)
    fac["floor_height"] = round(fac["floor_height"] * (1 + rng.uniform(-0.1, 0.12) * s), 3)
    fac["lit"] = round(min(0.9, max(0.05, fac["lit"] + rng.uniform(-0.15, 0.2) * s)), 3)
    fac["window_light"] = _jitter(rng, fac["window_light"], 0.06 * s)
    fac["lobby_light"] = _jitter(rng, fac["lobby_light"], 0.05 * s)
    cant = pz["cantilever"]
    lo, hi = list(cant["min"]), list(cant["max"])
    inset = cant["lobby_inset"]
    for i in (0, 1):                            # slide and stretch the footprint in plan
        size = hi[i] - lo[i]
        # the lobby is inset on one side in x, both in y, and set back further at the front
        least = max(2.0, inset * (i + 1) + cant["lobby_overhang"] * i + 1.0)
        shift = rng.uniform(-0.15, 0.15) * size * s
        grow = size * rng.uniform(-0.15, 0.2) * s
        lo[i], hi[i] = round(lo[i] + shift, 2), round(lo[i] + shift + max(least, size + grow), 2)
    hi[2] = round(max(lo[2] + 4.0, hi[2] * (1 + rng.uniform(-0.15, 0.15) * s)), 2)
    cant["min"], cant["max"] = lo, hi
    pz["trees"] = [[round(x + rng.uniform(-2.5, 2.5) * s, 2), round(y + rng.uniform(-4, 4) * s, 2),
                    round(h * (1 + rng.uniform(-0.2, 0.2) * s), 2)] for x, y, h in pz["trees"]]
    g = pz["ground"]
    g["puddles"] = round(min(0.9, max(0.1, g["puddles"] + rng.uniform(-0.15, 0.15) * s)), 3)
