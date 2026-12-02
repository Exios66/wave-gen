"""Write a target's autoresearch dashboard from its JSONL log, so the table never drifts from the log.

    .venv/bin/python autoresearch/dashboard.py --target poolrooms

Each iteration's delta is measured against the bar in force when it ran, on the same device: the
latest ``rebaseline`` line or kept score for that device so far, else the ``config`` line's
``baseline``. Lines from before round 3 record no device and are grouped as "unrecorded".
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


UNRECORDED = "unrecorded"


def _device(line: dict) -> str:
    return line.get("device", UNRECORDED)


def render(lines: list[dict]) -> str:
    cfg = next((l for l in lines if l.get("type") == "config"), {})
    base = {_device(cfg): cfg.get("baseline")}     # device -> the bar to beat, updated as the log is read
    head = ["| iter | status | score | delta | device | change |", "|---|---|---|---|---|---|"]
    rows, best, counts = list(head), None, Counter()
    for l in lines:
        kind = l.get("type")
        if kind == "rebaseline":                       # round 1 logged "baseline", later rounds "score"
            b = base[_device(l)] = l.get("score", l.get("baseline"))
            why = l.get("reason") or l.get("note") or ""
            title = f"Re-baselined at {b:.4f} ({_device(l)})" + (f", round {l['round']}" if "round" in l else "")
            if rows[-1] == head[-1]:                   # no iterations since the last header: drop it
                rows = rows[:-2]
            rows += ["", f"### {title}", *([why] if why else []), "", *head]
        elif kind == "iteration":
            dev, s = _device(l), l.get("score")
            b = base.get(dev)
            delta = f"{s - b:+.4f}" if s is not None and b is not None else "–"
            shown = f"{s:.4f}" if s is not None else "–"
            rows.append(f"| {l['iter']} | {l['status']} | {shown} | {delta} | {dev} | {l.get('desc', '')} |")
            counts[l["status"]] += 1
            if l["status"] == "keep" and s is not None:
                base[dev] = s                            # a keep raises the bar for what follows
                best = s if best is None else max(best, s)
    out = [f"# Autoresearch dashboard: {cfg.get('target', '?')}", "",
           "Generated from the JSONL log by `autoresearch/dashboard.py`; do not edit by hand.", ""]
    out += [f"- Bar to beat ({dev}): {b:.4f}" for dev, b in base.items() if b is not None]
    out.append(f"- Best kept: {best:.4f}" if best is not None else "- Best kept: none yet")
    out.append("- Iterations: " + (", ".join(f"{n} {k}" for k, n in sorted(counts.items())) or "none"))
    out += ["", *rows, ""]
    return "\n".join(out)


def paths(target: str) -> tuple[Path, Path]:
    """(log, dashboard) for a target; poolrooms keeps its original top-level file names."""
    if target == "poolrooms":
        return HERE / "autoresearch.jsonl", HERE / "autoresearch_dashboard.md"
    return HERE / target / "autoresearch.jsonl", HERE / target / "dashboard.md"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="poolrooms")
    a = ap.parse_args(argv)
    log, dash = paths(a.target)
    if not log.is_file():
        sys.exit(f"no log at {log}")
    lines = [json.loads(x) for x in log.read_text().splitlines() if x.strip()]
    dash.write_text(render(lines))
    print(f"wrote {dash}")


if __name__ == "__main__":
    main()
