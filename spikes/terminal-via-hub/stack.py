"""SPIKE: start/stop a private Hub (+relay) and luxd-pty; no Display, no operator state.

    python stack.py start ROOT      # prints JSON: sockets, ports, pids
    python stack.py stop ROOT
Everything lives under ROOT (under /tmp, short for AF_UNIX).  Every process runs
with HOME=ROOT/home and XDG_RUNTIME_DIR=ROOT/run, under nice.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

BIN = Path(__file__).resolve().parents[2] / ".venv" / "bin"


def env_for(root: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LUX_", "WAYLAND"))}
    env.update(
        HOME=str(root / "home"),
        XDG_RUNTIME_DIR=str(root / "run"),
        SHELL="/bin/sh",
        PS1="$ ",
        LUX_SOCKET=str(root / "run" / "display.sock"),
    )
    return env


def _spawn(root: Path, name: str, argv: list[str], extra: dict[str, str] | None) -> int:
    with (root / f"{name}.log").open("ab") as log:
        p = subprocess.Popen(
            ["nice", "-n", "5", *argv],
            env={**env_for(root), **(extra or {})},
            cwd=root,
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    return p.pid


def start(root: Path, host: str = "127.0.0.1") -> dict[str, object]:
    os.umask(0o077)  # Lux refuses group-writable ancestors
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.chmod(0o700)
    for d in ("home", "run", "pty"):
        (root / d).mkdir(mode=0o700, parents=True, exist_ok=True)
    env = env_for(root)
    pty_sock = root / "pty" / "d.sock"
    relay_unix = root / "pty" / "r.sock"
    relay_tcp_port = int(os.environ.get("RELAY_TCP_PORT", "0")) or 18443
    cert, key = root / "cert.pem", root / "key.pem"
    if not cert.exists():
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout",
             str(key), "-out", str(cert), "-days", "2", "-subj", "/CN=localhost",
             "-addext", f"subjectAltName=DNS:localhost,IP:127.0.0.1,IP:{host}"],
            check=True, capture_output=True,
        )  # fmt: skip
    blast_sock, blast_relay = root / "pty" / "b.sock", root / "pty" / "br.sock"
    pids: dict[str, int] = {}

    def spawn(name: str, argv: list[str], extra: dict[str, str] | None = None) -> None:
        pids[name] = _spawn(root, name, argv, extra)

    spawn("blaster", [sys.executable, str(Path(__file__).with_name("blaster.py")),
                      str(blast_sock)])  # fmt: skip
    spawn("pty", [str(BIN / "luxd-pty"), "--socket", str(pty_sock)])
    spawn("hub", [str(BIN / "luxd-hub"), "--host", host, "--port", "0"], hub_env(root, host))
    port_file = root / "home" / ".punt-labs" / "lux" / "hub.port"
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        if pty_sock.exists() and relay_unix.exists() and port_file.exists():
            if port_file.read_text().strip().isdigit():
                break
        time.sleep(0.1)
    else:
        raise SystemExit(f"stack did not come up; see logs in {root}")
    state = {
        "root": str(root),
        "pty_sock": str(pty_sock),
        "relay_unix": str(relay_unix),
        "host": host,
        "relay_tcp": relay_tcp_port,
        "blast_sock": str(blast_sock),
        "blast_relay_unix": str(blast_relay),
        "blast_relay_tcp": relay_tcp_port + 1,
        "cert": str(cert),
        "hub_port": int(port_file.read_text().strip()),
        "pids": pids,
    }
    (root / "state.json").write_text(json.dumps(state))
    return state


def hub_env(root: Path, host: str) -> dict[str, str]:
    pty_sock = root / "pty" / "d.sock"
    relay_unix = root / "pty" / "r.sock"
    relay_tcp_port = int(os.environ.get("RELAY_TCP_PORT", "0")) or 18443
    cert, key = root / "cert.pem", root / "key.pem"
    blast_sock, blast_relay = root / "pty" / "b.sock", root / "pty" / "br.sock"
    return {
            "LUX_SPIKE_RELAY_UPSTREAM": str(pty_sock),
            "LUX_SPIKE_RELAY_UNIX": str(relay_unix),
            "LUX_SPIKE_RELAY_TCP": f"{host}:{relay_tcp_port}",
            "LUX_SPIKE_BLAST_UPSTREAM": str(blast_sock),
            "LUX_SPIKE_BLAST_UNIX": str(blast_relay),
            "LUX_SPIKE_BLAST_TCP": f"{host}:{relay_tcp_port + 1}",
            "LUX_SPIKE_RELAY_CERT": str(cert),
            "LUX_SPIKE_RELAY_KEY": str(key),
            "LUX_SPIKE_RELAY_STATS": str(root / "hub-stats.txt"),
            **(
                {"LUX_SPIKE_RELAY_BUF": os.environ["LUX_SPIKE_RELAY_BUF"]}
                if "LUX_SPIKE_RELAY_BUF" in os.environ
                else {}
            ),
    }


def restart_hub(root: Path, hold: float = 0.0) -> dict[str, object]:
    """Kill only the Hub (SIGTERM, then wait) and start a new one; return timings."""
    state = json.loads((root / "state.json").read_text())
    pid = state["pids"]["hub"]
    port_file = root / "home" / ".punt-labs" / "lux" / "hub.port"
    t0 = time.monotonic()
    if _mine(root, pid):
        os.killpg(pid, signal.SIGKILL)
    while _mine(root, pid):
        time.sleep(0.01)
    t_down = time.monotonic()
    port_file.unlink(missing_ok=True)
    time.sleep(hold)
    host = state["host"]
    state["pids"]["hub"] = _spawn(
        root, "hub", [str(BIN / "luxd-hub"), "--host", host, "--port", "0"], hub_env(root, host)
    )
    while not (port_file.exists() and port_file.read_text().strip().isdigit()):
        time.sleep(0.02)
    state["hub_port"] = int(port_file.read_text().strip())
    (root / "state.json").write_text(json.dumps(state))
    return {"killed_s": t_down - t0, "up_s": time.monotonic() - t_down, "t_up": time.monotonic()}


def _mine(root: Path, pid: int) -> bool:
    """True when ``pid`` is a live process whose cwd is ``root`` (we set it)."""
    try:
        return Path(f"/proc/{pid}/cwd").readlink() == root
    except OSError:
        return False


def stop(root: Path) -> None:
    state = json.loads((root / "state.json").read_text())
    for name, pid in state["pids"].items():
        if _mine(root, pid):
            os.killpg(pid, signal.SIGTERM)
        else:
            print(f"not signalling {name} pid {pid}: gone or not in {root}")
    time.sleep(1.5)
    for pid in state["pids"].values():
        if _mine(root, pid):
            os.killpg(pid, signal.SIGKILL)


if __name__ == "__main__":
    cmd, root = sys.argv[1], Path(sys.argv[2])
    if cmd == "start":
        print(json.dumps(start(root, sys.argv[3] if len(sys.argv) > 3 else "127.0.0.1")))
    else:
        stop(root)
