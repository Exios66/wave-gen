# Autoresearch dashboard: moss_onsen_court

Generated from the JSONL log by `autoresearch/dashboard.py`; do not edit by hand.

- Bar to beat (AUTO): 0.6229
- Best kept: 0.6229
- Iterations: 15 discard, 15 keep


### Re-baselined at 0.1982 (AUTO)
new target

| iter | status | score | delta | device | change |
|---|---|---|---|---|---|
| 1 | keep | 0.3061 | +0.1079 | AUTO | render.exposure -0.6 -> -1.2 (+0.1079) |
| 2 | keep | 0.4180 | +0.1119 | AUTO | render.exposure -1.2 -> -1.8 (+0.1119) |
| 3 | keep | 0.4896 | +0.0716 | AUTO | render.exposure -1.8 -> -2.3 (+0.0716) |
| 4 | keep | 0.5063 | +0.0167 | AUTO | render.look Medium High Contrast -> High Contrast (+0.0167) |
| 5 | discard | 0.4546 | -0.0517 | AUTO | render.look -> Punchy (-0.0517: darker and flatter) |
| 6 | keep | 0.5228 | +0.0165 | AUTO | render.look High Contrast -> Very High Contrast (+0.0165) |
| 7 | keep | 0.5292 | +0.0064 | AUTO | post.diffusion 0.1 -> 0 (+0.0064) |
| 8 | keep | 0.5363 | +0.0071 | AUTO | post.pink_wash.strength 1.0 -> 0.4 (+0.0071) |
| 9 | keep | 0.5602 | +0.0239 | AUTO | render.exposure -2.3 -> -2.55 (+0.0239) |
| 10 | discard | 0.5576 | -0.0026 | AUTO | nature.skylight.canopy.coverage 0.15 -> 0.4 (-0.0026) |
| 11 | discard | 0.5601 | -0.0001 | AUTO | room.tile_size 0.13 -> 0.08, floor_tile_size 0.3 -> 0.2 (-0.0001: grout lines too fine to count at eval size) |
| 12 | discard | 0.5604 | +0.0002 | AUTO | room.moss.coverage 0.45 -> 0.65 (+0.0002) |
| 13 | keep | 0.5677 | +0.0075 | AUTO | palette.plaster warm grey -> mossy stone [0.52, 0.55, 0.44] (+0.0075) |
| 14 | discard | 0.5651 | -0.0026 | AUTO | palette.plaster -> [0.46, 0.52, 0.37] (-0.0026: too dark) |
| 15 | keep | 0.5740 | +0.0063 | AUTO | palette.world [0.75, 0.72, 0.70] -> pale grey-green [0.82, 0.84, 0.80] (+0.0063; first run 51 s was a cold start, re-run 18 s) |
| 16 | discard | 0.5740 | +0.0000 | AUTO | palette.water/water_absorb -> olive pond (+0.0000: the pool shows mostly reflections) |
| 17 | keep | 0.5895 | +0.0155 | AUTO | post.pink_wash.strength 0.4 -> 0 (+0.0155) |
| 18 | discard | 0.5721 | -0.0174 | AUTO | lights.world_strength 0.9 -> 1.3 (-0.0174: brighter everywhere, not just the sky) |
| 19 | discard | 0.5893 | -0.0002 | AUTO | post.halation 0.22 -> 0.08 (-0.0002) |
| 20 | discard | 0.5919 | +0.0024 | AUTO | palette.maple_leaf/canopy_leaf -> crimson (+0.0024, below min delta) |
| 21 | discard | 0.5496 | -0.0399 | AUTO | post.vignette 0.3 -> 0.5 (-0.0399: darker, flatter) |
| 22 | discard | 0.5903 | +0.0008 | AUTO | post.vignette 0.3 -> 0.12 (+0.0008: contrast up, but brighter) |
| 23 | keep | 0.5935 | +0.0040 | AUTO | post.vignette 0.3 -> 0.12 with render.exposure -2.55 -> -2.8 (+0.0040) |
| 24 | keep | 0.6014 | +0.0079 | AUTO | render.exposure -2.8 -> -2.68 (+0.0079) |
| 25 | discard | 0.6014 | +0.0000 | AUTO | palette.tile/floor_tile -> mossy stone (+0.0000) |
| 26 | keep | 0.6176 | +0.0162 | AUTO | atmosphere.haze_density 0.0015 -> 0 (+0.0162, renders 14 s) |
| 27 | keep | 0.6229 | +0.0053 | AUTO | render.exposure -2.68 -> -2.58 (+0.0053) |
| 28 | discard | 0.6222 | -0.0007 | AUTO | render.bloom.strength 1.0 -> 0.5 (-0.0007) |
| 29 | discard | 0.6252 | +0.0023 | AUTO | palette.maple_leaf/canopy_leaf -> crimson, retried after haze off (+0.0023, below min delta) |
| 30 | discard | 0.6220 | -0.0009 | AUTO | palette.world -> paler [0.88, 0.90, 0.86] (-0.0009) |
