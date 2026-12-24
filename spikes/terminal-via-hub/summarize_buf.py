"""SPIKE: tables for run_buf.py output.  usage: summarize_buf.py results/flood-buf"""

from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

LEGS = ["direct", "unix-default", "unix-16k", "unix-4k"]


def load(d: Path, phase: str) -> dict[str, dict[int, dict]]:
    out: dict[str, dict[int, dict]] = {}
    for leg in LEGS:
        p = d / f"{phase}-{leg}.jsonl"
        if p.exists():
            rows = [json.loads(x) for x in p.read_text().splitlines() if x]
            out[leg] = {r["run"]: r for r in rows if "failed" not in r}
    return out


def flood(d: Path) -> None:
    data = load(d, "flood")
    base = data["direct"]
    print("| Leg | runs | probes echoed | p50 ms (range) | p95 ms median (range) | p99 ms median (range) | added p95 vs same-rep direct: median (range) | 5 ms line |")
    print("|---|---|---|---|---|---|---|---|")
    for leg in LEGS:
        runs = data.get(leg, {})
        ms = {k: r["ms"] for k, r in runs.items() if r.get("ms")}
        echoed = sum(r["ms"]["n"] for r in runs.values() if r.get("ms"))
        total = sum(r["probes"] for r in runs.values())

        def agg(key: str) -> str:
            v = [m[key] for m in ms.values()]
            return f"{st.median(v):.1f} ({min(v):.1f} to {max(v):.1f})"

        if leg == "direct":
            added = "n/a"
            verdict = "n/a"
        else:
            diffs = [m["p95"] - base[k]["ms"]["p95"] for k, m in ms.items() if k in base and base[k].get("ms")]
            med = st.median(diffs)
            added = f"{med:+.1f} ({min(diffs):+.1f} to {max(diffs):+.1f})"
            verdict = "pass" if med <= 5 else "FAIL"
        print(f"| {leg} | {len(ms)} | {echoed}/{total} | {agg('p50')} | {agg('p95')} | {agg('p99')} | {added} | {verdict} |")
    loads = [r["load1_start"] for leg in data.values() for r in leg.values()]
    print(f"\nload1 over runs: {min(loads):.1f} to {max(loads):.1f}, median {st.median(loads):.1f}")


def rate(d: Path, phase: str, key: str) -> None:
    data = load(d, phase)
    for leg, runs in data.items():
        v = [r[key] for r in runs.values() if key in r]
        if v:
            print(f"{phase} {leg}: n={len(v)} median {st.median(v):.1f} range {min(v):.1f} to {max(v):.1f}")


if __name__ == "__main__":
    d = Path(sys.argv[1])
    flood(d)
