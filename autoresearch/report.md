# Autoresearch report: poolrooms, 2026-11-18

## Result

- Baseline: 0.8468, confirmed within 0.001 of the logged 0.8470.
- Best: 0.8468. Nothing was kept. All 16 iterations were discarded.
- The plateau rule (stop after 8 discards in a row) was reached at iteration 8. The run continued on purpose to iteration 16 so that each remaining area got a brief try before the report.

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

# Round 2: architecture, 2026-11-29

## Result

- **The palette metric is steadier.** It now averages 8 k-means seeds; with one seed it swung by ±0.016 (std).
- Re-baselined under the new metric, the unchanged preset scores **0.8410**.
- **Best: 0.8479 (+0.0069)**, from one keep: tiled lower walls and pier (`room.wall_wainscot` 1.8 m).
- The loop stopped under the plateau rule: 12 discards in a row (iterations 22–33).

| component | re-baseline | best | Δ |
|---|---|---|---|
| palette | 0.8199 | 0.8319 | +0.0120 |
| histogram | 0.6747 | 0.6777 | +0.0030 |
| layout | 0.8074 | 0.8085 | +0.0011 |
| detail | 0.9622 | 0.9821 | +0.0199 |
| brightness | 0.9826 | 0.9847 | +0.0021 |
| contrast | 0.9704 | 0.9690 | -0.0014 |

## What was tried, in the order the Round 1 report proposed

1. **Tiled lower walls and pier (kept).**
   - 1.8 m is best. 1.0, 1.4 and 2.4 m scored lower, and fully tiled walls lost 0.012 because the histogram fell to 0.61.
   - The tile supplies the cool white-in-shade colour the references have. Palette and detail took most of the gain.
   - Dusk and night inherit it; the themed rooms pin plaster.
2. **A cove that leaves the side wall in shade (discarded).**
   - `lights.cove_spread` narrows the cove's beam. Every narrowing lost a lot: 160° −0.038, 120° −0.098, 80° −0.158.
   - Adding power didn't help: 120° with 6200 W was −0.091.
   - The cove is recessed in the ceiling tray, so a narrowed beam stops reaching the walls, and the layout correlation collapses (0.81 → 0.56–0.72). The side wall needs to be shaded some other way.
   - The `cove_spread` key is still in the code from this checkpoint, at its default of 180°. It can be removed if no one wants it as a lever.
3. **Ceiling fixture (discarded; code not kept).**
   - At the house camera, the top of the tray is above the frame, so the disc is never seen.
   - Its glow works as a central cool fill. At 400 W it gave +0.0012, under the min delta. Stronger glows raise layout (to 0.832) but over-brighten the room, and they soften the tile detail.
   - Trading some cove power or exposure for the glow didn't reach the bar either.

## Findings

- **The side-wall brightness is still the main layout gap.** A global light can't fix it. It needs a local change: shade or less bounce on that wall, for example a darker or rougher plaster above the wainscot on the right wall only, or a light blocker inside the tray on that side.
- **The fixture would matter at a camera that sees the ceiling.** If a future framing tilts up, as the reference does, the fixture is worth retrying there.
- **Next round:** try local shading of the right wall, and the coffered ceiling with the camera tilt as one change, since the coffers only matter if they're in frame.
