"""SPIKE: quiet keystroke round trip against luxd-pty with different select timeouts."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import stack  # noqa: E402

PY = str(HERE.parents[1] / ".venv" / "bin" / "python")
TICKS = {"5ms": "0.005", "0.5ms": "0.0005", "0.1ms": "0.0001"}
OUT = HERE / "results" / "tick"


def main() -> None:
    os.umask(0o077)
    root = Path("/tmp/lxtick")
    for d in ("home", "run", "pty"):
        (root / d).mkdir(mode=0o700, parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    procs: dict[str, subprocess.Popen[bytes]] = {}
    try:
        for name, t in TICKS.items():
            env = {**stack.env_for(root), "SPIKE_TICK": t}
            procs[name] = subprocess.Popen(
                ["nice", "-n", "5", PY, str(HERE / "tick_probe.py"), "--socket", str(root / "pty" / f"{name}.sock")],
                env=env, cwd=root, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, start_new_session=True)  # fmt: skip
            (root / f"{name}.json").write_text(json.dumps({"pty_sock": str(root / "pty" / f"{name}.sock")}))
        time.sleep(3)
        names = list(TICKS)
        for rep in range(3):
            k = rep % len(names)
            for name in names[k:] + names[:k]:
                out = OUT / f"quiet-{name}.jsonl"
                r = subprocess.run(
                    ["nice", "-n", "5", PY, str(HERE / "bench.py"), "latency", "--n", "1000",
                     "--state", str(root / f"{name}.json"), "--leg", "direct", "--out", str(out), "--run", str(rep)],
                    capture_output=True, text=True, check=False)  # fmt: skip
                print(name, rep, r.returncode, os.getloadavg()[0], flush=True)
    finally:
        for p in procs.values():
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGTERM)


main()
