# Moss Onsen Court: round 3 report

Target `moss_onsen_court` (kind `moodboard`), scored against four CC0 / public-domain Commons photos
of red maples over ponds, a moss lawn and moss-capped stone lanterns (`docs/ref/moss_onsen_court/`).
30 iterations on CPU (`DEVICE: AUTO`), editing only `wavegen/presets/moss_onsen_court.json`.

## Baseline vs best

| component (weight) | baseline | best (iter 27) |
|---|---|---|
| palette (0.35) | 0.4381 | 0.7615 |
| histogram (0.25) | 0.1354 | 0.4106 |
| layout (0) | 0.0758 | 0.1008 |
| detail (0.10) | 0.0000 | 0.0213 |
| brightness (0.15) | 0.0484 | 0.9052 |
| contrast (0.15) | 0.0251 | 0.7722 |
| **SCORE** | **0.1982** | **0.6229** |

Calm passed throughout (clipped ≤ 0.0003, crushed ≤ 0.0033). Render time fell from ~22 s to ~14 s
once the room haze came off.

## What helped (12 keeps, by delta)

1. `render.exposure` −0.6 → −1.2 → −1.8 → −2.3 → −2.55 → −2.68 → −2.58: +0.108, +0.112, +0.072,
   +0.024, +0.008, +0.005. The dusk family's pastel lift averaged luma 0.67 against the photos' 0.42.
2. `atmosphere.haze_density` 0.0015 → 0: +0.016 (contrast 0.61 → 0.76, faster render).
3. `render.look` Medium High → High → Very High Contrast: +0.017, +0.017.
4. `post.pink_wash.strength` 1.0 → 0.4 → 0: +0.007, +0.016.
5. `palette.plaster` warm grey → mossy stone `[0.52, 0.55, 0.44]`: +0.008.
6. `post.diffusion` 0.1 → 0: +0.006.
7. `palette.world` → pale grey-green `[0.82, 0.84, 0.80]`: +0.006.
8. `post.vignette` 0.3 → 0.12 with a matching exposure drop: +0.004.

## What didn't help

- The look `AgX - Punchy` (−0.052: darker and flatter).
- A stronger vignette (0.5, −0.040). Surprisingly it *lowered* luma spread.
- Smaller wall and floor tiles (0.000): grout lines are below what the edge measure sees at 480×270.
- More moss (0.65), olive pond water, mossy-stone tiles, a denser leaf canopy, less halation, softer
  bloom, a brighter or paler sky: all within ±0.003, or worse.
- Crimson maple leaves: +0.0024 twice, just under the 0.003 bar. Worth a look by eye; the photos' maples
  are crimson, and ours stay scarlet-orange.

## Plateau: architectural

The last eight iterations moved the score by less than 0.01 in total. What is left is structural:

- **Detail (0.02).** The photos are dense foliage, with 3–6× our edge density. Our maples, ferns and
  walls are large smooth shapes. Closing this needs more foliage geometry (more and smaller trees, shrubs,
  ground cover, a planted edge to the courtyard), not parameters.
- **Histogram (0.41).** The photos are mostly green leaves and sky; our frame is mostly wall, desk, pool
  and an empty sky. The camera keeps the house view (the CRT and desk), so a large lavender-and-beige
  share of the frame never matches a garden photo. That is a deliberate trade, not a fault.

## Recommended next steps

- Leave the house view as is. If the owner wants the room to read more like the photos, add foliage
  geometry first (shrubs or clipped hedges along the walls, a hillside or treeline over the wall top
  in place of the flat sky).
- Port these to the other nature rooms: no room haze in open-air rooms, `post.diffusion` 0, and a
  weak or absent pink wash for rooms that aren't poolrooms reinterpretations.
- Re-baseline on a Modal L4 once tokens exist; CPU and GPU scores are not comparable.
