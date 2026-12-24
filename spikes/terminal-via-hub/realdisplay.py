"""SPIKE: a real luxd-display on its own Xvfb, attached to the terminal daemon.

    python realdisplay.py --leg relay|direct --out DIR [--restart] [--keep-down 3]

The Display's LUX_PTY_SOCKET is the Hub relay socket (leg relay) or the daemon's
own socket (leg direct).  Everything runs under a private HOME; xdotool and
screenshots address only this Xvfb display.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import bench  # noqa: E402
import stack  # noqa: E402

BIN = stack.BIN


class Rig:
    def __init__(self, leg: str, out: Path) -> None:
        self.leg, self.out = leg, out
        self.root = Path(f"/tmp/lxrd-{leg}")
        self.out.mkdir(parents=True, exist_ok=True)
        self.xdisplay = ""
        self.procs: list[subprocess.Popen[bytes]] = []
        self.state: dict = {}
        self.log: list[dict] = []

    def note(self, what: str, **kw: object) -> None:
        rec = {"t": round(time.monotonic(), 3), "what": what, "load": bench.load(), **kw}
        self.log.append(rec)
        print(json.dumps(rec), flush=True)

    # -- processes
    def start(self) -> None:
        self.state = stack.start(self.root)
        r, w = os.pipe()
        xv = subprocess.Popen(
            ["Xvfb", "-displayfd", str(w), "-screen", "0", "1280x800x24", "-nolisten", "tcp"],
            pass_fds=(w,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )  # fmt: skip
        os.close(w)
        self.procs.append(xv)
        self.xdisplay = ":" + os.read(r, 64).split()[0].decode()
        os.close(r)
        sock = self.state["relay_unix"] if self.leg == "relay" else self.state["pty_sock"]
        env = {**stack.env_for(self.root), "DISPLAY": self.xdisplay, "LUX_PTY_SOCKET": sock}
        log = (self.root / "display.log").open("wb")
        d = subprocess.Popen(
            ["nice", "-n", "5", str(BIN / "luxd-display"), "--socket",
             str(self.root / "run" / "display.sock")],
            env=env, cwd=self.root, stdout=log, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, start_new_session=True,
        )  # fmt: skip
        self.procs.append(d)
        self.display_pid = d.pid
        end = time.monotonic() + 40
        while not (self.root / "run" / "display.sock").is_socket():
            assert time.monotonic() < end, "display socket never appeared"
            time.sleep(0.1)
        self.note("up", xdisplay=self.xdisplay, pty_socket=sock, display_pid=d.pid)

    def stop(self) -> None:
        for p in self.procs:
            if p.poll() is None:
                p.terminate()
        for p in self.procs:
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
        stack.stop(self.root)

    # -- hub REST
    def hub(self, method: str, path: str, body: dict | None = None) -> str:
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.state['hub_port']}{path}",
            json.dumps(body).encode() if body else None,
            bench.HubProbe.HEADERS, method=method,
        )  # fmt: skip
        with urllib.request.urlopen(req, timeout=20) as f:
            return f.read().decode()

    def wait_linked(self) -> None:
        end = time.monotonic() + 40
        while time.monotonic() < end:
            try:
                out = self.hub("GET", "/display/link")
                if '"kind":"connected"' in out.replace(" ", ""):
                    self.note("linked", reply=out[:200])
                    return
            except OSError:
                pass
            time.sleep(0.3)
        raise SystemExit("display never linked")

    def make_session(self) -> str:
        sock = bench.connect(self.state, "direct" if self.leg == "direct" else "unix")
        v = bench.Viewer(sock)
        v.hello()
        name = v.new_session("spike")
        sock.close()
        return name

    def show_terminal(self, session: str) -> None:
        body = {"scene_id": "term", "elements": [
            {"kind": "terminal", "id": "shell", "session": session}]}  # fmt: skip
        self.hub("PUT", "/scenes/term", body)

    # -- x11
    def x(self, *argv: str) -> None:
        subprocess.run(argv, env={**os.environ, "DISPLAY": self.xdisplay}, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip

    def shot(self, name: str) -> Path:
        path = self.out / f"{self.leg}-{name}.png"
        self.x("import", "-window", "root", str(path))
        return path

    def shot_hash(self) -> str:
        r = subprocess.run(["import", "-window", "root", "-crop", "1280x700+0+60", "png:-"],
                           env={**os.environ, "DISPLAY": self.xdisplay},
                           capture_output=True, check=True)  # fmt: skip
        return hashlib.sha1(r.stdout).hexdigest()[:10]

    def type_line(self, text: str) -> None:
        self.x("xdotool", "type", "--delay", "20", text)
        self.x("xdotool", "key", "Return")

    def focus_terminal(self) -> None:
        self.x("xdotool", "mousemove", "300", "300", "click", "1")

    def sockets(self) -> list[str]:
        """Who is connected to the daemon socket and to the relay socket, by process."""
        r = subprocess.run(["ss", "-xpnH"], capture_output=True, text=True)
        rows = []
        for ln in r.stdout.splitlines():
            f = ln.split()
            if len(f) >= 8 and f[1] == "ESTAB":
                users = " ".join(f[8:]) if len(f) > 8 else ""
                rows.append((f[4], f[5], f[6], f[7], users))  # local, inode, peer, pinode
        owner = {inode: (local, users) for local, inode, _p, _pi, users in rows}
        out = []
        for local, inode, _peer, pinode, users in rows:
            if f"/lxrd-{self.leg}/pty/" not in local:
                continue
            who = owner.get(pinode, ("?", "?"))[1]
            pid = who.split("pid=")[1].split(",")[0] if "pid=" in who else ""
            try:
                cmd = " ".join(Path(f"/proc/{pid}/cmdline").read_bytes().decode().split("\0"))[-110:]
            except OSError:
                cmd = ""
            try:
                ppid = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1]
            except OSError:
                ppid = ""
            who = f"{who[:60]} ppid={ppid}"
            out.append(f"{Path(local).name} (served by {users.split('\"')[1] if users else '?'})"
                       f" <- client {who[:70]}")  # fmt: skip
        return sorted(out)

    def relay_stats(self) -> str:
        p = self.root / "hub-stats.txt"
        return p.read_text().splitlines()[-1] if p.exists() and p.stat().st_size else ""


def phase_basic(rig: Rig, marker: str) -> None:
    session = rig.make_session()
    rig.note("session", session=session)
    rig.show_terminal(session)
    time.sleep(2.5)
    rig.shot("1-before")
    rig.focus_terminal()
    time.sleep(0.5)
    s0 = rig.relay_stats()
    rig.type_line(f"echo {marker}-$((6*7)); seq 1 5")
    time.sleep(2)
    rig.shot("2-after-command")
    rig.note("evidence", relay_stats_before=s0, relay_stats_after=rig.relay_stats())
    rig.note("sockets", ss=rig.sockets())
    rig.session = session  # type: ignore[attr-defined]


def phase_restart(rig: Rig, hold: float) -> None:
    rig.focus_terminal()
    rig.type_line("n=0; while :; do n=$((n+1)); echo tick $n; sleep 1; done")
    time.sleep(3.5)
    rig.shot("3-ticking")
    changes: list[tuple[float, str]] = []
    stop = threading.Event()

    def watch() -> None:
        last = ""
        while not stop.is_set():
            h = rig.shot_hash()
            if h != last:
                changes.append((time.monotonic(), h))
                last = h

    t = threading.Thread(target=watch)
    t.start()
    time.sleep(2)
    res: dict = {}

    def restart() -> None:
        res.update(stack.restart_hub(rig.root, hold))

    t0 = time.monotonic()
    th = threading.Thread(target=restart)
    th.start()
    time.sleep(0.8)
    rig.note("typing during outage")
    rig.focus_terminal()
    rig.x("xdotool", "type", "--delay", "20", "OUTAGE1")
    rig.shot("4-hub-down")
    th.join()
    rig.note("hub back", **{k: v for k, v in res.items() if k != "t_up"}, since_kill=time.monotonic() - t0)
    rig.state = json.loads((rig.root / "state.json").read_text())
    time.sleep(6)
    rig.shot("5-hub-back")
    try:
        scenes = rig.hub("GET", "/scenes")
    except OSError as exc:
        scenes = f"error {exc}"
    rig.note("scenes after restart", scenes=scenes[:300])
    rig.x("xdotool", "key", "ctrl+c")
    time.sleep(1)
    rig.type_line("echo after-restart-$((6*7)); seq 100 103")
    time.sleep(2)
    rig.shot("6-final")
    stop.set()
    t.join()
    times = [c[0] for c in changes]
    gaps = [(round(b - a, 2), round(a - t0, 2)) for a, b in zip(times, times[1:], strict=False)]
    rig.note("screen changes", n=len(changes), restart_at=0.0, hub_up_t=round(res["t_up"] - t0, 2),
             max_gaps_s_at=sorted(gaps, reverse=True)[:5],
             changes_rel=[round(c - t0, 2) for c in times][:80])  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--leg", choices=["relay", "direct"], required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--restart", action="store_true")
    ap.add_argument("--keep-down", type=float, default=3.0)
    args = ap.parse_args()
    rig = Rig(args.leg, args.out)
    try:
        rig.start()
        rig.wait_linked()
        phase_basic(rig, "via-" + args.leg)
        if args.restart:
            phase_restart(rig, args.keep_down)
    finally:
        (args.out / f"{args.leg}-{'restart' if args.restart else 'basic'}.jsonl").write_text(
            "\n".join(json.dumps(r) for r in rig.log) + "\n")
        rig.stop()


if __name__ == "__main__":
    main()
