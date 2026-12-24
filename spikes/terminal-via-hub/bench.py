"""SPIKE: a headless Display-leg viewer speaking the real stream protocol.

It does what the Display's RemotePool/RemoteSession do (hello, new, attach,
snapshot adoption via SnapshotTransfer, per-frame CREDIT acks, input DATA
frames) with no ImGui.  ``--leg`` picks the path under test:

    direct  luxd-pty's Unix socket (today)
    unix    the Hub relay, Unix leg
    tls     the Hub relay, TCP+TLS on loopback

Modes: latency, throughput, attach, hubcost, many.  Each appends one JSON line
to --out with the load average and the run's parameters.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import select
import socket
import ssl
import statistics
import struct
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from punt_lux.terminal.transfer import SnapshotTransfer
from punt_lux.terminal.hello_versions import HelloVersions
from punt_lux.wire.stream.control import ControlCodec, NewRequest
from punt_lux.wire.stream.frames import Frame, FrameDecoder, FrameKind
from punt_lux.wire.stream.replies import FailureReply, ReplyCodec, SuccessReply
from punt_lux.wire.stream.session_requests import KillRequest, ListRequest
from punt_lux.wire.stream.attach import AttachRequest

FLOOD_LINE = "x" * 78
PROBE = b"Q"


def load() -> float:
    return os.getloadavg()[0]


def connect(state: dict, leg: str, *, blast: bool = False) -> socket.socket:
    host = state.get("host", "127.0.0.1")
    if leg == "tls":
        ctx = ssl.create_default_context(cafile=state["cert"])
        port = state["blast_relay_tcp"] if blast else state["relay_tcp"]
        raw = socket.create_connection((host, port))
        raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return ctx.wrap_socket(raw, server_hostname=state.get("tls_name", "localhost"))
    if leg == "direct":
        path = state["blast_sock"] if blast else state["pty_sock"]
    else:
        path = state["blast_relay_unix"] if blast else state["relay_unix"]
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(path)
    return s


class Viewer:
    """One connection; many sessions multiplexed on it, like the Display."""

    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock
        self.dec = FrameDecoder()
        self._ids = iter(range(1, 1 << 30))
        self.replies: dict[int, object] = {}
        self.transfers: dict[int, SnapshotTransfer] = {}  # channel -> transfer
        self.pending_attach: dict[int, str] = {}  # request id -> session name
        self.ready: dict[str, int] = {}  # session name -> channel
        self.on_data: dict[int, list[bytes]] = {}
        self.data_hook = None  # (channel, payload, t_ns) -> None
        self.bytes_in = 0
        self.snapshot_bytes = 0
        self.resets = 0

    def send(self, frame: Frame) -> None:
        self.sock.sendall(frame.encode())

    def control(self, request) -> int:
        self.send(Frame(0, FrameKind.DATA, ControlCodec.encode(request)))
        return request.request_id

    def next_id(self) -> int:
        return next(self._ids)

    def hello(self) -> None:
        rid = self.next_id()
        self.control(HelloVersions.current().hello(rid))
        reply = self.wait_reply(rid)
        assert isinstance(reply, SuccessReply), reply

    def wait_reply(self, rid: int, timeout: float = 30.0):
        end = time.monotonic() + timeout
        while rid not in self.replies:
            self.poll(max(0.0, end - time.monotonic()))
            if time.monotonic() > end:
                raise TimeoutError(f"no reply to {rid}")
        return self.replies.pop(rid)

    def new_session(self, label: str = "") -> str:
        rid = self.next_id()
        self.control(NewRequest(rid, label=label, cols=80, rows=24))
        reply = self.wait_reply(rid)
        assert isinstance(reply, SuccessReply), reply
        return str(reply.result["session"])

    def attach(self, session: str) -> float:
        """Attach and return seconds from request to adopted snapshot."""
        rid = self.next_id()
        t0 = time.perf_counter()
        self.pending_attach[rid] = session
        self.control(AttachRequest(rid, session, "", 80, 24))
        end = time.monotonic() + 60
        while session not in self.ready:
            self.poll(5.0)
            if time.monotonic() > end:
                raise TimeoutError(f"attach of {session} not adopted in 60 s")
        return time.perf_counter() - t0

    def kill(self, session: str) -> None:
        rid = self.next_id()
        self.control(KillRequest(rid, session))
        self.wait_reply(rid)

    def poll(self, timeout: float) -> None:
        if not select.select([self.sock], [], [], timeout)[0] and not (
            isinstance(self.sock, ssl.SSLSocket) and self.sock.pending()
        ):
            return
        data = self.sock.recv(64 * 1024)
        t_ns = time.perf_counter_ns()
        if not data:
            raise EOFError("peer closed")
        self.bytes_in += len(data)
        for frame in self.dec.feed(data):
            self._frame(frame, t_ns)

    def _frame(self, frame: Frame, t_ns: int) -> None:
        if frame.channel == 0:
            reply = ReplyCodec.decode(frame.payload)
            name = self.pending_attach.pop(reply.request_id, None)
            if name is None:
                self.replies[reply.request_id] = reply
                return
            assert isinstance(reply, SuccessReply), reply
            transfer = SnapshotTransfer(name)
            transfer.begin(dict(reply.result))
            self.transfers[transfer.channel] = transfer
            return
        ch = frame.channel
        if frame.kind is FrameKind.SNAPSHOT_START:
            self.resets += 1
            self.transfers[ch].begin(json.loads(frame.payload.decode()))
            return
        if frame.kind is FrameKind.SNAPSHOT:
            self.snapshot_bytes += len(frame.payload)
            transfer = self.transfers[ch]
            native = transfer.feed(frame.payload)
            self._credit(ch, len(frame.payload))
            if native is not None:
                self.ready[transfer._name] = ch
            return
        if frame.kind is FrameKind.DATA:
            self._credit(ch, len(frame.payload))
            if self.data_hook:
                self.data_hook(ch, frame.payload, t_ns)

    def _credit(self, ch: int, n: int) -> None:
        self.send(Frame(ch, FrameKind.CREDIT, struct.pack("<I", n)))

    def type(self, ch: int, data: bytes) -> None:
        self.send(Frame(ch, FrameKind.DATA, data))


def open_session(state: dict, leg: str, label: str = "") -> tuple[Viewer, str, int]:
    v = Viewer(connect(state, leg))
    v.hello()
    name = v.new_session(label)
    v.attach(name)
    return v, name, v.ready[name]


def meta(args: argparse.Namespace, **extra: object) -> dict:
    return {"mode": args.mode, "leg": args.leg, "run": args.run, "t": time.time(),
            "load1_start": load(), **extra}  # fmt: skip


def emit(args: argparse.Namespace, rec: dict) -> None:
    rec["load1_end"] = load()
    with Path(args.out).open("a") as f:
        f.write(json.dumps(rec) + "\n")
    print(json.dumps(rec))


def shell_setup(v: Viewer, ch: int, command: str, settle: float = 0.5) -> None:
    v.type(ch, command.encode() + b"\n")
    end = time.monotonic() + settle
    while time.monotonic() < end:
        v.poll(0.05)


def pcts(xs: list[float]) -> dict[str, float]:
    s = sorted(xs)
    q = lambda p: s[min(len(s) - 1, int(p * len(s)))]  # noqa: E731
    return {"p50": q(0.50), "p95": q(0.95), "p99": q(0.99), "max": s[-1],
            "mean": statistics.fmean(s), "n": len(s)}  # fmt: skip


def run_latency(args: argparse.Namespace, state: dict) -> None:
    v, name, ch = open_session(state, args.leg)
    flood = args.flood
    cmd = "stty raw -echo; "
    if flood:
        cmd += f"(yes {FLOOD_LINE} &); "
    cmd += "exec cat"
    shell_setup(v, ch, cmd, settle=1.0)
    waiting: list[int] = []  # t_ns of the probe being waited on
    echoed: list[int] = []

    def hook(c: int, payload: bytes, t_ns: int) -> None:
        if c == ch and waiting and PROBE in payload:
            echoed.append(t_ns - waiting.pop())

    v.data_hook = hook
    lat: list[float] = []
    lost = 0
    for _i in range(args.n):
        waiting.append(time.perf_counter_ns())
        v.type(ch, PROBE)
        deadline = time.monotonic() + (args.lost_timeout if flood else 20.0)
        while waiting and time.monotonic() < deadline:
            v.poll(0.2)
        if waiting:
            # Under flood the daemon may replace skipped output with a snapshot,
            # so the echo byte is never delivered as DATA: count it, move on.
            waiting.clear()
            lost += 1
            continue
        lat.append(echoed[-1] / 1e6)
        if flood:
            time.sleep(0.002)
    v.data_hook = None
    v.kill(name)
    emit(args, meta(args, flood=flood, ms=pcts(lat) if lat else None, lost=lost,
                    probes=args.n, bytes_in=v.bytes_in, resets=v.resets))  # fmt: skip


def run_throughput(args: argparse.Namespace, state: dict) -> None:
    v, name, ch = open_session(state, args.leg)
    root = Path(state["root"])
    stamp = root / f"done-{args.leg}-{args.run}"
    total = args.megabytes * 1024 * 1024
    got = [0]
    seen: list[int] = []
    last = [0]  # wall-clock ns of the last DATA frame
    tail = bytearray()

    def hook(c: int, payload: bytes, t_ns: int) -> None:
        got[0] += len(payload)
        last[0] = time.time_ns()
        tail.extend(payload)
        del tail[:-64]
        if b"ENDMARK" in tail and not seen:
            seen.append(last[0])

    v.data_hook = hook
    cmd = (f"head -c {total} /dev/zero | tr '\\0' 'x'; "
           f"date +%s%N > {stamp}; echo END''MARK")  # fmt: skip
    t0 = time.perf_counter()
    t0_wall = time.time_ns()
    v.type(ch, cmd.encode() + b"\n")
    end = time.monotonic() + 240
    # Done when the program has finished and the viewer has gone quiet: the
    # marker text itself can be absorbed into a snapshot, so it is not required.
    while time.monotonic() < end:
        v.poll(0.2)
        if stamp.exists() and last[0] and time.time_ns() - last[0] > 300_000_000:
            break
    if not stamp.exists():
        raise TimeoutError(f"program did not finish; {got[0]} bytes seen")
    seen = seen or [last[0]]
    dt = (last[0] - t0_wall) / 1e9  # until the last byte reached the viewer
    done_ns = int(stamp.read_text())
    v.data_hook = None
    v.kill(name)
    emit(args, meta(args, bytes=got[0], seconds=dt, resets=v.resets,
                    snapshot_bytes=v.snapshot_bytes, mb_per_s=got[0] / dt / 1e6,
                    drain_ms=max(0, last[0] - done_ns) / 1e6, marker_seen=bool(tail.endswith(b'ENDMARK\r\n') or b'ENDMARK' in tail),
                    program_done_after_s=(done_ns - t0_wall) / 1e9))  # fmt: skip


def run_attach(args: argparse.Namespace, state: dict) -> None:
    owner = Viewer(connect(state, "direct"))  # always create via the daemon
    owner.hello()
    name = owner.new_session("att")
    owner.attach(name)
    ch = owner.ready[name]
    if args.history:
        done = []

        def hook(c: int, payload: bytes, t_ns: int) -> None:
            if b"HISTDONE" in payload:
                done.append(1)

        owner.data_hook = hook
        owner.type(ch, b"seq 1 10000; echo HIST''DONE\n")
        end = time.monotonic() + 60
        while not done and time.monotonic() < end:
            owner.poll(0.5)
        owner.data_hook = None
    times: list[float] = []
    snap: list[int] = []
    for _ in range(args.n):
        v = Viewer(connect(state, args.leg))
        v.hello()
        if args.leg != "direct":
            pass
        times.append(v.attach(name) * 1000)
        snap.append(v.snapshot_bytes)
        v.sock.close()
        time.sleep(0.05)
    owner.kill(name)
    emit(args, meta(args, history=args.history, ms=pcts(times), snapshot_bytes=snap[0]))


class HubProbe:
    """Unrelated Hub operations over REST: scene show (PUT) and a ping stand-in."""

    HEADERS = {"content-type": "application/json", "X-Lux-Client-Kind": "cli",
               "X-Lux-Client-Name": "spike", "X-Lux-Client-Host": "h",
               "X-Lux-Client-Repo": "/tmp", "X-Lux-Client-Agent": "a"}  # fmt: skip

    def __init__(self, port: int, host: str = "127.0.0.1") -> None:
        self.base = f"http://{host}:{port}"

    def call(self, method: str, path: str, body: dict | None = None) -> float:
        data = json.dumps(body).encode() if body else None
        req = urllib.request.Request(self.base + path, data, self.HEADERS, method=method)
        t0 = time.perf_counter()
        with urllib.request.urlopen(req, timeout=30) as f:
            f.read()
        return (time.perf_counter() - t0) * 1000

    def show(self, i: int) -> float:
        body = {"scene_id": "probe", "elements": [
            {"kind": "text", "id": "t", "content": f"tick {i}"}]}  # fmt: skip
        return self.call("PUT", "/scenes/probe", body)

    def ping(self) -> float:
        return self.call("GET", "/display/link")


def probe_loop(port: int, seconds: float, out: dict, host: str = "127.0.0.1") -> None:
    hp = HubProbe(port, host)
    shows, pings = [], []
    end = time.monotonic() + seconds
    i = 0
    while time.monotonic() < end:
        shows.append(hp.show(i))
        pings.append(hp.ping())
        i += 1
        time.sleep(0.02)
    out["show"], out["ping"] = shows, pings


def hub_stats(root: Path) -> tuple[float, int]:
    """Hub process CPU seconds and RSS bytes; zeros when the Hub is on another host."""
    try:
        last = (root / "hub-stats.txt").read_text().splitlines()[-1].split()
    except (OSError, IndexError):
        return 0.0, 0
    return float(last[1]), int(last[2])


def run_many(args: argparse.Namespace, state: dict, *, count: int) -> None:
    """``count`` terminals flood on one connection while Hub operations are probed.

    count=1 is the single-terminal flood (measurement 4); count=8 is measurement 5.
    A probe terminal measures keystroke latency under the same flood when
    ``--latency`` is set.
    """
    root = Path(state["root"])
    v = Viewer(connect(state, args.leg))
    v.hello()
    names, chans = [], []
    for k in range(count):
        n = v.new_session(f"f{k}")
        v.attach(n)
        names.append(n)
        chans.append(v.ready[n])
    probe_ch = chans[0]
    for ch in chans:
        # raw cat on every terminal; a backgrounded yes floods each one.
        v.type(ch, f"stty raw -echo; (yes {FLOOD_LINE} &); exec cat\n".encode())
    end = time.monotonic() + 1.5
    while time.monotonic() < end:
        v.poll(0.05)
    out: dict = {}
    # A separate process, so the viewer's own CPU use cannot inflate the numbers.
    th = subprocess.Popen(
        [sys.executable, __file__, "hubprobe", "--state", args.state, "--out",
         os.devnull, "--seconds", str(args.seconds)],
        stdout=subprocess.PIPE, text=True)  # fmt: skip
    cpu0, rss0 = hub_stats(root)
    t0 = time.monotonic()
    got0 = v.bytes_in
    waiting: list[int] = []
    echoed: list[float] = []

    def hook(c: int, payload: bytes, t_ns: int) -> None:
        if c == probe_ch and waiting and PROBE in payload:
            echoed.append((t_ns - waiting.pop()) / 1e6)

    v.data_hook = hook
    sent_at = 0.0
    lost = 0
    while th.poll() is None:
        if waiting and time.monotonic() - sent_at > 2.0:
            waiting.clear()  # absorbed into a snapshot; count it and go on
            lost += 1
        if args.latency and not waiting:
            waiting.append(time.perf_counter_ns())
            sent_at = time.monotonic()
            v.type(probe_ch, PROBE)
        v.poll(0.01)
    out = json.loads(th.stdout.read())
    elapsed = time.monotonic() - t0
    cpu1, rss1 = hub_stats(root)
    flood_mb_s = (v.bytes_in - got0) / elapsed / 1e6
    v.data_hook = None
    for n in names:
        v.kill(n)
    emit(args, meta(args, terminals=count, seconds=elapsed, flood_mb_per_s=flood_mb_s,
                    show_ms=pcts(out["show"]), ping_ms=pcts(out["ping"]),
                    echo_ms=pcts(echoed) if echoed else None, echo_lost=lost, echo_n=len(echoed),
                    hub_cpu_s=cpu1 - cpu0, hub_cpu_pct=(cpu1 - cpu0) / elapsed * 100,
                    hub_rss_start=rss0, hub_rss_end=rss1))  # fmt: skip


def run_hubprobe(args: argparse.Namespace, state: dict) -> None:
    out: dict = {}
    probe_loop(state["hub_port"], args.seconds, out, state.get("host", "127.0.0.1"))
    print(json.dumps(out))


def run_hubidle(args: argparse.Namespace, state: dict) -> None:
    root = Path(state["root"])
    out: dict = {}
    cpu0, rss0 = hub_stats(root)
    t0 = time.monotonic()
    probe_loop(state["hub_port"], args.seconds, out, state.get("host", "127.0.0.1"))
    el = time.monotonic() - t0
    cpu1, rss1 = hub_stats(root)
    emit(args, meta(args, seconds=el, show_ms=pcts(out["show"]), ping_ms=pcts(out["ping"]),
                    hub_cpu_s=cpu1 - cpu0, hub_cpu_pct=(cpu1 - cpu0) / el * 100,
                    hub_rss_start=rss0, hub_rss_end=rss1))  # fmt: skip


def cleanup(state: dict) -> None:
    """Kill every session a previous (possibly failed) run left in the daemon."""
    try:
        v = Viewer(connect(state, "direct"))
    except OSError:
        return  # the daemon is on another host: nothing local to clean
    v.hello()
    rid = v.next_id()
    v.control(ListRequest(rid))
    reply = v.wait_reply(rid)
    for row in reply.result.get("sessions", []):
        v.kill(row["session"])
    v.sock.close()
    time.sleep(0.3)


def run_ceiling(args: argparse.Namespace, state: dict) -> None:
    """Relay ceiling: a synthetic upstream, no emulator, no shell, no frame decode."""
    root = Path(state["root"])
    s = connect(state, args.leg, blast=True)
    total = args.megabytes * 1024 * 1024
    cpu0, _ = hub_stats(root)
    p0, t0, got = time.process_time(), time.perf_counter(), 0
    while got < total:
        data = s.recv(1 << 20)
        if not data:
            raise EOFError("blaster closed")
        got += len(data)
    dt = time.perf_counter() - t0
    vcpu = time.process_time() - p0
    s.close()
    time.sleep(1.0)  # let the stats file catch up
    cpu1, rss = hub_stats(root)
    emit(args, meta(args, bytes=got, seconds=dt, mb_per_s=got / dt / 1e6,
                    viewer_cpu_s=vcpu, hub_cpu_s=cpu1 - cpu0, hub_rss=rss,
                    hub_max_buffered=hub_max_buffered(root)))  # fmt: skip


def hub_max_buffered(root: Path) -> int:
    try:
        return int((root / "hub-stats.txt").read_text().splitlines()[-1].split()[6])
    except (OSError, IndexError):
        return 0


def run_inthru(args: argparse.Namespace, state: dict) -> None:
    """Paste ``--megabytes`` MB into a program reading raw stdin; hash both ends."""
    v, name, ch = open_session(state, args.leg)
    root = Path(state["root"])
    total = int(args.megabytes * 1000 * 1000)
    out = root / f"sink-{args.leg}-{args.run}-{args.megabytes}-{args.window}.json"
    out.unlink(missing_ok=True)
    sink = Path(__file__).with_name("sink.py")
    text = bytearray()
    state_box = {"acked": 0, "done": False, "ready": False}

    def hook(c: int, payload: bytes, t_ns: int) -> None:
        text.extend(payload)
        del text[:-4096]
        if b"SINKREADY" in text:
            state_box["ready"] = True
        for m in re.finditer(rb"P(\d+)\n", bytes(text)):
            state_box["acked"] = max(state_box["acked"], int(m.group(1)))
        if b"SINKDONE" in text:
            state_box["done"] = True

    v.data_hook = hook
    v.type(ch, f"stty raw -echo; exec {sys.executable} {sink} {total} {out}\n".encode())
    end = time.monotonic() + 30
    while not state_box["ready"] and time.monotonic() < end:
        v.poll(0.1)
    blob = random.Random(7).randbytes(total)
    sent_sha = __import__("hashlib").sha256(blob).hexdigest()
    chunk, sent = 64 * 1024, 0
    t0 = time.perf_counter()
    error = ""
    try:
        while sent < total:
            if args.window and sent - state_box["acked"] >= 512 * 1024:
                v.poll(0.005)
                continue
            v.type(ch, blob[sent : sent + chunk])
            sent += min(chunk, total - sent)
            v.poll(0)
        end = time.monotonic() + 120
        while not state_box["done"] and time.monotonic() < end:
            v.poll(0.2)
    except (OSError, EOFError) as exc:
        error = f"{type(exc).__name__}: {exc}"
    dt = time.perf_counter() - t0
    rec: dict = {}
    if out.exists():
        got = json.loads(out.read_text())
        span = got["t_last"] - got["t_first"]
        rec = {"delivered": got["bytes"], "sha_ok": got["sha256"] == sent_sha,
               "sink_seconds": span,
               "sink_mb_per_s": got["bytes"] / span / 1e6 if span else None}  # fmt: skip
    try:
        v.data_hook = None
        v.kill(name)
    except (OSError, EOFError, TimeoutError):
        pass
    emit(args, meta(args, size_bytes=total, windowed=args.window, sent=sent,
                    seconds=dt, mb_per_s=sent / dt / 1e6 if dt else None,
                    done=state_box["done"], error=error, **rec))  # fmt: skip


def run_keyrate(args: argparse.Namespace, state: dict) -> None:
    """Open-loop single keystrokes at ``--rate`` per second for ``--seconds``."""
    v, name, ch = open_session(state, args.leg)
    shell_setup(v, ch, "stty raw -echo; exec cat", settle=1.0)
    letters = b"abcdefghijklmnopqrstuvwxyz"
    sent_ns: list[int] = []
    got_ns: list[int] = []
    got_bytes = bytearray()

    def hook(c: int, payload: bytes, t_ns: int) -> None:
        got_bytes.extend(payload)
        got_ns.extend([t_ns] * len(payload))

    v.data_hook = hook
    interval = 1.0 / args.rate
    start = time.perf_counter()
    i = 0
    while (now := time.perf_counter()) - start < args.seconds:
        due = start + i * interval
        if now >= due:
            sent_ns.append(time.perf_counter_ns())
            v.type(ch, letters[i % 26 : i % 26 + 1])
            i += 1
        else:
            v.poll(min(due - now, 0.002))
    send_span = time.perf_counter() - start
    end = time.monotonic() + 8
    while len(got_bytes) < len(sent_ns) and time.monotonic() < end:
        v.poll(0.2)
    n = min(len(sent_ns), len(got_ns))
    expected = bytes(letters[k % 26] for k in range(len(sent_ns)))
    lat = [(got_ns[k] - sent_ns[k]) / 1e6 for k in range(n)]
    last = (got_ns[n - 1] - sent_ns[0]) / 1e9 if n else 0
    v.data_hook = None
    v.kill(name)
    emit(args, meta(args, rate=args.rate, sent=len(sent_ns), received=len(got_bytes),
                    sent_per_s=len(sent_ns) / send_span,
                    delivered_per_s=n / last if last else 0,
                    in_order=bytes(got_bytes) == expected,
                    ms=pcts(lat) if lat else None))  # fmt: skip


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["latency", "throughput", "attach", "many1",
                                    "many8", "hubidle", "hubprobe", "ceiling", "inthru", "keyrate"])  # fmt: skip
    p.add_argument("--state", required=True)
    p.add_argument("--leg", choices=["direct", "unix", "tls"], default="direct")
    p.add_argument("--out", required=True)
    p.add_argument("--run", type=int, default=0)
    p.add_argument("--n", type=int, default=2000)
    p.add_argument("--flood", action="store_true")
    p.add_argument("--lost-timeout", type=float, default=2.0, help="flood: seconds before an echo counts as absorbed")
    p.add_argument("--megabytes", type=int, default=200)
    p.add_argument("--history", action="store_true")
    p.add_argument("--seconds", type=float, default=20.0)
    p.add_argument("--latency", action="store_true")
    p.add_argument("--window", action="store_true")
    p.add_argument("--rate", type=int, default=100)
    p.add_argument("--cert", default="", help="CA file, when the Hub is on another host")
    p.add_argument("--host", default="", help="Hub host (default: from the state file)")
    args = p.parse_args()
    state = json.loads(Path(args.state).read_text())
    if args.cert:
        state["cert"] = args.cert
    if args.host:
        state["host"] = args.host
    if args.mode != "hubprobe":
        cleanup(state)
    try:
        dispatch(args, state)
    except Exception as exc:  # a hang or a drop is a result: record it
        emit(args, meta(args, failed=f"{type(exc).__name__}: {exc}"))


def dispatch(args: argparse.Namespace, state: dict) -> None:
    match args.mode:
        case "latency":
            run_latency(args, state)
        case "throughput":
            run_throughput(args, state)
        case "attach":
            run_attach(args, state)
        case "many1":
            run_many(args, state, count=1)
        case "many8":
            run_many(args, state, count=8)
        case "hubidle":
            run_hubidle(args, state)
        case "hubprobe":
            run_hubprobe(args, state)
        case "ceiling":
            run_ceiling(args, state)
        case "inthru":
            run_inthru(args, state)
        case "keyrate":
            run_keyrate(args, state)


if __name__ == "__main__":
    sys.exit(main())
