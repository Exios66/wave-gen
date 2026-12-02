# Lush poolscapes, Modal GPU renders, autoresearch round 3: design

Date: 2026-12-02. Stacked on [#48](https://github.com/Exios66/wave-gen/pull/48) (autoresearch round 2),
which is stacked on [#47](https://github.com/Exios66/wave-gen/pull/47). Neither is merged yet. This
work builds on #48's head so it neither redoes nor conflicts with them.

## Intent

The library has a dozen poolscapes, all grown from one reference clip. The owner wants new rooms
that are **lush and serene**, rendered at high quality in Blender. The owner also wants the
autoresearch loop reviewed and improved, because today it can only tune a room that has a reference
clip, and none of the new rooms has one. GPU renders run on **Modal**, where the owner has credits.

The owner picked three rooms:

1. **Moss Onsen Court**: a mossy open-air courtyard bath under **Deshojo** Japanese maples (classic
   five-lobed leaves in vivid scarlet), steam drifting off the water, a few leaves falling, stone
   lanterns.
2. **Cloud-Forest Atrium**: a tall room with hanging ferns, thick mist and a thin waterfall falling
   from the skylight.
3. **Zellige Cistern**: Moorish zellige tile, horseshoe arches, fountain jets and orange trees.

## Goals

- Three new bundled presets, one per room, each with its own catalog thumbnail.
- Everything in each room built in code, as today: no external 3D assets.
- Renders can run on a Modal GPU (evals, stills, sharded full videos), with the result identical in
  form to a local render.
- Autoresearch round 3: the loop can score any room against a **mood board** (3–5 images) instead
  of only against reference video frames, with its own weights and guards for calm.
- Each new room tuned by the loop: up to 30 iterations each, keeps logged like rounds 1–2.

## Non-goals

- Meshy or any other generated 3D assets (dropped by the owner: no paid asset service for now).
- New audio code. Rooms may set existing `audio.*` values (chords, reverb, tempo) in their preset.
- The retro computer and ad work (its own design doc, next).
- Doorway twins of the new rooms. Easy to add later as three-key presets.
- An AI judge that scores renders. Rejected: it costs money per check and gives a different answer
  each run, which breaks the loop's deterministic 0.003 minimum delta.
- Replacing the reference-frame scoring of `poolrooms`. Round 3 adds a second kind of target.

## Anti-goals (a failure even if it works)

- **Changing any existing room.** Every new feature is opt-in behind a `DEFAULTS` key whose default
  builds today's scene. The `poolrooms` eval must still score exactly its governing baseline on the
  same device after each phase.
- **Requiring Modal.** Every command still works locally; Modal is an optional backend. Tests never
  call Modal.
- **Non-repeatable renders.** The same preset, seed and device give the same frames.
- **Mixing CPU and GPU scores.** Cycles output differs slightly between devices, so a score is only
  compared against a baseline from the same device.
- **Gaming the mood-board metric**, for example matching colours with a room that no longer reads
  as the scene. The visual veto (guard 4) stays.
- **Lumpy foliage.** Leaves are real leaf-shaped geometry, not blobs.
- **Surprise GPU bills.** Any Modal job longer than a few minutes (a full video, a thumbnail batch) is
  estimated and confirmed with the owner first. Eval stills are small and run without asking.

## Constraints

- Blender 5.x (5.3 tested). This container has no Blender, but the `bpy` 5.3 wheel installs for
  Python 3.13, so CPU renders run here (slow: use eval resolution or `--preview`).
- All animation uses simple-expression drivers (`frame`, `sin`) and loops seamlessly: every new
  motion completes whole cycles per loop (`loopcheck` must pass). No Python auto-run in the `.blend`.
- Presets may set only keys that exist in `DEFAULTS` (enforced at load).
- `tests/test_catalog.py` requires `docs/PRESETS.md` to match the bundled library, so every new
  preset regenerates the catalog and its thumbnail.
- **Modal access.** The Modal client (1.7) installs here and `api.modal.com` is reachable. It needs
  `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET`. This environment's secure credential form can fill only
  one header per host, and Modal needs two, so the owner adds both as environment variables in the
  environment's settings (cloud environment menu, Edit); a new session picks them up. Variables
  there are readable by commands in the session; that is the owner's call.

## Approaches considered

### Order of work: pilot first (chosen)

- **Chosen: pilot first.** Foundation, Modal and loop first, then build Moss Onsen Court end to end
  including loop tuning, then Cloud-Forest Atrium, then Zellige Cistern. The onsen exercises every
  new part (open sky, code-built trees and stonework, steam, mood-board scoring), so problems surface
  in one room, not three.
- Rejected: all three in parallel. Faster to a first look, but every fix to a shared part
  lands three times.

### Hero objects: built in code (chosen, after Meshy was dropped)

- **Chosen: procedural scenery.** Lanterns, basins, boulders, planters and fountain basins are
  stacked and lathed primitives with bevels and displacement, like the CRT and the planters today.
  Free, repeatable, tunable by preset.
- Rejected: Meshy models (the owner does not want to pay for them now). The design keeps a `kind`
  per scenery object, so an imported model could be added later as one more kind.

### Where GPU renders run: a Modal function (chosen)

- **Chosen: one Modal app with a render function**, used by the eval, `still` and sharded `make`.
  Frames are already independent and resumable (`--frames a-b`), so a video splits across GPUs.
- Rejected: a long-lived Modal GPU box the loop logs into. It bills while idle and needs more
  plumbing than a function call.

### Scoring rooms without a reference: mood board on today's scorer (chosen)

- **Chosen: the existing six components, scored against a mood board, with weights per target.**
  Palette, histogram, brightness and contrast transfer well to a mood board. Layout (an 8×5 luma grid
  correlation) assumes the same framing and does not, so mood-board targets weight it at zero. New
  reference-free guards check for calm (below).
- Rejected: an AI judge (see Non-goals).

## Design

### Phase 0: foundation

1. **Branch.** Work on `claude/dazzling-lovelace-ccba05`, based on #48's head
   (`claude/stack-47-autoresearch-round2`). If #47/#48 merge first, rebase onto `main`.
2. **Central type check in config loading.** #48 has two open review threads, both the same root
   cause: `config.load` accepts `null` (or a string) for a number key, and the build then crashes
   after the open scene was reset. Add one check in `config.load`: an override must match the type
   of its `DEFAULTS` value (number ↔ int/float, bool, string, list, dict). A default of `None` means
   "optional", so any value is accepted there. Errors name the full dotted key, as `unknown_keys`
   does. Tests first in `tests/test_presets.py`. This closes both #48 threads.
3. **Render here.** Install `bpy==5.3.0` into `.venv` (Python 3.13) plus `libegl1 libgl1-mesa-dri`
   if needed, so scene tests and CPU evals run in this container.
4. **Regression baseline.** Run the `poolrooms` eval once on CPU and record its score. It must not
   move through any later phase.

### Phase 1: Modal render backend

**App.** New `wavegen/remote/modal_app.py`, with `modal` as an optional extra in `pyproject.toml`
(`pip install -e '.[modal]'`). Nothing else in `wavegen` imports it.

- Image: Debian slim, Python 3.13, `bpy==5.3.0`, `numpy`, `ffmpeg`, `libegl1`, `libgl1-mesa-dri`,
  with the local `wavegen` package added as source, so each call renders the working tree as it is.
- `render(cfg_json, frames, out)`: runs on one GPU (default `L4`, overridable), builds the scene
  from the resolved config sent with the call and renders with `render.device="GPU"` (OptiX when
  present, else CUDA). Returns PNG bytes for a still, or writes frames to a `modal.Volume` for a
  shard. Function timeout bounds every call.
- Sending the **resolved config** (not a preset name) means private presets and `--set` overrides
  work remotely with no extra plumbing.

**CLI.** A `--remote modal` flag on `still`, `make` and `presets catalog`, plus `--gpu` and
`--shards N` for `make`. `make --remote modal --shards 8` splits the loop's frames into 8 ranges,
maps them over containers, downloads the frames into the usual frames folder (with its manifest, so
resume and stale checks work as today), then runs audio and `post` locally.

**Cost guard.** Before any job longer than about 5 GPU-minutes (estimated from frames × measured
seconds per frame at that resolution and sample count), the CLI prints the estimate and needs
`--yes`. I confirm with the owner before passing it.

**Eval.** `autoresearch/eval.py --remote modal` renders the still on Modal and does everything else
(grade, score, side-by-sides, loopcheck) locally. `loopcheck` stays local: it inspects drivers, it
does not render.

**Device-specific baselines.** Each `rebaseline` and `iteration` line in the JSONL records `device`
(`CPU` or `GPU:L4`). Keep/discard compares only against the latest baseline on the same device.
The first Modal eval of a target logs a fresh GPU baseline.

**Tests.** Pure parts (shard splitting, cost estimate, config round trip, manifest merge after
download) are unit-tested without Modal. One manual smoke test renders the `poolrooms` eval still on
Modal and checks it against the CPU render (close, not identical).

### Phase 2: autoresearch round 3 (the loop)

**Targets gain a kind and weights.** `autoresearch/targets.json` entries take two optional keys:

```json
"moss_onsen_court": {
  "preset": "wavegen/presets/moss_onsen_court.json",
  "kind": "moodboard",
  "refs": ["docs/ref/moss_onsen_court/01.jpg", "..."],
  "frame": 1,
  "weights": {"palette": 0.35, "histogram": 0.25, "layout": 0.0, "detail": 0.10,
              "brightness": 0.15, "contrast": 0.15}
}
```

- `kind` defaults to `"reference"`, which keeps today's behaviour and `WEIGHTS`. `"moodboard"` uses
  the moodboard default weights above unless `weights` overrides them. Weights must sum to 1
  (checked at load).
- `crop_dark_border` stays on for reference targets only. Mood-board images have no TV bezel.
- The 8-seed palette averaging and the per-image cache from #48 are used as they are.

**Calm guards (all targets, reported, guard for mood-board targets).** Computed on the graded still:

- `CLIPPED: x` share of pixels with luma ≥ 0.98. Guard: ≤ 0.02 (no blown highlights).
- `CRUSHED: x` share with luma ≤ 0.02. Guard: ≤ 0.02 (the house look has no true blacks).
- Both are pure numpy, tested in `tests/test_autoresearch_metrics.py`. Thresholds are the builder's
  to tune once on the baseline renders, then frozen and written into `instructions.md`.

Motion calm is already enforced by the frozen `*_period` keys and `loopcheck`. No new motion metric.

**Mood boards.** `docs/ref/<target>/` holds 3–5 images plus `SOURCES.md` giving each image's
source, author and licence. Images are freely licensed photos (Wikimedia Commons, or Unsplash and
Pexels under their licences) chosen by me to match the room's description, or photos the owner
supplies, which take precedence. They are scoring references only, downscaled to 960 px wide.

**Logs per target.** Each target gets `autoresearch/<target>/autoresearch.jsonl`, `dashboard.md` and
`report.md`. `poolrooms` keeps its existing top-level files (moving them would churn #47/#48's
history), and the instructions say so.

**Dashboard from the log.** Add `autoresearch/dashboard.py` that writes a target's dashboard from its
JSONL, replacing hand-written tables that can drift from the log. Tested on a small JSONL fixture.

**Instructions and launch prompt.** Generalize `instructions.md` from poolrooms to any target: which
files the loop may edit (the target's preset only, as in round 1; new scene features are built in
the phases below, not by the loop), the mood-board weights, the calm guards, device-specific
baselines, the `--remote modal` option, and the per-target log paths. Fix `launch_prompt.md` to point
at the latest `rebaseline` line, as #48 did in the instructions. Add a round 3 section with these
rules.

### Shared: procedural scenery

New `wavegen/scene/scenery.py` and a `scenery` config section, `{"objects": []}` by default (nothing
placed). Each item is `{"kind": k, "at": [x, y, z], "yaw": deg, "height": m}`; an unknown `kind` is
refused at load. Kinds, each a small builder of lathed and stacked primitives with bevels and a
noise-displaced stone or ceramic material from the palette:

| kind | room | shape |
|---|---|---|
| `toro_lantern` | onsen | base, post, firebox with a warm glowing window, curved roof, finial |
| `stone_basin` | onsen | low rough boulder with a round hollow of still water |
| `boulder` | onsen, cloud forest | displaced, flattened sphere, moss on its upper side (uses `room.moss`) |
| `stone_spout` | cloud forest | carved block the waterfall leaves from |
| `fountain_basin` | zellige | round lobed basin on a pedestal |
| `planter` | zellige | terracotta pot (the existing planter, recoloured and taller) |
| `brass_lantern` | zellige | pierced-metal lantern with a warm point light inside |

Glowing kinds add a small light, counted in the eval's render-time guard.

### Phase 3: Moss Onsen Court (pilot)

New opt-in features, each with its test written first:

- **Open courtyard.** `room.ceiling: "tray"` (default) or `"open"`. Open removes the ceiling,
  lets the sky world and sun light the room, and leaves the walls as a courtyard enclosure.
- **Broadleaf trees.** `nature.trees`: `{"enabled": false, "spots": [[x, y, height]], "kind": "maple"}`.
  The trunk and branches reuse `_bezier`/`_tube` from the tree columns. Leaves are small cards
  with a five-lobed palmate outline (built as geometry, not an alpha texture, so Cycles needs no
  transparency bounces). New `palette.maple_leaf`, default a Deshojo scarlet (about
  `[0.80, 0.05, 0.03]` linear). Leaves sway with loop-whole drivers, like the palms.
- **Falling leaves.** `nature.trees.falling`: a count of leaves drifting down on driver paths that
  complete whole cycles per loop, landing on the water and fading out, like the dust motes.
- **Moss.** `room.moss`: `{"coverage": 0.0, "scale": 0.6}` mixes a moss shader into the floor, coping
  and wall bases through a world-space noise mask biased toward low heights and edges. New
  `palette.moss`.
- **Steam.** `atmosphere.steam`: `{"density": 0.0, "height": 0.8}`, a thin volume over the water whose
  density follows 4D noise with W wrapping once per loop (like the water ripples).

**Preset** `moss_onsen_court.json` builds on `lotus_court` (dusk light, floating plants already
there). It sets the open ceiling, warm-grey stone palette, green-black water, moss, steam, two or
three maples over the pool, falling leaves, two tōrō lanterns, a stone basin and boulders. Then the
loop tunes it against its mood board.

### Phase 4: Cloud-Forest Atrium

- **Hanging ferns.** `nature.hanging_ferns`: fronds hung from the ceiling edge and canopy, reusing
  `_frond` with a downward rise.
- **Waterfall.** `nature.waterfall`: `{"enabled": false, "at": [x, y], "width": 0.4}`, a thin sheet
  from a `stone_spout` at the skylight to the pool, with a refractive, streaked shader whose texture
  scrolls a whole number of tiles per loop, plus a small splash of steam at its foot (reusing
  `atmosphere.steam`).
- **Preset** `cloud_forest_atrium.json` builds on `palm_solarium`: a taller room, thick haze, cool
  green-grey palette, skylight beams, mossy boulders.

### Phase 5: Zellige Cistern

- **True horseshoe arches.** `room.horseshoe`: `None` (default) or a ratio. The arch's circle
  continues past the semicircle and narrows toward the spring line (the existing `_horseshoe`
  function is only the moulded surround band, not this shape). Added to `arch_profile` beside
  `catenary`, so arch cuts, surrounds and the bay all follow.
- **Zellige tile.** `room.floor_pattern` and a new `room.wall_pattern` accept `"zellige"`: an
  eight-pointed-star tessellation in the world-space tile shader, with a palette of 3–4 glazed
  colours and per-tile jitter. New `palette.zellige` list.
- **Fountain jets.** `pool.fountains`: `[]` by default; each `{"at": [x, y], "height": m}` is an
  arching water jet (a tube along a parabola with a scrolling streak shader, whole cycles per loop).
- **Orange trees.** `nature.trees` with `"kind": "citrus"`: rounder canopy, oval glossy leaves,
  orange fruit spheres, in terracotta `planter`s.
- **Preset** `zellige_cistern.json` builds on `poolrooms_dusk`: warm plaster, cobalt/emerald/white
  zellige, horseshoe arches, a `fountain_basin`, two jets, two orange trees, brass lanterns.

### Per-room finish (each of phases 3–5)

1. Opt-in features and scenery kinds with their tests, full suite green.
2. The preset, catalog regenerated (`python -m wavegen presets catalog`, on Modal once it works),
   thumbnail committed.
3. Mood board in `docs/ref/<room>/`, target added, baseline logged, loop run (≤ 30 iterations,
   plateau rule as before), report written.
4. `poolrooms` eval re-run on the same device: unchanged.

## Testing

- Pure functions (leaf outline, horseshoe profile, zellige pattern maths, calm metrics, weights,
  scenery kind checks, shard splitting, cost estimate, dashboard writer, type check) run without
  `bpy` or Modal.
- Scene tests (`tests/test_scene.py`, `tests/test_nature.py`) for each feature: off by default
  builds the same objects as today; on builds what it should; loops seamlessly.
- The whole suite (267 on #48) passes after each phase.

## Decided by the owner

- The three rooms, and Deshojo maples for the onsen.
- Pilot first, mood-board scoring on the existing scorer.
- **No Meshy.** Hero objects are built in code.
- **GPU renders on Modal**, billed to the owner's Modal credits.
- **The beige CRT and desk stay in all three rooms**, as in every existing preset. The room presets
  inherit `computer.*` and `desk.*` unchanged; the loop's guard that keeps the CRT in frame applies.
- **Retro computer and ad aesthetics are a separate project**, designed after this one is approved:
  a compact late-80s all-in-one design, dithered black-and-white screens, posters and print ads in
  the rooms, the CRT playing an invented commercial, and the video styled as a vintage TV spot or
  catalog shoot. It is era-inspired and generic: no real brand's logo, names, slogans or ads, as
  with today's no-logo computer.

## Builder's calls (made while writing this; the owner can overturn any)

- **Cached frames.** `frames.config_hash` hashes the whole resolved config, so each new `DEFAULTS`
  key invalidates cached frames for every preset (as #48's `wall_wainscot` already did). Renders
  stay correct; old frame folders just re-render. Accepted.
- **Open ceiling vs skylight.** With `room.ceiling: "open"` the skylight opening is the whole roof:
  sun, canopy and beams work as today, and `ceiling_z` (used by tree columns) returns the wall top.
- **Mood-board images.** Freely licensed photos I pick, each credited in `SOURCES.md`; the owner can
  replace any of them.
- **Modal GPU.** `L4` by default (cheap, OptiX-capable); `--gpu` picks another.
- **Before Modal tokens exist**, all work runs on CPU here. Nothing waits on Modal except full-video
  renders.

## Left to the builder

- Exact numbers: weights, calm thresholds, leaf counts, palette values, shard sizes. Each starts as
  written here and is tuned with renders.
- Splitting each phase into commits and PRs. Suggested: one PR per phase, stacked on #48.
