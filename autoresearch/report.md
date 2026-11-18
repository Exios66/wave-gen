# Autoresearch report: poolrooms, 2026-11-18

## Result

- Baseline: 0.8468, confirmed within 0.001 of the logged 0.8470.
- Best: 0.8468. Nothing was kept. All 16 iterations were discarded.
- The loop stopped under the plateau rule. The rule stops after 8 discards in a row; this run reached 16 because several areas were each tried briefly.

| component | baseline | weight |
|---|---|---|
| palette | 0.8432 | 0.25 |
| histogram | 0.6738 | 0.20 |
| layout | 0.8074 | 0.20 |
| detail | 0.9626 | 0.15 |
| brightness | 0.9826 | 0.10 |
| contrast | 0.9704 | 0.10 |

Brightness and contrast are nearly matched, so tone is no longer where the gap is. The gap is in histogram (0.67), layout (0.81) and palette (0.84).

## What was tried

Iterations are numbered as in `autoresearch.jsonl`. Deltas are measured against the baseline.

| area | change | Δ |
|---|---|---|
| tone | `render.exposure` -2.1 / -2.0 / -2.3 | +0.0007 / -0.015 / -0.018 |
| tone | `render.look` Base / High Contrast | -0.035 / -0.028 |
| grade | `post.pink_wash.strength` 0.7 / 1.3 | -0.0075 / 0.0000 (the wash saturates at 1.0) |
| grade | `post.vignette` 0.45; 0.4 with exposure -2.05 | -0.035; -0.0074 |
| colour | `palette.plaster` lighter | -0.0066 |
| colour | `palette.floor_tile` darker | -0.0099 |
| colour | `palette.water` greener | +0.0001 |
| light | `lights.alcove_power` 540 | -0.0063 |
| light | `lights.cove_power` 3800 | -0.024 |
| light | `lights.alcove_fill` 300; with exposure -2.25 | +0.0002; -0.0012 |

The current preset is a local optimum for every global lever: exposure -2.2, the Medium High Contrast look, pink wash 1.0, vignette 0.3, cove 4400. None of these values needs porting to the other presets: they are already the house values.

## Two findings that matter more than any single value

1. **The palette component is noisy at this scale.** It is a k-means top-5 colour match. Changes that barely alter the picture move it by ±0.03, ten times the 0.003 minimum delta. For example, `alcove_fill` 300 gave +0.007 on palette, then lost it again with a 0.05 exposure tweak.

   At this point, single-lever moves trade palette noise against real gains elsewhere. Before Round 2, make palette steadier:
   - Average the palette over k-means seeds, or
   - compare soft colour histograms in Lab rather than five hard clusters.

   Either way it is an eval change, which is outside this round's frozen files. The owner decides.

2. **The plateau is architectural, not parametric.** Below are the colour clusters and the 8x5 luma grid, render against `v50`. Each gap traces to geometry or lighting layout, not to a colour value:
   - **The references' largest colour, `#78839f`, is missing.** It is a lavender blue-grey covering 30% of the frame: the white tile and pier in cool shade. The render has nothing like it, because its walls are smooth plaster and its brightest surfaces are pinkish (`#97878e`, 19%). A colour change can't add a surface that isn't there. Tiled lower walls would add it.
   - **The render's right wall and bottom-right floor are too bright.** In the bottom row's right half they read 0.58–0.64 luma against the references' 0.48–0.57, about 0.07–0.10 brighter. Meanwhile the alcove band in the second row is dimmer: 0.57–0.59 against 0.63–0.67. The references light the alcoves strongly and leave the side wall in shade. Our cove light washes the whole room evenly. Lowering the cove darkens everything (iteration 14), and the vignette darkens the wrong places (iterations 9–10). This needs light placement: a cove that skips the right wall, or alcove lights that throw more light out of the arches.
   - **Haze and ceiling.** The references have a coffered ceiling with a round fixture and a soft cyan glow under it. That accounts for part of the top-row difference.

## Recommended next steps (Round 2)

1. **Unfreeze `wavegen/scene/materials.py` and `architecture.py`, and add the full test suite as a guard, as the instructions plan.** Then try, in order:
   1. tiled lower walls and pier (adds the missing blue-grey cluster);
   2. a cove that leaves the right side wall in shade, or less bounce on that wall (layout and histogram);
   3. a ceiling fixture.
2. **Make the palette metric steadier first** (see finding 1), so the min delta means something.
3. **Re-baseline after each architectural change,** since the parametric optimum moves with the geometry.
