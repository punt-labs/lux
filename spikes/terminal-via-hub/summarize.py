"""SPIKE: turn results/*.jsonl into markdown tables (median over reps, plus ranges).

    python summarize.py > results/summary.md
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path

import sys

RESULTS = Path(__file__).resolve().parent / "results" / (sys.argv[1] if len(sys.argv) > 1 else "")
LEGS = ["direct", "unix", "tls"]


def rows(name: str) -> list[dict]:
    path = RESULTS / f"{name}.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def by_leg(recs: list[dict]) -> dict[str, list[dict]]:
    return {leg: [r for r in recs if r["leg"] == leg] for leg in LEGS}


def med(xs: list[float]) -> str:
    return f"{statistics.median(xs):.2f}" if xs else "-"


def rng(xs: list[float]) -> str:
    return f"{min(xs):.1f}-{max(xs):.1f}" if xs else "-"


def loads(recs: list[dict]) -> str:
    return rng([r["load1_start"] for r in recs])


def table(title: str, header: list[str], body: list[list[str]]) -> None:
    print(f"\n### {title}\n")
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    for row in body:
        print("| " + " | ".join(row) + " |")


def failed(recs: list[dict]) -> str:
    n = sum(1 for r in recs if "failed" in r)
    return f"{n}/{len(recs)}"


def latency(name: str, title: str) -> None:
    body = []
    for leg, recs in by_leg(rows(name)).items():
        ok = [r for r in recs if "ms" in r]
        body.append([leg, str(len(ok)), failed(recs)]
                    + [med([r["ms"][k] for r in ok]) for k in ("p50", "p95", "p99")]
                    + [rng([r["ms"]["p95"] for r in ok]), loads(recs)])  # fmt: skip
    table(title, ["leg", "runs", "failed", "p50 ms", "p95 ms", "p99 ms",
                  "p95 range", "load1 range"], body)  # fmt: skip


def throughput() -> None:
    body = []
    for leg, recs in by_leg(rows("throughput")).items():
        ok = [r for r in recs if "bytes" in r]
        body.append([leg, str(len(ok)), failed(recs),
                     med([r["seconds"] for r in ok]),
                     med([r["bytes"] / 1e6 for r in ok]),
                     med([r["mb_per_s"] for r in ok]),
                     med([r["resets"] for r in ok]),
                     med([r["drain_ms"] for r in ok]), loads(recs)])  # fmt: skip
    table("2. Output throughput, 200 MB flood (real daemon)",
          ["leg", "runs", "failed", "seconds to marker", "MB delivered of ~210",
           "MB/s delivered", "snapshot resets", "drain ms", "load1 range"], body)  # fmt: skip


def ceiling() -> None:
    body = []
    for leg, recs in by_leg(rows("ceiling")).items():
        ok = [r for r in recs if "bytes" in r]
        body.append([leg, str(len(ok)), failed(recs),
                     med([r["mb_per_s"] for r in ok]),
                     med([r["viewer_cpu_s"] for r in ok]),
                     med([r["hub_cpu_s"] for r in ok]),
                     med([r["hub_max_buffered"] / 1024 for r in ok]), loads(recs)])  # fmt: skip
    table("2b. Relay ceiling, 2000 MB from a synthetic upstream",
          ["leg", "runs", "failed", "MB/s", "viewer CPU s", "Hub CPU s",
           "Hub max buffered KiB", "load1 range"], body)  # fmt: skip


def attach() -> None:
    body = []
    for name, label in (("attach_empty", "empty"), ("attach_history", "10,000 lines")):
        for leg, recs in by_leg(rows(name)).items():
            ok = [r for r in recs if "ms" in r]
            body.append([label, leg, str(len(ok)), failed(recs)]
                        + [med([r["ms"][k] for r in ok]) for k in ("p50", "p95")]
                        + [med([r["snapshot_bytes"] / 1024 for r in ok]), loads(recs)])  # fmt: skip
    table("3. Attach to adopted snapshot (30 attaches per run)",
          ["screen", "leg", "runs", "failed", "p50 ms", "p95 ms",
           "snapshot KiB", "load1 range"], body)  # fmt: skip


def hub() -> None:
    body = []
    for name, label in (("hub_idle", "idle"), ("hub_flood1", "1 terminal flood"),
                        ("hub_flood8", "8 terminals flood")):  # fmt: skip
        for leg, recs in by_leg(rows(name)).items():
            ok = [r for r in recs if "show_ms" in r]
            if not ok:
                continue
            row = [label, leg, str(len(ok)), failed(recs)]
            for key in ("show_ms", "ping_ms"):
                row += [med([r[key]["p50"] for r in ok]), med([r[key]["p95"] for r in ok])]
            floods = [r for r in ok if "flood_mb_per_s" in r]
            row += [med([r["hub_cpu_pct"] for r in ok]),
                    med([(r["hub_rss_end"] - r["hub_rss_start"]) / 1e6 for r in ok]),
                    med([r["flood_mb_per_s"] for r in floods]) if floods else "-",
                    med([r["echo_ms"]["p95"] for r in floods if r.get("echo_ms")])
                    if floods else "-", loads(recs)]  # fmt: skip
            body.append(row)
    table("4 and 5. Cost to the Hub (unrelated REST operations while terminals flood)",
          ["scenario", "leg", "runs", "failed", "show p50", "show p95", "ping p50",
           "ping p95", "Hub CPU %", "Hub RSS growth MB", "flood MB/s",
           "echo p95 ms", "load1 range"], body)  # fmt: skip


def inthru() -> None:
    body = []
    for name in ("input_1mb", "input_10mb", "input_burst1", "input_burst10"):
        for leg, recs in by_leg(rows(name)).items():
            if not recs:
                continue
            ok = [r for r in recs if r.get("done") and r.get("sha_ok")]
            bad = [r for r in recs if not (r.get("done") and r.get("sha_ok"))]
            errs = sorted({(r.get("error") or r.get("failed") or "no marker")[:50]
                           for r in bad})  # fmt: skip
            body.append([name, leg, str(len(recs)), str(len(ok)),
                         med([r["sink_mb_per_s"] for r in ok if r.get("sink_mb_per_s")]),
                         med([r["seconds"] for r in ok]),
                         "; ".join(errs) or "-", loads(recs)])  # fmt: skip
    table("7a. Input paste (hash checked at both ends)",
          ["case", "leg", "runs", "intact", "sink MB/s", "seconds", "failures",
           "load1 range"], body)  # fmt: skip


def keyrate() -> None:
    body = []
    for rate in (30, 100, 500, 1000):
        for leg, recs in by_leg(rows(f"keyrate_{rate}")).items():
            ok = [r for r in recs if "ms" in r and r["ms"]]
            if not ok:
                continue
            body.append([str(rate), leg, str(len(ok)),
                         med([r["delivered_per_s"] for r in ok]),
                         str(all(r["in_order"] for r in ok)),
                         str(sum(r["sent"] - r["received"] for r in ok)),
                         med([r["ms"]["p50"] for r in ok]),
                         med([r["ms"]["p95"] for r in ok]),
                         med([r["ms"]["p99"] for r in ok]), loads(recs)])  # fmt: skip
    table("7b. Keystroke rate (20 s per run)",
          ["sent/s", "leg", "runs", "delivered/s", "in order", "bytes lost",
           "p50 ms", "p95 ms", "p99 ms", "load1 range"], body)  # fmt: skip


def main() -> None:
    print("# Summary of results (medians over interleaved reps)")
    latency("latency_quiet", "1a. Keystroke round trip, quiet (2000 keystrokes per run)")
    latency("latency_flood", "1b. Keystroke round trip while the program floods output")
    throughput()
    ceiling()
    attach()
    hub()
    inthru()
    keyrate()


if __name__ == "__main__":
    main()
