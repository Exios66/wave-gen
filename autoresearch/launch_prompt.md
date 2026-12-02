# Launch prompt

Paste this into a fresh Claude Code session opened at the repo root. Replace `<target>` with a
key from `autoresearch/targets.json`. For faster iterations add `--device GPU` on a machine with
an NVIDIA GPU, or `--remote modal` to render each eval still on a Modal L4 (needs
`MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET`). Use the same device for the whole run.

---

Read `autoresearch/instructions.md` in full, including the Round 3 section. Then read the target
preset named in `autoresearch/targets.json` for `<target>`, the presets it extends, and the
`DEFAULTS` in `wavegen/config.py` they merge onto.

1. Find the target's log: `autoresearch/autoresearch.jsonl` for `poolrooms`, else
   `autoresearch/<target>/autoresearch.jsonl`. If there is none, create the folder and write a
   `config` line (target, refs, min_delta 0.003, device).
2. Confirm the baseline. Run `.venv/bin/python autoresearch/eval.py --target <target>` once with the
   device you will use throughout. Compare SCORE with the latest `rebaseline` line or keep **for
   that device**. If none exists for this device, log this run as a `rebaseline` with its
   components, render seconds and `"device"`. If one exists and SCORE differs by more than 0.001,
   stop and report.
3. Run the loop for **30 iterations** exactly as the instructions say: one change per iteration,
   guards (including calm for mood-board targets), keep or discard, a JSONL line with `"device"`,
   then `.venv/bin/python autoresearch/dashboard.py --target <target>`.
4. Commit each kept change on the current branch. Do not push.
5. When done, or once the plateau rule triggers, write the target's `report.md`.

If you are resuming after lost context, read the target's log and dashboard first and continue
from the last iteration.

---

## Adding a room

1. Put 3–5 mood-board images in `docs/ref/<room>/`, with a `SOURCES.md` giving each one's source,
   author and licence. Downscale them to 960 px wide.
2. Add a target to `autoresearch/targets.json`:
   `{"preset": "wavegen/presets/<room>.json", "kind": "moodboard", "refs": [...], "frame": 1}`.
3. Run the loop above with `--target <room>`.
