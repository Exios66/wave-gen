# Loop round 3 and Modal renders: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Phases 0–2 of the lush-poolscapes design: a config type check, autoresearch round 3
(mood-board targets, calm guards, per-target logs, generated dashboards) and an optional Modal GPU
render backend.

**Architecture:** The type check lives in `config.load`, so presets and `--set` share it. The eval
gains target kinds and weights but keeps its pure-numpy metrics. Remote rendering is a new
`wavegen/remote/` package: pure helpers (sharding, cost, writing frames) with an injectable backend,
and a Modal app that is imported only when `--remote modal` is used.

**Tech Stack:** Python 3.13, numpy, pytest, `bpy` 5.3 (scene tests), Modal 1.7 (optional extra).

**Spec:** `docs/superpowers/specs/2026-12-02-lush-poolscapes-design.md`

The rooms (scenery, Moss Onsen Court, Cloud-Forest Atrium, Zellige Cistern) get their own plan
after this one ships.

## Global Constraints

- Every existing preset renders exactly as before; the `poolrooms` CPU eval score must equal the
  baseline measured in Task 0.
- Tests never call Modal. `modal` is an optional extra (`pip install -e '.[modal]'`); nothing outside
  `wavegen/remote/modal_app.py` imports it.
- Modal credentials come only from `MODAL_TOKEN_ID` / `MODAL_TOKEN_SECRET` in the environment.
- A remote job estimated above 5 GPU-minutes needs `--yes`.
- Default GPU `L4`.
- Eval resolution 480×270, 24 samples (unchanged, `EVAL_SETS`).
- `poolrooms` keeps its top-level log files; other targets log under `autoresearch/<target>/`.

## Review Focus

1. A `--set` override of the wrong type (`--set lights.cove_power=abc`) is refused before the open
   scene is reset, naming the key. → Task 1 test `test_a_wrongly_typed_override_is_refused`.
2. A mood-board target whose weights do not sum to 1, or name an unknown component, is refused with
   a clear message, not a silent rescale. → Task 2 test `test_bad_weights_are_refused`.
3. A portrait-orientation mood-board photo scores without error. → Task 2 test
   `test_a_portrait_reference_scores`.
4. A remote render that resumes skips frames already on disk with a matching manifest, so the GPU is
   not billed twice. → Task 5 test `test_remote_render_skips_frames_already_rendered`.
5. Running `--remote modal` with no Modal tokens stops with a message naming the two variables, not a
   traceback, and before any scene work. → Task 6 test `test_missing_modal_tokens_are_named`.

---

### Task 0: Environment and regression baseline

**Files:** none committed (`.venv/` is ignored).

- [ ] **Step 1:** `python3.13 -m venv .venv && . .venv/bin/activate && pip install -e '.[blender,dev]'`;
  `python -c "import bpy; print(bpy.app.version_string)"` prints `5.3.0`.
- [ ] **Step 2:** `.venv/bin/python -m pytest -q` — all pass (267 on #48's head).
- [ ] **Step 3:** `.venv/bin/python autoresearch/eval.py --target poolrooms --device CPU` and note
  `SCORE` and the components in the scratchpad. This number must reappear at the end of Task 4 and
  Task 6.

### Task 1: Central type check in config loading

**Files:**
- Modify: `wavegen/config.py` (`load`, new `type_errors`, new `ANY_TYPE`)
- Test: `tests/test_presets.py`

**Interfaces:**
- Produces: `config.type_errors(cfg: dict, base: dict, path: str = "") -> list[str]`, each entry like
  `"lights.cove_power: null, expected a number"`. `config.load` raises
  `ValueError("config values of the wrong type: <entries joined by '; '>")`.

Rules: a `None` default accepts anything (and its subtree is not checked). Numbers are `int`/`float`
but not `bool`. `bool`, `str`, `list`, `dict` must match. List items are not checked. Keys in
`ANY_TYPE = {"camera.focus_on"}` (computer | target | distance in m) are skipped.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_wrongly_typed_override_is_refused():
    with pytest.raises(ValueError, match=r"lights\.cove_power: 'abc', expected a number"):
        config.load("poolrooms", ["lights.cove_power=abc"])

def test_null_for_a_number_is_refused_with_its_full_path(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text('{"extends": "poolrooms", "room": {"wall_wainscot": null}}')
    with pytest.raises(ValueError, match=r"room\.wall_wainscot: null, expected a number"):
        config.load(str(p))

def test_a_bool_is_not_a_number_and_an_int_is():
    with pytest.raises(ValueError, match="expected a number"):
        config.load("poolrooms", ["lights.cove_spread=true"])
    assert config.load("poolrooms", ["lights.cove_spread=120"])["lights"]["cove_spread"] == 120

def test_optional_and_either_type_keys_accept_their_forms():
    assert config.load("poolrooms", ["camera.focus_on=4.5"])["camera"]["focus_on"] == 4.5
    assert config.load("poolrooms", ['room.catenary=0.8'])["room"]["catenary"] == 0.8
```

- [ ] **Step 2:** `.venv/bin/python -m pytest tests/test_presets.py -q -k "typed or null or bool or either"` → FAIL.
- [ ] **Step 3:** Implement `type_errors` and call it at the end of `load` (after overrides). Format
  values with `json.dumps` (`null`, `'abc'` via `repr` for strings — match the tests).
- [ ] **Step 4:** Tests pass, plus `test_every_bundled_preset_loads_and_describes_itself` (all bundled
  presets still load). If a bundled preset fails, the preset is wrong or the key belongs in
  `ANY_TYPE`; decide per case and note it in the commit.
- [ ] **Step 5:** Full suite passes. Commit `config: refuse values of the wrong type at load time`.

### Task 2: Target kinds and weights in the eval

**Files:**
- Modify: `autoresearch/eval.py`
- Test: `tests/test_autoresearch_metrics.py`

**Interfaces:**
- Produces:
  - `MOODBOARD_WEIGHTS = {"palette": 0.35, "histogram": 0.25, "layout": 0.0, "detail": 0.10, "brightness": 0.15, "contrast": 0.15}`
  - `load_target(name: str, targets: dict | None = None) -> dict` — returns the entry with `kind`
    (default `"reference"`) and `weights` (default `WEIGHTS` or `MOODBOARD_WEIGHTS`) filled in;
    raises `SystemExit("CRASH: ...")` on unknown kind, unknown component, missing component or a
    sum off 1 by more than 1e-6.
  - `components(render, ref, crop: bool = True) -> dict` — `crop=False` skips `crop_dark_border`.
  - `score(comp: dict, weights: dict = WEIGHTS) -> float`.
- `run()` uses `load_target`, passes `crop = kind == "reference"`, scores with the target's weights,
  and returns `"kind"` and `"weights"` in its result.

- [ ] **Step 1: Write the failing tests**

```python
def test_moodboard_targets_default_to_moodboard_weights():
    t = ev.load_target("m", {"m": {"preset": "p", "refs": ["r"], "kind": "moodboard"}})
    assert t["weights"] == ev.MOODBOARD_WEIGHTS and t["weights"]["layout"] == 0.0

def test_reference_targets_keep_todays_weights():
    t = ev.load_target("r", {"r": {"preset": "p", "refs": ["r"]}})
    assert t["kind"] == "reference" and t["weights"] == ev.WEIGHTS

@pytest.mark.parametrize("w", [{**ev.WEIGHTS, "palette": 0.5}, {**ev.WEIGHTS, "sharpness": 0.0},
                               {k: v for k, v in ev.WEIGHTS.items() if k != "detail"}])
def test_bad_weights_are_refused(w):
    with pytest.raises(SystemExit, match="CRASH"):
        ev.load_target("m", {"m": {"preset": "p", "refs": ["r"], "kind": "moodboard", "weights": w}})

def test_a_portrait_reference_scores():
    rng = np.random.default_rng(0)
    c = ev.components(rng.random((270, 480, 3)), rng.random((900, 600, 3)), crop=False)
    assert set(c) == set(ev.WEIGHTS) and all(0.0 <= v <= 1.0 for v in c.values())

def test_moodboard_images_are_not_cropped():
    ref = np.full((90, 160, 3), 0.5); ref[:20] = 0.0          # a dark band that is the photo, not a bezel
    assert ev.components(ref, ref, crop=False)["brightness"] == 1.0
```

- [ ] **Step 2:** Run them → FAIL.
- [ ] **Step 3:** Implement. Existing callers of `components`/`score` keep working by default.
- [ ] **Step 4:** All of `tests/test_autoresearch_metrics.py` passes.
- [ ] **Step 5:** Commit `autoresearch: mood-board targets with their own weights`.

### Task 3: Calm metrics and guards

**Files:**
- Modify: `autoresearch/eval.py`
- Test: `tests/test_autoresearch_metrics.py`

**Interfaces:**
- Produces: `calm(img: np.ndarray) -> dict` returning `{"clipped": float, "crushed": float}` (shares
  of pixels with luma ≥ 0.98 and ≤ 0.02, via `lookdev._luma`); `CALM_LIMITS = {"clipped": 0.02,
  "crushed": 0.02}`; `calm_ok(c: dict) -> bool`.
- `run()` returns `"calm"`; `main()` prints `CLIPPED: 0.0000`, `CRUSHED: 0.0000` and
  `CALM: PASS|FAIL` before `SCORE`. For reference targets the line reads `CALM: PASS|FAIL (advisory)`.

- [ ] **Step 1: Write the failing tests**

```python
def test_calm_counts_blown_and_crushed_pixels():
    img = np.full((10, 10, 3), 0.5); img[0] = 1.0; img[1, :5] = 0.0
    c = ev.calm(img)
    assert c == pytest.approx({"clipped": 0.10, "crushed": 0.05})
    assert not ev.calm_ok(c)

def test_a_soft_image_is_calm():
    assert ev.calm_ok(ev.calm(np.full((10, 10, 3), 0.6)))
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Pass.
- [ ] **Step 5:** Run the real eval (`--target poolrooms --device CPU`). Record `CLIPPED`/`CRUSHED`.
  If poolrooms itself fails a limit, raise that limit to just above its value and say why in the
  commit (the limits are the builder's to tune once, then frozen). `SCORE` must equal Task 0's.
- [ ] **Step 6:** Commit `autoresearch: calm guards for blown highlights and crushed blacks`.

### Task 4: Per-target logs and a generated dashboard

**Files:**
- Create: `autoresearch/dashboard.py`
- Modify: `autoresearch/eval.py` (`log_dir`)
- Regenerate: `autoresearch/autoresearch_dashboard.md` (poolrooms) with the new script
- Test: `tests/test_autoresearch_metrics.py`

**Interfaces:**
- Produces:
  - `eval.log_dir(target: str) -> Path` → `autoresearch/` for `poolrooms`, else `autoresearch/<target>/`.
  - `dashboard.render(lines: list[dict]) -> str` — Markdown: a header with target, the governing
    baseline per device (latest `rebaseline` for that device, else the `config` line's `baseline`),
    best kept score, counts of keep/discard/guard_fail/crash, then one table row per iteration
    (`iter | status | score | delta vs governing baseline | device | desc`). Lines without `device`
    count as `CPU`.
  - `dashboard.main()` — `python autoresearch/dashboard.py --target <name>` reads
    `log_dir(target)/autoresearch.jsonl` (poolrooms: `autoresearch.jsonl`) and writes
    `dashboard.md` there (poolrooms: `autoresearch_dashboard.md`).

- [ ] **Step 1: Write the failing tests**

```python
def test_dashboard_uses_the_latest_baseline_per_device():
    lines = [{"type": "config", "target": "t", "baseline": 0.80},
             {"type": "rebaseline", "score": 0.81},
             {"type": "rebaseline", "score": 0.70, "device": "GPU:L4"},
             {"type": "iteration", "iter": 1, "status": "keep", "score": 0.82, "desc": "a"},
             {"type": "iteration", "iter": 2, "status": "discard", "score": 0.71, "device": "GPU:L4", "desc": "b"}]
    md = dashboard.render(lines)
    assert "| 1 | keep | 0.8200 | +0.0100 | CPU | a |" in md
    assert "| 2 | discard | 0.7100 | +0.0100 | GPU:L4 | b |" in md

def test_logs_live_beside_each_target():
    assert ev.log_dir("poolrooms") == ev.HERE
    assert ev.log_dir("moss_onsen_court") == ev.HERE / "moss_onsen_court"
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Pass.
- [ ] **Step 5:** `python autoresearch/dashboard.py --target poolrooms`; check the regenerated
  dashboard lists iterations 1–33 and the round 2 keep.
- [ ] **Step 6:** Commit `autoresearch: per-target logs and a dashboard generated from the log`.

### Task 5: Remote rendering helpers (no Modal)

**Files:**
- Create: `wavegen/remote/__init__.py`
- Test: `tests/test_remote.py`

**Interfaces:**
- Produces:
  - `shard(frames: list[int], n: int) -> list[list[int]]` — at most `n` contiguous, non-empty,
    near-equal chunks, in order.
  - `estimate_gpu_minutes(n_frames: int, cfg: dict, seconds_per_pixel_sample: float = 1.0e-7) -> float`
    = `n_frames × width × height × (percentage/100)² × samples × k / 60` (about 20 s for a 1080p,
    96-sample frame on an L4) — a deliberately simple model, printed with the job so the owner can
    sanity-check it. Recalibrate `k` from the Task 6 smoke test.
  - `Backend = Callable[[dict, list[int]], dict[int, bytes]]` — renders the frames of a resolved
    config, returns PNG bytes per frame.
  - `render_frames_remote(out_dir: Path, cfg: dict, frames: list[int] | None, backend: Backend,
    shards: int = 1, overwrite: bool = False, budget_minutes: float = 5.0, confirmed: bool = False) -> list[Path]`
    — prepares the folder with `frames.prepare_frames_dir` (same manifest rules as local), skips
    frames that `usable_frame` accepts, refuses with `SystemExit` when the estimate for the
    remaining frames exceeds `budget_minutes` and `confirmed` is false (message includes the
    estimate and "--yes"), calls `backend` once per shard, writes each PNG via the `.part` then
    rename pattern, returns all frame paths in order.

- [ ] **Step 1: Write the failing tests** (a fake backend records calls and returns tiny PNG bytes)

```python
def test_shards_are_contiguous_and_never_empty():
    assert remote.shard([1, 2, 3, 4, 5], 2) == [[1, 2, 3], [4, 5]]
    assert remote.shard([1, 2], 8) == [[1], [2]]

def test_remote_render_skips_frames_already_rendered(tmp_path, fake_backend):
    cfg = config.load("poolrooms", ["render.seconds=0.1"])          # 3 frames
    remote.render_frames_remote(tmp_path, cfg, [1, 2], fake_backend, confirmed=True)
    remote.render_frames_remote(tmp_path, cfg, [1, 2, 3], fake_backend, confirmed=True)
    assert fake_backend.calls == [[1, 2], [3]]

def test_a_job_over_budget_needs_yes(tmp_path, fake_backend):
    cfg = config.load("poolrooms")
    with pytest.raises(SystemExit, match="--yes"):
        remote.render_frames_remote(tmp_path, cfg, None, fake_backend)
    assert fake_backend.calls == []

def test_a_stale_folder_is_refused_before_any_gpu_call(tmp_path, fake_backend):
    remote.render_frames_remote(tmp_path, config.load("poolrooms", ["render.seconds=0.1"]), [1], fake_backend, confirmed=True)
    with pytest.raises(StaleFramesError):
        remote.render_frames_remote(tmp_path, config.load("poolrooms_night", ["render.seconds=0.1"]), [1], fake_backend, confirmed=True)
    assert len(fake_backend.calls) == 1
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement (use `frames.loop_frame_count`,
  `prepare_frames_dir`, `usable_frame`, `part_path`; check their signatures in `wavegen/frames.py`).
- [ ] **Step 4:** Pass. **Step 5:** Commit `remote: shard, estimate and write remotely rendered frames`.

### Task 6: The Modal app and `--remote` on the CLI and eval

**Files:**
- Create: `wavegen/remote/modal_app.py`
- Modify: `wavegen/cli.py` (`still`, `make`, `presets catalog` gain `--remote {modal}`, `--gpu`,
  `--shards` (make only), `--yes`), `autoresearch/eval.py` (`--remote`, `--gpu` passed through to
  the `still` subprocess; result and printout gain `DEVICE: CPU|GPU:<gpu>`), `pyproject.toml`
  (`modal = ["modal>=1.7"]`), `README.md` (a "Render on Modal" section: install, the two token
  variables, an example, the cost guard)
- Test: `tests/test_remote.py`

**Interfaces:**
- Consumes: `render_frames_remote`, `Backend` (Task 5).
- Produces: `modal_app.backend(gpu: str = "L4") -> Backend`; `remote.check_tokens() -> None` raising
  `SystemExit` that names `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET` when either is unset (lives in
  `wavegen/remote/__init__.py`, so it needs no `modal` import).

Modal app shape (the parts the docs don't determine):

```python
image = (modal.Image.debian_slim(python_version="3.13")
         .apt_install("libegl1", "libgl1-mesa-dri", "libxi6", "libxkbcommon0", "libsm6",
                      "libxrender1", "libxxf86vm1", "ffmpeg")
         .pip_install("bpy==5.3.0", "numpy")
         .add_local_python_source("wavegen"))
app = modal.App("wave-gen-render", image=image)

@app.cls(gpu="L4", timeout=3600)
class Renderer:
    @modal.method()
    def render(self, cfg: dict, frames: list[int]) -> dict[int, bytes]:
        # set cfg["render"]["device"] = "GPU"; build_scene(cfg); render_frames(tmp, cfg, frames, overwrite=True)
        ...

def backend(gpu="L4"):
    def call(cfg, frames):
        with app.run():
            return Renderer.with_options(gpu=gpu)().render.remote(cfg, frames)
    return call
```

For several shards, `render_frames_remote` calls the backend once per shard; `backend()` may
instead accept a list of shards and use `.map` — choose one and keep `Backend`'s contract.

- [ ] **Step 1: Write the failing tests**

```python
def test_missing_modal_tokens_are_named(monkeypatch):
    monkeypatch.delenv("MODAL_TOKEN_ID", raising=False)
    with pytest.raises(SystemExit, match="MODAL_TOKEN_ID.*MODAL_TOKEN_SECRET"):
        remote.check_tokens()

def test_remote_still_checks_tokens_before_building(monkeypatch, capsys):
    monkeypatch.delenv("MODAL_TOKEN_ID", raising=False)
    monkeypatch.setattr("wavegen.scene.build_scene", lambda *a, **k: pytest.fail("built"))
    with pytest.raises(SystemExit):
        cli.main(["still", "--remote", "modal", "-o", "out/x.png"])
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. `--remote` without the `modal` package installed
  says to `pip install -e '.[modal]'`.
- [ ] **Step 4:** Tests pass; full suite passes; the CPU poolrooms eval still prints Task 0's SCORE.
- [ ] **Step 5 (needs tokens; skip and report if absent):** `python -m wavegen still --remote modal
  --preset poolrooms --set render.resolution=[480,270] --set render.samples=24 -o out/modal_smoke.png`
  renders, and looks like the CPU still (close, not identical). Then
  `autoresearch/eval.py --target poolrooms --remote modal` and log its score as the first
  `rebaseline` line with `"device": "GPU:L4"`.
- [ ] **Step 6:** Commit `remote: render on Modal GPUs from still, make, catalog and the eval`.

### Task 7: Round 3 rules in the instructions

**Files:**
- Modify: `autoresearch/instructions.md`, `autoresearch/launch_prompt.md`

- [ ] **Step 1:** Add a "Round 3" section to `instructions.md`:
  - targets have a kind; mood-board weights and why layout is 0
  - the calm guard is guard 5 for mood-board targets
  - logs live in `log_dir(target)`; the dashboard comes from `autoresearch/dashboard.py`, never by hand
  - every log line records `device`; keep/discard compares only with the latest baseline on the same device
  - `--remote modal` is optional and cheap for eval stills; nothing over 5 GPU-minutes without the owner
  - the loop still edits only the target's preset.
- [ ] **Step 2:** Generalise `launch_prompt.md`: `--target <name>`, the latest `rebaseline` line for
  that device governs, mood boards in `docs/ref/<target>/` with `SOURCES.md` (source, author, licence).
- [ ] **Step 3:** Full suite passes. Commit `autoresearch: round 3 rules`.
- [ ] **Step 4:** Push the branch.
