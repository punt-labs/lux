"""SPIKE: flood keystroke latency, direct vs the relay at three buffer sizes.

    python run_buf.py PHASE REPS     # PHASE: flood | ceiling | throughput

Three private stacks (relay buffer default, 16 KiB, 4 KiB) run side by side and idle
except for the leg under test.  Each rep runs every leg once, in a rotating order.
The direct leg uses the default-buffer stack's daemon (the daemon is identical in all).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import stack  # noqa: E402

STACKS = {"default": None, "16k": 16384, "4k": 4096}
PY = str(HERE.parents[1] / ".venv" / "bin" / "python")
OUT = HERE / "results" / "flood-buf"


def up() -> dict[str, Path]:
    roots: dict[str, Path] = {}
    for i, (label, buf) in enumerate(STACKS.items()):
        root = Path(f"/tmp/lxbuf-{label}")
        os.environ["RELAY_TCP_PORT"] = str(18500 + 10 * i)
        if buf:
            os.environ["LUX_SPIKE_RELAY_BUF"] = str(buf)
        else:
            os.environ.pop("LUX_SPIKE_RELAY_BUF", None)
        stack.start(root)
        roots[label] = root
    return roots


def run(phase: str, reps: int, roots: dict[str, Path]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    legs = [("direct", "default"), ("unix", "default"), ("unix", "16k"), ("unix", "4k")]
    if phase == "ceiling":
        legs = [("unix", "default"), ("unix", "16k"), ("unix", "4k")]
    cmd = {
        "flood": ["latency", "--n", "500", "--flood", "--lost-timeout", os.environ.get("LOST", "2.0")],
        "ceiling": ["ceiling", "--megabytes", "2000"],
        "throughput": ["throughput", "--megabytes", "200"],
    }[phase]
    for rep in range(reps):
        k = rep % len(legs)
        for leg, label in legs[k:] + legs[:k]:
            name = "direct" if leg == "direct" else f"unix-{label}"
            out = OUT / f"{phase}-{name}.jsonl"
            argv = ["nice", "-n", "5", PY, str(HERE / "bench.py"), *cmd,
                    "--state", str(roots[label] / "state.json"), "--leg", leg,
                    "--out", str(out), "--run", str(rep)]  # fmt: skip
            r = subprocess.run(argv, capture_output=True, text=True, check=False)
            print(json.dumps({"rep": rep, "leg": name, "rc": r.returncode,
                              "load": os.getloadavg()[0], "err": r.stderr[-300:]}), flush=True)  # fmt: skip


if __name__ == "__main__":
    roots = up()
    try:
        run(sys.argv[1], int(sys.argv[2]), roots)
    finally:
        for root in roots.values():
            stack.stop(root)
