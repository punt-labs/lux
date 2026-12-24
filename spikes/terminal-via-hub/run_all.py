"""SPIKE: interleaved A/B/A/B driver.  usage: run_all.py STATE PHASE [REPS]

Phases run one at a time (never together: they would disturb each other).
Each rep runs every leg once, in a rotating order, so no leg always goes first.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEGS = ["direct", "unix", "tls"]

PHASES: dict[str, list[list[str]]] = {
    "latency_quiet": [["latency", "--n", "2000"]],
    "latency_flood": [["latency", "--n", "500", "--flood"]],
    "throughput": [["throughput", "--megabytes", "200"]],
    "attach_empty": [["attach", "--n", "30"]],
    "attach_history": [["attach", "--n", "30", "--history"]],
    "ceiling": [["ceiling", "--megabytes", "2000"]],
    "input_1mb": [["inthru", "--megabytes", "1", "--window"]],
    "input_10mb": [["inthru", "--megabytes", "10", "--window"]],
    "input_burst1": [["inthru", "--megabytes", "1"]],
    "input_burst10": [["inthru", "--megabytes", "10"]],
    "keyrate_30": [["keyrate", "--rate", "30", "--seconds", "20"]],
    "keyrate_100": [["keyrate", "--rate", "100", "--seconds", "20"]],
    "keyrate_500": [["keyrate", "--rate", "500", "--seconds", "20"]],
    "keyrate_1000": [["keyrate", "--rate", "1000", "--seconds", "20"]],
    "hub_idle": [["hubidle", "--seconds", "20"]],
    "hub_flood1": [["many1", "--seconds", "25", "--latency"]],
    "hub_flood8": [["many8", "--seconds", "25", "--latency"]],
}


def main() -> None:
    state = sys.argv[1]
    reps = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    for token in sys.argv[2].split(","):
        phase, _, n = token.partition(":")
        run_phase(state, phase, int(n) if n else reps)


def run_phase(state: str, phase: str, reps: int) -> None:
    legs = LEGS if phase.startswith(("latency", "throughput", "input", "keyrate", "ceiling")) else LEGS[:2]
    if phase.startswith("attach"):
        legs = LEGS
    out = HERE / "results" / os.environ.get("RESULTS_SUBDIR", "") / f"{phase}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    py = str(HERE.parents[1] / ".venv" / "bin" / "python")
    for rep in range(reps):
        order = legs[rep % len(legs) :] + legs[: rep % len(legs)]
        for leg in order:
            for cmd in PHASES[phase]:
                argv = ["nice", "-n", "5", py, str(HERE / "bench.py"), *cmd,
                        "--state", state, "--leg", leg, "--out", str(out),
                        "--run", str(rep)]  # fmt: skip
                r = subprocess.run(argv, capture_output=True, text=True, check=False)
                if r.returncode:
                    print(f"FAILED {phase} {leg} rep {rep}: {r.stderr[-600:]}", flush=True)
                else:
                    print(f"ok {phase} {leg} rep {rep}", flush=True)


if __name__ == "__main__":
    main()
