# Moss Onsen Court: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Phase 3 of the lush-poolscapes design: an open-air courtyard bath under Deshojo maples,
with moss, steam, falling and floating leaves, stone lanterns, a stone basin and boulders, all built
in code, shipped as the `moss_onsen_court` preset and tuned by the loop against a mood board.

**Architecture:** Shape maths (leaf outline, canopy layout, falling-leaf driver expressions, scenery
checks) lives in pure modules testable without Blender (`wavegen/garden.py`, `wavegen/layout.py`).
Blender builders live beside the existing ones: `scene/trees.py` (maples and their leaves),
`scene/scenery.py` (stonework), new material functions in `scene/materials.py`, an open ceiling in
`scene/architecture.py`, steam in `scene/atmosphere.py`. Every feature is off by default.

**Tech Stack:** Python 3.13, `bpy` 5.3, pytest.

**Spec:** `docs/superpowers/specs/2026-12-02-lush-poolscapes-design.md` (Phase 3, "Shared:
procedural scenery").

## Global Constraints

- Every existing preset builds the same scene as before: each new key's default turns its feature
  off, and no material gains nodes unless its feature is on.
- All motion loops: `loop_mismatches(cfg) == []`, and every driver is a simple expression
  (`driver.is_simple_expression`), so no Python auto-run is needed.
- The CRT and desk stay (house camera unchanged; `test_scene.py` guards hold).
- Leaves are geometry with a palmate outline, not alpha cards.
- Bad config (unknown scenery kind or key, a tree or object in the pool or through a wall) is
  refused before the open scene is reset.
- Full suite green after every task. The `poolrooms` CPU eval stays within 0.001 of 0.8478.

## Review Focus

1. A maple planted near a wall keeps its canopy inside the walls. → Task 5
   `test_a_maple_by_the_wall_keeps_its_leaves_inside`.
2. A scenery item with an unknown kind or key, or standing in the pool, is refused before the scene
   is reset. → Task 1 `test_bad_scenery_is_refused_before_building`.
3. An open courtyard without a skylight still builds, lit by the sky, with no ceiling. → Task 2
   `test_an_open_courtyard_without_a_skylight_has_no_roof`.
4. Falling-leaf drivers are simple expressions and the loop closes. → Task 5
   `test_falling_leaves_loop_without_python`.
5. Moss off leaves every material untouched. → Task 3 `test_no_moss_unless_asked`.

---

### Task 1: Config keys, scenery checks, garden maths (no Blender)

**Files:**
- Modify: `wavegen/config.py` (DEFAULTS), `wavegen/layout.py` (`check_scenery`, `check_trees`, `check` calls them)
- Create: `wavegen/garden.py`
- Test: `tests/test_garden.py`, `tests/test_layout.py`

**DEFAULTS added** (all off):

```python
"palette": {..., "stone": [0.50, 0.48, 0.44], "moss": [0.16, 0.28, 0.07],
            "maple_leaf": [0.80, 0.05, 0.03], "canopy_leaf": None},       # None = palette.leaf
"room": {..., "ceiling": "tray",                                          # tray | open
         "moss": {"coverage": 0.0, "scale": 0.6}},
"atmosphere": {..., "steam": {"density": 0.0, "height": 0.9}},
"nature": {..., "trees": {"enabled": False, "kind": "maple", "spots": [[7.0, 11.0, 4.5]],
                          "spread": 2.4, "leaves": 1400, "sway": 0.012, "sway_period": 11.0,
                          "falling": {"count": 0, "period": 12.0}, "floating": {"count": 0}}},
"scenery": {"objects": []},     # each {"kind", "at": [x, y, z], "yaw": deg, "height": m}
```

**Interfaces (produced):**
- `layout.SCENERY_KINDS = {"toro_lantern": 0.35, "stone_basin": 0.45, "boulder": 0.6}` (kind →
  footprint radius per metre of height).
- `layout.check_scenery(cfg) -> None`: `ValueError` naming the item index for an unknown kind, a key
  outside `{"kind", "at", "yaw", "height"}`, a missing `kind`/`at`/`height`, or a footprint in the
  pool or through a wall (`check_spot`).
- `layout.check_trees(cfg) -> None`: unknown `kind` (only `"maple"`), or a trunk (radius 0.2) in the
  pool or wall.
- `layout.check` calls both.
- `garden.palmate_outline(lobes: int = 5, depth: float = 0.6, points: int = 40) -> list[tuple[float, float]]`
  — unit leaf, petiole at the origin, the middle lobe along +y; lobes taper toward the sides;
  counter-clockwise; symmetric about the y axis.
- `garden.canopy_leaves(rng, count: int, top: float, spread: float) -> list[tuple[tuple[float, float, float], float, float]]`
  — `(offset from trunk top, yaw, tilt)` per leaf, in 3–4 flattened tiers (Japanese-maple layering):
  horizontal radius ≤ `spread`, height within `[-0.35 * top, 0.15 * top]` of the trunk top.
- `garden.fall_exprs(x, y, z_top, z_water, drift, cycles, phase, n_frames) -> dict[str, str]`
  — driver expressions for `"x"`, `"y"`, `"z"`, `"spin"` and `"scale"`: a leaf falls from `z_top` to
  the water `cycles` times per loop, flutters sideways, spins, and shrinks to 0 in the last and first
  8% of each fall, so the wrap back to the top is invisible. Uses only `frame`, `floor`, `sin`,
  `cos`, `min`, `max` and arithmetic.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_garden.py
def test_a_deshojo_leaf_has_five_pointed_lobes_and_is_symmetric():
    pts = garden.palmate_outline(lobes=5)
    r = [math.hypot(x, y) for x, y in pts]
    peaks = [i for i in range(1, len(r) - 1) if r[i] > r[i - 1] and r[i] > r[i + 1]]
    assert len(peaks) == 5
    assert max(pts, key=lambda p: p[1])[0] == pytest.approx(0.0, abs=1e-6)        # middle lobe on +y
    assert sorted(round(x, 6) for x, _ in pts) == sorted(round(-x, 6) for x, _ in pts)

def test_canopy_leaves_stay_within_the_spread_and_layer_in_tiers():
    leaves = garden.canopy_leaves(random.Random(1), 600, top=4.0, spread=2.0)
    assert len(leaves) == 600
    assert all(math.hypot(p[0], p[1]) <= 2.0 + 1e-9 and -1.4 <= p[2] <= 0.6 for p, _, _ in leaves)

def test_a_falling_leaf_loops_and_vanishes_at_the_wrap():
    e = garden.fall_exprs(1.0, 2.0, 4.0, -0.1, 0.8, cycles=3, phase=0.0, n_frames=360)
    for k, expr in e.items():
        assert loop.eval_expr(expr, 1) == pytest.approx(loop.eval_expr(expr, 361), abs=1e-6), k
    assert loop.eval_expr(e["scale"], 1) == pytest.approx(0.0, abs=1e-6)
    zs = [loop.eval_expr(e["z"], f) for f in range(1, 121)]                        # one fall
    assert max(zs) <= 4.0 + 1e-6 and min(zs) >= -0.1 - 1e-6 and zs[10] > zs[100]

# tests/test_layout.py
def test_bad_scenery_is_refused_before_building():
    for item, msg in (({"kind": "pagoda", "at": [0, 0, 0], "height": 1}, "kind"),
                      ({"kind": "boulder", "at": [0, 0, 0], "height": 1, "colour": 1}, "colour"),
                      ({"kind": "boulder", "at": [1.0, 10.0, 0], "height": 1}, "pool")):
        cfg = config.load("poolrooms")
        cfg["scenery"]["objects"] = [item]
        with pytest.raises(ValueError, match=msg):
            layout.check(cfg)

def test_a_maple_in_the_pool_is_refused():
    cfg = config.load("poolrooms", ["nature.trees.enabled=true", "nature.trees.spots=[[1.0,10.0,4.0]]"])
    with pytest.raises(ValueError, match="pool"):
        layout.check(cfg)
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Pass; full suite green.
- [ ] **Step 5:** Commit `garden: config, scenery checks and leaf maths for the onsen`.

### Task 2: Open courtyard

**Files:** Modify `wavegen/scene/architecture.py`, `wavegen/scene/nature.py`; Test `tests/test_nature.py`

**Interfaces:**
- `room.ceiling == "open"`: no `Ceiling` slab, no tray, no `CoveLight`. Walls, mouldings, alcoves
  unchanged.
- `nature.skylight_rect(cfg) -> tuple[cx, cy, w, d]`: the skylight's centre and size, or the whole
  room (inner walls) when the ceiling is open. `_skylight` and `_sunbeams` use it; the canopy and
  sun sit above the wall top (`room.height`) when open.
- `nature.ceiling_z` returns `room.height` everywhere when open.
- Canopy colour: `palette.canopy_leaf` when set, else `palette.leaf`.

- [ ] **Step 1: Write the failing tests**

```python
OPEN = ["room.ceiling=open"]

def test_an_open_courtyard_without_a_skylight_has_no_roof():
    cfg = _build(*OPEN)
    assert "Ceiling" not in bpy.data.objects and "CoveLight" not in bpy.data.objects
    assert _up(0.0, 10.0, cfg["room"]["height"] - 0.5) is None                  # straight up to the sky

def test_an_open_courtyard_puts_the_canopy_over_the_whole_room():
    _build(*OPEN, *SKY)
    assert _up(-6.5, 1.0, 5.0) == "Canopy" and _up(6.5, 20.0, 5.0) == "Canopy"

def test_the_canopy_can_take_its_own_colour():
    _build(*SKY, "palette.canopy_leaf=[0.6,0.05,0.03]")
    nodes = bpy.data.materials["Canopy"].node_tree.nodes
    assert any(n.type == "MIX" and tuple(n.inputs["B"].default_value)[:2] == pytest.approx((0.95, 0.125), abs=0.01)
               for n in nodes)
```

(The last assertion checks the bright end of the canopy's tint mix, `min(1, c * 1.5 + 0.05)`.)

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Pass; full suite green.
- [ ] **Step 5:** Commit `scene: an open courtyard (room.ceiling = "open")`.

### Task 3: Stone and moss materials

**Files:** Modify `wavegen/scene/materials.py`, `wavegen/scene/architecture.py`; Test `tests/test_scene.py`

**Interfaces:**
- `materials.stone(name, color, roughness=0.75, scale=1.2) -> Material`: noise-mottled stone with a
  bump; used by scenery.
- `materials.add_moss(mat, color, coverage, scale, top_only=False) -> None`: inserts a mix before the
  material output, blending in a soft, rough moss BSDF (colour varied by noise, slight sheen) where a
  world-space noise field passes `1 - coverage`, biased toward low heights (`z < 1.2 m`); with
  `top_only`, also gated by an upward normal (boulders, lanterns). A node named `"moss_mask"` holds
  the mask, so tests can find it.
- Architecture: when `room.moss.coverage > 0`, `add_moss` on the floor, tile (coping), kerb tile and
  wall materials.

- [ ] **Step 1: Write the failing tests**

```python
def test_no_moss_unless_asked():
    build_scene(config.load("poolrooms", LIGHT))
    assert not any("moss_mask" in m.node_tree.nodes for m in bpy.data.materials if m.node_tree)

def test_moss_grows_on_the_floor_coping_and_wall_bases():
    build_scene(config.load("poolrooms", LIGHT + ["room.moss.coverage=0.4"]))
    for name in ("FloorTile", "Tile", "KerbTile", "WallTile" if ... else "Plaster"):
        assert "moss_mask" in bpy.data.materials[name].node_tree.nodes, name
```

(Use the wall material the preset actually builds: `WallTile` when `wall_wainscot > 0`, else `Plaster`.)

- [ ] **Step 2–4:** fail, implement, pass; full suite green.
- [ ] **Step 5:** Commit `materials: stone, and moss on the floor, coping and wall bases`.

### Task 4: Scenery — tōrō lantern, stone basin, boulder

**Files:** Create `wavegen/scene/scenery.py`; Modify `wavegen/scene/__init__.py` (`scenery.build(cfg)`
after props, before atmosphere/nature, so `_unlink_sunbeams` also covers the lantern glow); Test
`tests/test_scenery.py`

**Interfaces:** `scenery.build(cfg) -> list[bpy.types.Object]` — one root object per item, named
`Scenery.<i>.<kind>`, at `at`, turned `yaw` degrees, scaled so its top is `height` above `at[2]`;
`obj["kind"]` set. Shapes (per metre of height, before scaling):

| kind | parts |
|---|---|
| `toro_lantern` | hexagonal base, post, platform, firebox (stone frame with four warm emissive panes and a small warm point light, `palette.warm_light`), hexagonal roof with upturned eaves, finial; stone + moss on top (`top_only`) |
| `stone_basin` | squat displaced stone with a round hollow holding a dark still-water disc |
| `boulder` | icosphere (subdiv 3) displaced by seeded noise, flattened to 0.65, moss on top (`top_only`) |

Moss on scenery uses `room.moss.scale`, with coverage `max(0.35, room.moss.coverage)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_each_scenery_item_stands_where_asked_at_its_height(): ...
    # three items, one of each kind; each root's world bounding box: min z ≈ at[2] (±0.02),
    # max z ≈ at[2] + height (±0.02), centre within 0.1 m of at (x, y)
def test_a_lantern_glows_warm():
    # a LIGHT object parented under the lantern, colour == palette.warm_light
def test_no_scenery_unless_asked():
    # no object name starts with "Scenery."
```

- [ ] **Step 2–4:** fail, implement, pass; full suite green.
- [ ] **Step 5:** Commit `scenery: stone lanterns, a stone basin and boulders, built in code`.

### Task 5: Deshojo maples, falling and floating leaves

**Files:** Create `wavegen/scene/trees.py`; Modify `wavegen/scene/nature.py` (`build` calls
`trees.build(cfg)` when `nature.trees.enabled`, before `_unlink_sunbeams`); Test `tests/test_trees.py`

**Interfaces:** `trees.build(cfg) -> None` builds, per spot `[x, y, height]`:
- `Maple.<i>.wood`: a trunk (`nature._tube` along `nature._bezier`, radius 0.11 → 0.05, a slight
  lean) splitting at 45% of the height into 4–6 limbs that arc out to the canopy tier centres.
- `Maple.<i>.leaves`: `nature.trees.leaves` leaves from `garden.canopy_leaves`, each a
  `garden.palmate_outline(5)` fan, 0.05–0.08 m across, material `leaf_material("MapleLeaf",
  palette.maple_leaf)`. Canopy offsets are clipped with `layout.reach_inside` (margin 0.15) so no leaf
  passes a wall.
- Both parented to an empty `Maple.<i>` at the foot that sways like the plants (`periodic_expr`,
  `sway`, `sway_period`).
- `nature.trees.falling.count` leaves (`MapleFall.<k>`, one shared mesh) with `garden.fall_exprs`
  drivers, falling from random canopies onto the pool (landing points inside the pool), each with
  `cycles_for(period, loop)` falls per loop and its own phase.
- `nature.trees.floating.count` leaves (`MapleFloat.<k>`) resting on the water, placed like lily pads
  (`nature.place_pads` style rejection inside the pool), bobbing and turning slowly (`periodic_expr`).

- [ ] **Step 1: Write the failing tests**

```python
MAPLE = ["nature.trees.enabled=true", "nature.trees.spots=[[7.0,11.0,4.5]]", "nature.trees.leaves=300"]

def test_a_maple_stands_on_the_floor_and_is_scarlet(): ...
    # Maple.0.wood min z ≈ 0, leaves top ≈ 4.5 (±0.3); leaf material base colour == palette.maple_leaf
def test_a_maple_by_the_wall_keeps_its_leaves_inside(): ...
    # spot [7.6, 11.0, 4.5]: every leaf vertex x < room.width / 2
def test_falling_leaves_loop_without_python():
    cfg = _build(*MAPLE, "nature.trees.falling.count=6")
    drivers = [d for o in bpy.data.objects if o.name.startswith("MapleFall") for d in o.animation_data.drivers]
    assert drivers and all(d.driver.is_simple_expression for d in drivers)
    assert loop_mismatches(cfg) == []
def test_floating_leaves_rest_on_the_water_inside_the_pool(): ...
```

- [ ] **Step 2–4:** fail, implement, pass; full suite green.
- [ ] **Step 5:** Commit `nature: Deshojo maples, with falling and floating leaves`.

### Task 6: Steam over the water

**Files:** Modify `wavegen/scene/materials.py` (`steam_volume`), `wavegen/scene/atmosphere.py`;
Test `tests/test_nature.py`

**Interfaces:** `materials.steam_volume(name, color, density, n_frames) -> Material`: a volume whose
density is `density × noise × (1 − generated z)` (thick at the water, gone at the top). The noise is
4D; its W and its mapping move round circles once per loop (as `materials.water` does), so the steam
swirls and returns exactly. `atmosphere.build` adds a `Steam` box over the pool's water rectangle,
from the water level to `steam.height` above it, when `steam.density > 0`.

- [ ] **Step 1: Write the failing tests**

```python
def test_no_steam_unless_asked(): ...                 # no "Steam" object
def test_steam_sits_over_the_water_and_loops():
    cfg = _build("atmosphere.steam.density=0.05")
    # Steam bounding box inside pool x/y, bottom ≈ water_level, top ≈ water_level + 0.9
    assert loop_mismatches(cfg) == []
```

- [ ] **Step 2–4:** fail, implement, pass; full suite green.
- [ ] **Step 5:** Commit `atmosphere: steam rising off the water`.

### Task 7: The `moss_onsen_court` preset

**Files:** Create `wavegen/presets/moss_onsen_court.json`; Regenerate `docs/PRESETS.md`,
`docs/presets/moss_onsen_court.jpg`; Modify `README.md` (preset table, "Nature" bullet);
Test `tests/test_presets.py`

Starting values (the loop tunes them later):
- `extends: "lotus_court"`; tags `nature, dusk, red, water-garden, onsen`.
- `room`: `ceiling "open"`, `floor_pattern "square"`, `moss.coverage 0.45`.
- `palette`: warm-grey stone (`tile`/`floor_tile` ≈ `[0.55, 0.52, 0.47]`, `grout` ≈ `[0.25, 0.24, 0.22]`,
  `plaster` ≈ `[0.62, 0.58, 0.52]`), jade water (`water` ≈ `[0.35, 0.55, 0.45]`, `water_absorb`
  ≈ `[0.15, 0.35, 0.28]`, `pool_tile` ≈ `[0.18, 0.24, 0.22]`), overcast world (`world` ≈ `[0.75, 0.72, 0.70]`),
  `canopy_leaf` ≈ `[0.55, 0.06, 0.04]`, warm sun.
- `nature`: skylight on (canopy coverage 0.45, sun azimuth ≈ 200, elevation ≈ 35, beams 0.03), three
  maples (`[7.0, 11.0, 4.6]`, `[-5.5, 16.0, 5.2]`, `[2.0, 20.8, 4.2]`), falling 14, floating 40,
  lily pads off, ferns only at `[7.1, 15.5]`, `[-1.2, 20.8]`, `[-5.6, 12.0]`.
- `atmosphere`: steam 0.06, haze warm grey.
- `lights.world_strength` ≈ 0.9.
- `scenery`: two `toro_lantern` (1.6 m) at `[-4.5, 9.0, 0]` and `[6.9, 19.5, 0]`, a `stone_basin`
  (0.5 m) at `[-3.8, 18.0, 0]`, boulders (0.6–0.8 m) at `[-6.5, 14.5, 0]`, `[7.2, 4.5, 0]`, `[5.0, 20.5, 0]`.
- `audio.reverb_seconds` 6.0.

- [ ] **Step 1: Failing test** `test_the_onsen_is_an_open_courtyard_that_keeps_the_house_view`:
  extends `lotus_court`, camera equals `poolrooms`', computer enabled, ceiling open, trees on,
  `wall_wainscot == 0`; and add `moss_onsen_court` to `test_only_the_poolrooms_family_tiles_its_lower_walls`.
- [ ] **Step 2:** Write the preset; tests pass; `python -m wavegen loopcheck --preset moss_onsen_court` passes.
- [ ] **Step 3:** Render a 960×540 lookdev still on CPU, look at it, adjust placements that read badly
  (anything blocking the CRT, a maple hiding the pool). Note what changed in the commit.
- [ ] **Step 4:** `python -m wavegen presets catalog` (CPU, or `--remote modal` once tokens exist; the
  catalog re-renders every thumbnail, so with `--remote` it needs the owner's OK for `--yes`). If CPU
  time is the problem, render only the new thumbnail and run `--no-render` for the page.
- [ ] **Step 5:** Full suite green. Commit `presets: Moss Onsen Court`.

### Task 8: Mood board, target and loop

**Files:** Create `docs/ref/moss_onsen_court/{01..05}.jpg`, `docs/ref/moss_onsen_court/SOURCES.md`,
`autoresearch/moss_onsen_court/{autoresearch.jsonl,dashboard.md,report.md}`; Modify `autoresearch/targets.json`.

- [ ] **Step 1:** Find 3–5 freely licensed photos (Wikimedia Commons; the API was rate-limiting this
  container on 2026-12-02, so retry with a generic User-Agent and a pause between calls): an open-air
  onsen in autumn, red Japanese maples over water, a moss garden with a stone lantern, steam over a
  rock pool. Record title, author, licence and URL in `SOURCES.md`; downscale to 960 px wide. If
  Commons stays unreachable, stop and ask the owner for photos.
- [ ] **Step 2:** Add the target (`kind: "moodboard"`), write the `config` line, run the eval, log the
  `rebaseline` with its device.
- [ ] **Step 3:** Run the loop per `autoresearch/launch_prompt.md`, up to 30 iterations, editing only
  `moss_onsen_court.json`. Commit keeps; regenerate the dashboard each iteration.
- [ ] **Step 4:** Write `autoresearch/moss_onsen_court/report.md`. Regenerate the thumbnail if the
  preset changed. Full suite green. Push.
