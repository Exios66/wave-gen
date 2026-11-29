# Autoresearch dashboard: poolrooms

Baseline 0.8468 (confirmed 2026-11-18). Best 0.8468. Kept: 0 of 16. Stopped by the plateau rule (8 discards in a row overall; reached 16).

Baseline components: palette 0.8432, histogram 0.6738, layout 0.8074, detail 0.9626, brightness 0.9826, contrast 0.9704.

| # | status | score | Δ vs best | change |
|---|---|---|---|---|
| 1 | discard | 0.8475 | +0.0007 | render.exposure -2.2 -> -2.1 (+0.0007, below min delta) |
| 2 | discard | 0.8316 | -0.0152 | render.exposure -2.0 (-0.015: brightness and histogram fall) |
| 3 | discard | 0.8293 | -0.0175 | render.exposure -2.3 (-0.018); exposure -2.2 is the optimum |
| 4 | discard | 0.8119 | -0.0349 | render.look AgX Base Contrast (-0.035: contrast and detail collapse) |
| 5 | discard | 0.8192 | -0.0276 | render.look AgX High Contrast (-0.028); Medium High stays |
| 6 | discard | 0.8402 | -0.0066 | palette.plaster lighter [0.46,0.84,0.92] (-0.0066) |
| 7 | discard | 0.8393 | -0.0075 | post.pink_wash.strength 1.0 -> 0.7 (-0.0075: palette and layout fall) |
| 8 | discard | 0.8468 | +0.0000 | post.pink_wash.strength 1.3 (no change: the wash saturates at 1.0) |
| 9 | discard | 0.8114 | -0.0354 | post.vignette 0.3 -> 0.45 (-0.035: layout +0.04 but brightness -0.17) |
| 10 | discard | 0.8394 | -0.0074 | post.vignette 0.4 + exposure -2.05 (-0.0074: palette and detail fall) |
| 11 | discard | 0.8369 | -0.0099 | palette.floor_tile darker [0.52,0.55,0.86] (-0.0099) |
| 12 | discard | 0.8469 | +0.0001 | palette.water greener (+0.0001) |
| 13 | discard | 0.8405 | -0.0063 | lights.alcove_power 420 -> 540 (-0.0063: palette falls) |
| 14 | discard | 0.8233 | -0.0235 | lights.cove_power 4400 -> 3800 (-0.024: everything darkens) |
| 15 | discard | 0.8470 | +0.0002 | lights.alcove_fill 220 -> 300 (+0.0002: palette/layout up, brightness down) |
| 16 | discard | 0.8456 | -0.0012 | lights.alcove_fill 300 + exposure -2.25 (-0.0012: palette falls back) |

## Round 2

Palette is now averaged over 8 k-means seeds. Under it, the same preset re-baselines at **0.8410** (palette 0.8199, histogram 0.6747, layout 0.8074, detail 0.9622, brightness 0.9826, contrast 0.9704). Δ is measured against 0.8410.

| # | status | score | Δ vs best | change |
|---|---|---|---|---|
| 17 | discard | 0.8475 | +0.0065 | room.wall_wainscot 1.4 (superseded by 1.8) |
| 18 | discard | 0.8466 | +0.0056 | room.wall_wainscot 2.4 |
| 19 | discard | 0.8286 | -0.0124 | room.wall_wainscot 9, fully tiled walls (histogram falls to 0.61) |
| 20 | discard | 0.8451 | +0.0041 | room.wall_wainscot 1.0 |
| 21 | **keep** | 0.8479 | +0.0069 | room.wall_wainscot 1.8: tiled lower walls and pier (palette +0.012, detail +0.020) |
| 22 | discard | 0.7502 | -0.0977 | lights.cove_spread 120: the recessed tray blocks a narrowed cove and the whole room darkens |
| 23 | discard | 0.6897 | -0.1582 | lights.cove_spread 80: darker still |
| 24 | discard | 0.8103 | -0.0376 | lights.cove_spread 160 (layout 0.72): any narrowing takes the cove off the walls |
| 25 | discard | 0.7573 | -0.0906 | lights.cove_spread 120 + cove_power 6200: more power cannot restore the layout |

| 26 | discard | 0.8464 | -0.0015 | ceiling fixture disc only: the tray top is above the frame, so the disc is never seen |
| 27 | discard | 0.8491 | +0.0012 | fixture + glow 400 W (below min delta; detail -0.019) |
| 28 | discard | 0.8422 | -0.0057 | fixture + glow 900 W (layout 0.825, but too bright) |
| 29 | discard | 0.8179 | -0.0300 | fixture + glow 1600 W |
| 30 | discard | 0.8404 | -0.0075 | glow 900 W + cove_power 3700 |
| 31 | discard | 0.8345 | -0.0134 | glow 1600 W + cove_power 3000 |
| 32 | discard | 0.8469 | -0.0010 | glow 900 W + exposure -2.26 |
| 33 | discard | 0.8470 | -0.0009 | glow 900 W + exposure -2.32 |

Stopped by the plateau rule: 12 discards in a row (22–33). Round 2 result: **0.8410 → 0.8479 (+0.0069)**, from the tiled wainscot. The ceiling-fixture code was not kept, since the fixture is out of frame at the house camera.
