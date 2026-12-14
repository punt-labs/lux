"""Run an isolated Lux stack on a virtual X screen so an agent can click in it.

The stack is Xvfb plus a Hub (``luxd-hub``) on a free port plus a Display
(``luxd-display``) drawing on that X screen. HOME, XDG_RUNTIME_DIR, LUX_SOCKET and
DISPLAY all point into one private temp directory, so the stack never reaches the
operator's Hub, Display socket or ``~/.punt-labs/lux``. Code runs from this source
tree's virtualenv, so a branch's code is what gets demoed.

Subcommands: ``start``, ``stop``, ``status``, ``show``, ``inspect``, ``events``,
``screenshot``, ``click``, ``key``. See docs/demo-stack.md.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Self

REPO = Path(__file__).resolve().parent.parent
DEFAULT_STATE = REPO / ".tmp" / "demo-stack.json"
SCREEN = "1280x800x24"
START_TIMEOUT = 40.0
CLICK_SETTLE = 0.25  # seconds; several frames at 60 fps
CLIENT_NAME = "demo-stack"
OPERATOR_PORT = 8430

# Processes in start order; stop runs the reverse.
PROCESS_NAMES = ("xvfb", "hub", "display")


class StackError(RuntimeError):
    """The stack could not start, was not running, or an operation failed."""


@dataclass(frozen=True, slots=True)
class StackState:
    """Everything needed to address a running stack, persisted as JSON."""

    root: Path
    display: str
    hub_port: int
    socket: Path
    pids: dict[str, int]

    @property
    def home(self) -> Path:
        """Return the private HOME the Hub and Display resolve their state from."""
        return self.root / "home"

    @property
    def hub_url(self) -> str:
        """Return the Hub's REST/MCP base URL."""
        return f"http://127.0.0.1:{self.hub_port}"

    def env(self) -> dict[str, str]:
        """Return a child environment that can reach only this stack."""
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("LUX_", "WAYLAND", "XAUTH"))
        }
        env.update(
            HOME=str(self.home),
            XDG_RUNTIME_DIR=str(self.root / "run"),
            LUX_SOCKET=str(self.socket),
            LUX_CLIENT=CLIENT_NAME,
            DISPLAY=self.display,
        )
        return env

    def describe(self) -> str:
        """Return the addressing summary the leader reads."""
        lines = [
            f"hub_url:  {self.hub_url}   (REST at /, MCP at /mcp)",
            f"DISPLAY:  {self.display}",
            f"socket:   {self.socket}",
            f"root:     {self.root}",
        ]
        lines += [f"pid {name}: {pid}" for name, pid in self.pids.items()]
        return "\n".join(lines)

    def to_json(self) -> str:
        """Serialize for the state file."""
        return json.dumps(
            {
                "root": str(self.root),
                "display": self.display,
                "hub_port": self.hub_port,
                "socket": str(self.socket),
                "pids": self.pids,
            },
            indent=2,
        )

    @classmethod
    def load(cls, path: Path) -> Self:
        """Read the state file, or raise if no stack was started."""
        if not path.is_file():
            msg = f"no demo stack state at {path}; run `make demo-stack` first"
            raise StackError(msg)
        raw = json.loads(path.read_text())
        return cls(
            root=Path(raw["root"]),
            display=raw["display"],
            hub_port=int(raw["hub_port"]),
            socket=Path(raw["socket"]),
            pids={k: int(v) for k, v in raw["pids"].items()},
        )


class StackLauncher:
    """Start Xvfb, the Hub and the Display; tear everything down on failure."""

    _state_path: Path
    _children: dict[str, subprocess.Popen[bytes]]

    def __new__(cls, state_path: Path) -> Self:
        self = super().__new__(cls)
        self._state_path = state_path
        self._children = {}
        return self

    def start(self) -> StackState:
        """Bring the stack up and record it; stop what started if any step fails."""
        if self._state_path.exists():
            msg = f"a demo stack is already recorded at {self._state_path}; stop it"
            raise StackError(msg)
        root = Path(tempfile.mkdtemp(prefix="lux-demo-", dir="/tmp"))
        # /tmp, not $TMPDIR: short for the AF_UNIX path cap, and its ancestors
        # are not group-writable, which Lux's home-path guard refuses.
        try:
            (root / "home").mkdir(mode=0o700)
            (root / "run").mkdir(mode=0o700)
            display = self._start_xvfb(root)
            env_state = StackState(root, display, 0, root / "run" / "display.sock", {})
            port = self._start_hub(root, env_state)
            state = StackState(root, display, port, env_state.socket, self._pids())
            self._start_display(root, state)
            state = StackState(root, display, port, state.socket, self._pids())
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            self._state_path.write_text(state.to_json())
            return state
        except BaseException:
            self._kill_children()
            shutil.rmtree(root, ignore_errors=True)
            raise

    def _pids(self) -> dict[str, int]:
        return {name: proc.pid for name, proc in self._children.items()}

    def _spawn(
        self, name: str, root: Path, argv: list[str], env: dict[str, str]
    ) -> None:
        log = (root / f"{name}.log").open("wb")
        self._children[name] = subprocess.Popen(
            argv,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )

    def _start_xvfb(self, root: Path) -> str:
        read_fd, write_fd = os.pipe()
        log = (root / "xvfb.log").open("wb")
        self._children["xvfb"] = subprocess.Popen(
            [
                "Xvfb",
                "-displayfd",
                str(write_fd),
                "-screen",
                "0",
                SCREEN,
                "-nolisten",
                "tcp",
            ],
            pass_fds=(write_fd,),
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
        os.close(write_fd)
        with os.fdopen(read_fd) as reader:
            number = reader.readline().strip()  # Xvfb picks a free number
        if not number.isdigit():
            msg = f"Xvfb did not report a display number (see {root}/xvfb.log)"
            raise StackError(msg)
        return f":{number}"

    def _start_hub(self, root: Path, state: StackState) -> int:
        hub = Path(sys.executable).parent / "luxd-hub"
        # Port 0 asks the OS for a free port; the Hub records the real one.
        self._spawn("hub", root, [str(hub), "--port", "0"], state.env())
        port_file = state.home / ".punt-labs" / "lux" / "hub.port"
        deadline = time.monotonic() + START_TIMEOUT
        while time.monotonic() < deadline:
            self._require_alive("hub", root)
            if port_file.is_file() and port_file.read_text().strip().isdigit():
                port = int(port_file.read_text().strip())
                if port == OPERATOR_PORT:
                    msg = f"isolated Hub bound the operator's port {port}"
                    raise StackError(msg)
                return port
            time.sleep(0.1)
        msg = f"Hub wrote no port file in {START_TIMEOUT:.0f}s (see {root}/hub.log)"
        raise StackError(msg)

    def _start_display(self, root: Path, state: StackState) -> None:
        display = Path(sys.executable).parent / "luxd-display"
        argv = [str(display), "--socket", str(state.socket)]
        self._spawn("display", root, argv, state.env())
        deadline = time.monotonic() + START_TIMEOUT
        while time.monotonic() < deadline:
            self._require_alive("display", root)
            if state.socket.is_socket():
                return
            time.sleep(0.1)
        msg = (
            f"Display opened no socket in {START_TIMEOUT:.0f}s (see {root}/display.log)"
        )
        raise StackError(msg)

    def _require_alive(self, name: str, root: Path) -> None:
        if self._children[name].poll() is not None:
            msg = f"{name} exited early (see {root}/{name}.log)"
            raise StackError(msg)

    def _kill_children(self) -> None:
        for name in reversed(PROCESS_NAMES):
            proc = self._children.get(name)
            if proc is not None:
                StackReaper.terminate(proc.pid)
                proc.wait()


class StackReaper:
    """Stop a recorded stack's processes and remove its private directory."""

    @staticmethod
    def terminate(pid: int) -> None:
        """SIGTERM the process group, then SIGKILL it if it lingers."""
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(pid, sig)
            except ProcessLookupError:
                return
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if StackReaper.is_gone(pid):
                    return
                time.sleep(0.05)

    @staticmethod
    def is_gone(pid: int) -> bool:
        """Return whether the process has exited (a zombie counts as exited)."""
        try:
            stat = Path(f"/proc/{pid}/stat").read_text()
        except OSError:
            return True
        return stat.rsplit(")", 1)[1].split()[0] == "Z"

    @classmethod
    def stop(cls, state_path: Path) -> None:
        """Stop every recorded process in reverse start order and clean up."""
        state = StackState.load(state_path)
        for name in reversed(PROCESS_NAMES):
            if name in state.pids:
                cls.terminate(state.pids[name])
        shutil.rmtree(state.root, ignore_errors=True)
        state_path.unlink(missing_ok=True)


class StackDriver:
    """Agent operations against a running stack; every child sees only its env."""

    _state: StackState

    def __new__(cls, state: StackState) -> Self:
        self = super().__new__(cls)
        self._state = state
        return self

    def show(self, scene_id: str, elements_file: Path) -> str:
        """Install a scene from a RenderRequest JSON file through the Hub."""
        return self._lux("scene", "show", scene_id, "--from", str(elements_file))

    def inspect(self, scene_id: str, *, geometry: bool) -> str:
        """Return the Hub's stored scene tree, with painted rects if asked."""
        args = ["scene", "inspect", scene_id, "--json"]
        return self._lux(*args, *(["--geometry"] if geometry else []))

    def scenes(self) -> str:
        """List live scenes."""
        return self._lux("scene", "ls", "--json")

    def events(self, count: int) -> str:
        """Return recent interaction events as JSON."""
        return self._lux("event", "ls", "--count", str(count), "--json")

    def screenshot(self, out: Path) -> Path:
        """Capture the whole Xvfb screen to ``out`` as a PNG."""
        out.parent.mkdir(parents=True, exist_ok=True)
        self._run(["import", "-window", "root", str(out)])
        return out

    def click(self, x: int, y: int) -> None:
        """Click at (x, y) in the Display window's own coordinates.

        ImGui samples input once per frame, so the pointer must rest on the
        target for a frame before the press, and the press must outlast one.
        """
        window = self._window_id()
        self._xdotool("mousemove", "--window", window, str(x), str(y))
        time.sleep(CLICK_SETTLE)
        self._xdotool("mousedown", "1")
        time.sleep(CLICK_SETTLE)
        self._xdotool("mouseup", "1")

    def element_center(self, scene_id: str, element_id: str) -> tuple[int, int]:
        """Return the painted center of an element, in window coordinates."""
        tree = json.loads(self.inspect(scene_id, geometry=True))
        rects = tree.get("geometry", {}).get("elements", {})
        if element_id not in rects:
            msg = f"element {element_id!r} of {scene_id!r} has no painted rect"
            raise StackError(msg)
        rect = rects[element_id]["rect"]
        return round(rect["x"] + rect["width"] / 2), round(
            rect["y"] + rect["height"] / 2
        )

    def key(self, name: str) -> None:
        """Press a key (an xdotool keysym name) in the Display window."""
        self._xdotool("key", "--window", self._window_id(), name)

    def _window_id(self) -> str:
        pid = self._state.pids["display"]
        found = self._run(
            ["xdotool", "search", "--onlyvisible", "--pid", str(pid)]
        ).split()
        if not found:
            msg = f"no visible Display window on {self._state.display}"
            raise StackError(msg)
        return found[-1]

    def _xdotool(self, *args: str) -> None:
        self._run(["xdotool", *args])

    def _lux(self, *args: str) -> str:
        lux = Path(sys.executable).parent / "lux"
        return self._run([str(lux), *args])

    def _run(self, argv: list[str]) -> str:
        done = subprocess.run(
            argv,
            env=self._state.env(),
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        if done.returncode != 0:
            msg = f"{' '.join(argv[:3])} failed: {done.stderr.strip() or done.stdout}"
            raise StackError(msg)
        return done.stdout


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("start", help="start Xvfb, Hub and Display; print addresses")
    sub.add_parser("stop", help="stop everything and remove the private dir")
    sub.add_parser("status", help="print the stack's addresses")
    show = sub.add_parser("show", help="show a scene from a JSON file")
    show.add_argument("scene_id")
    show.add_argument("elements_file", type=Path)
    insp = sub.add_parser("inspect", help="print a scene tree (Hub-side)")
    insp.add_argument("scene_id")
    insp.add_argument("--geometry", action="store_true", help="include painted rects")
    sub.add_parser("scenes", help="list live scenes")
    events = sub.add_parser("events", help="list recent interaction events")
    events.add_argument("--count", type=int, default=20)
    shot = sub.add_parser("screenshot", help="capture the Xvfb screen to a PNG")
    shot.add_argument("out", type=Path)
    click = sub.add_parser("click", help="click at window coordinates")
    click.add_argument("x", type=int)
    click.add_argument("y", type=int)
    elem = sub.add_parser("click-element", help="click an element's painted center")
    elem.add_argument("scene_id")
    elem.add_argument("element_id")
    key = sub.add_parser("key", help="press a key (xdotool keysym)")
    key.add_argument("name")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one subcommand; return the process exit code."""
    args = _parser().parse_args(argv)
    try:
        if args.command == "start":
            print(StackLauncher(args.state).start().describe())
            return 0
        if args.command == "stop":
            StackReaper.stop(args.state)
            print("demo stack stopped")
            return 0
        state = StackState.load(args.state)
        driver = StackDriver(state)
        match args.command:
            case "status":
                print(state.describe())
            case "show":
                print(driver.show(args.scene_id, args.elements_file), end="")
            case "inspect":
                print(driver.inspect(args.scene_id, geometry=args.geometry), end="")
            case "scenes":
                print(driver.scenes(), end="")
            case "events":
                print(driver.events(args.count), end="")
            case "screenshot":
                print(driver.screenshot(args.out))
            case "click":
                driver.click(args.x, args.y)
            case "click-element":
                x, y = driver.element_center(args.scene_id, args.element_id)
                driver.click(x, y)
                print(f"clicked {args.element_id} at ({x}, {y})")
            case "key":
                driver.key(args.name)
    except StackError as exc:
        print(f"demo-stack: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
