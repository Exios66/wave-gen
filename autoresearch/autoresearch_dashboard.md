# Autoresearch dashboard: poolrooms

Generated from the JSONL log by `autoresearch/dashboard.py`; do not edit by hand.

- Bar to beat (unrecorded): 0.8479
- Best kept: 0.8479
- Iterations: 32 discard, 1 keep


### Re-baselined at 0.8468 (unrecorded)
2026-11-18: confirmed 0.8468 (within 0.001 of 0.8470). The first render was a cold start (53 s); warm renders take ~22 s, so the 24 s baseline and its 36 s guard stand

| iter | status | score | delta | device | change |
|---|---|---|---|---|---|
| 1 | discard | 0.8475 | +0.0007 | unrecorded | render.exposure -2.2 -> -2.1 (+0.0007, below min delta) |
| 2 | discard | 0.8316 | -0.0152 | unrecorded | render.exposure -2.0 (-0.015: brightness and histogram fall) |
| 3 | discard | 0.8293 | -0.0175 | unrecorded | render.exposure -2.3 (-0.018); exposure -2.2 is the optimum |
| 4 | discard | 0.8119 | -0.0349 | unrecorded | render.look AgX Base Contrast (-0.035: contrast and detail collapse) |
| 5 | discard | 0.8192 | -0.0276 | unrecorded | render.look AgX High Contrast (-0.028); Medium High stays |
| 6 | discard | 0.8402 | -0.0066 | unrecorded | palette.plaster lighter [0.46,0.84,0.92] (-0.0066) |
| 7 | discard | 0.8393 | -0.0075 | unrecorded | post.pink_wash.strength 1.0 -> 0.7 (-0.0075: palette and layout fall) |
| 8 | discard | 0.8468 | +0.0000 | unrecorded | post.pink_wash.strength 1.3 (no change: the wash saturates at 1.0) |
| 9 | discard | 0.8114 | -0.0354 | unrecorded | post.vignette 0.3 -> 0.45 (-0.035: layout +0.04 but brightness -0.17) |
| 10 | discard | 0.8394 | -0.0074 | unrecorded | post.vignette 0.4 + exposure -2.05 (-0.0074: palette and detail fall) |
| 11 | discard | 0.8369 | -0.0099 | unrecorded | palette.floor_tile darker [0.52,0.55,0.86] (-0.0099) |
| 12 | discard | 0.8469 | +0.0001 | unrecorded | palette.water greener (+0.0001) |
| 13 | discard | 0.8405 | -0.0063 | unrecorded | lights.alcove_power 420 -> 540 (-0.0063: palette falls) |
| 14 | discard | 0.8233 | -0.0235 | unrecorded | lights.cove_power 4400 -> 3800 (-0.024: everything darkens) |
| 15 | discard | 0.8470 | +0.0002 | unrecorded | lights.alcove_fill 220 -> 300 (+0.0002: palette/layout up, brightness down) |
| 16 | discard | 0.8456 | -0.0012 | unrecorded | lights.alcove_fill 300 + exposure -2.25 (-0.0012: palette falls back) |

### Re-baselined at 0.8410 (unrecorded), round 2
palette now averaged over 8 k-means seeds (3986e68); same preset scored 0.8468 under the single-seed metric

| iter | status | score | delta | device | change |
|---|---|---|---|---|---|
| 17 | discard | 0.8475 | +0.0065 | unrecorded | room.wall_wainscot 1.4 (+0.0065; superseded by 1.8) |
| 18 | discard | 0.8466 | +0.0056 | unrecorded | room.wall_wainscot 2.4 (+0.0056) |
| 19 | discard | 0.8286 | -0.0124 | unrecorded | room.wall_wainscot 9 = fully tiled walls (-0.012: histogram falls to 0.61) |
| 20 | discard | 0.8451 | +0.0041 | unrecorded | room.wall_wainscot 1.0 (+0.0041) |
| 21 | keep | 0.8479 | +0.0069 | unrecorded | room.wall_wainscot 1.8: tiled lower walls and pier (+0.0069: palette +0.012, detail +0.020) |
| 22 | discard | 0.7502 | -0.0977 | unrecorded | lights.cove_spread 120 (-0.098: the recessed tray blocks a narrowed cove, so the whole room darkens; layout 0.56, brightness 0.86) |
| 23 | discard | 0.6897 | -0.1582 | unrecorded | lights.cove_spread 80 (-0.158: darker still) |
| 24 | discard | 0.8103 | -0.0376 | unrecorded | lights.cove_spread 160 (-0.038: layout 0.72; any narrowing takes the cove off the walls) |
| 25 | discard | 0.7573 | -0.0906 | unrecorded | lights.cove_spread 120 + cove_power 6200 (-0.091: more power cannot restore the layout) |
| 26 | discard | 0.8464 | -0.0015 | unrecorded | room.ceiling_fixture radius 0.45, disc only (-0.0015: the tray top is above the frame, so the disc is never seen) |
| 27 | discard | 0.8491 | +0.0012 | unrecorded | room.ceiling_fixture radius 0.45 + glow 400 W (+0.0012, below min delta: histogram +0.015, layout +0.009, detail -0.019) |
| 28 | discard | 0.8422 | -0.0057 | unrecorded | room.ceiling_fixture radius 0.45 + glow 900 W (layout 0.825, but render luma 0.546 vs refs 0.53) |
| 29 | discard | 0.8179 | -0.0300 | unrecorded | room.ceiling_fixture radius 0.45 + glow 1600 W (too bright: brightness 0.88) |
| 30 | discard | 0.8404 | -0.0075 | unrecorded | room.ceiling_fixture radius 0.45 + glow 900 W + cove_power 3700 (palette falls) |
| 31 | discard | 0.8345 | -0.0134 | unrecorded | room.ceiling_fixture radius 0.45 + glow 1600 W + cove_power 3000 |
| 32 | discard | 0.8469 | -0.0010 | unrecorded | room.ceiling_fixture radius 0.45 + glow 900 W + exposure -2.26 |
| 33 | discard | 0.8470 | -0.0009 | unrecorded | room.ceiling_fixture radius 0.45 + glow 900 W + exposure -2.32 (brightness 0.99, detail still down) |
