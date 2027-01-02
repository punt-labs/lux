"""StackState — where one demo stack lives and how to address it."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Literal, Self, final

from tools.demo_stack.errors import StackError
from tools.demo_stack.process import StackProcess

ProcessName = Literal["xvfb", "hub", "display"]
# Start order; stop runs the reverse.
PROCESS_ORDER: tuple[ProcessName, ...] = ("xvfb", "hub", "display")
ROOT_PARENT = Path("/tmp")  # noqa: S108 - short AF_UNIX paths, safe ancestors
ROOT_PREFIX = "lux-demo-"
# The stack's own copy of its state, so any checkout can find and stop it.
ROOT_STATE_NAME = "state.json"
CLIENT_NAME = "demo-stack"
CLIENT_WINDOW = "demo-stack-seat"


@final
class StackState:
    """One stack's private directory, X display, Hub port and child processes.

    Immutable: each ``with_*`` method returns the next state, which the launcher
    saves after every spawn so a stack killed mid-start can still be stopped.
    """

    _root: Path
    _display: str
    _hub_port: int
    _processes: Mapping[ProcessName, StackProcess]
    __slots__ = ("_display", "_hub_port", "_processes", "_root")

    def __new__(
        cls,
        root: Path,
        display: str = "",
        hub_port: int = 0,
        processes: Mapping[ProcessName, StackProcess] | None = None,
    ) -> Self:
        self = super().__new__(cls)
        self._root = root
        self._display = display
        self._hub_port = hub_port
        self._processes = dict(processes or {})
        return self

    @property
    def root(self) -> Path:
        """Return the private directory holding home, run dir and logs."""
        return self._root

    @property
    def home(self) -> Path:
        """Return the private HOME the Hub and Display resolve their state from."""
        return self._root / "home"

    @property
    def run_dir(self) -> Path:
        """Return the private XDG_RUNTIME_DIR."""
        return self._root / "run"

    @property
    def socket(self) -> Path:
        """Return the Display's socket path."""
        return self.run_dir / "display.sock"

    @property
    def display(self) -> str:
        """Return the X display, such as ``:2``; empty until Xvfb is up."""
        return self._display

    @property
    def hub_port(self) -> int:
        """Return the Hub's port; 0 until the Hub has bound."""
        return self._hub_port

    @property
    def hub_url(self) -> str:
        """Return the Hub's REST/MCP base URL."""
        return f"http://127.0.0.1:{self._hub_port}"

    @property
    def processes(self) -> Mapping[ProcessName, StackProcess]:
        """Return the recorded children by name."""
        return dict(self._processes)

    @property
    def own_state_path(self) -> Path:
        """Return the copy of the state kept inside the stack's own root."""
        return self._root / ROOT_STATE_NAME

    def is_demo_root(self, parent: Path = ROOT_PARENT) -> bool:
        """Return whether the root is a direct ``<parent>/lux-demo-*`` directory."""
        resolved = self._root.resolve()
        return resolved.parent == parent.resolve() and resolved.name.startswith(
            ROOT_PREFIX
        )

    def is_vanished(self) -> bool:
        """Return whether the root directory no longer exists."""
        return not self._root.exists()

    def is_live(self) -> bool:
        """Return whether any recorded child still runs as the process we started."""
        return any(p.is_running() for p in self._processes.values())

    def liveness_lines(self) -> list[str]:
        """Return one line per recorded child saying whether it still runs."""
        return [
            f"{n} (pid {p.pid}): {'alive' if p.is_running() else p.identity()}"
            for n, p in self._processes.items()
        ]

    def with_display(self, display: str) -> Self:
        """Return this state with the X display set."""
        return type(self)(self._root, display, self._hub_port, self._processes)

    def with_hub_port(self, port: int) -> Self:
        """Return this state with the Hub port set."""
        return type(self)(self._root, self._display, port, self._processes)

    def with_process(self, name: ProcessName, process: StackProcess) -> Self:
        """Return this state with one more child recorded."""
        processes: dict[ProcessName, StackProcess] = {**self._processes, name: process}
        return type(self)(self._root, self._display, self._hub_port, processes)

    def env(self) -> dict[str, str]:
        """Return a child environment that can reach only this stack."""
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("LUX_", "WAYLAND", "XAUTH"))
        }
        if grace := env.pop("DEMO_OWNED_FRAME_GRACE_SECONDS", None):
            env["LUX_OWNED_FRAME_GRACE_SECONDS"] = grace
        env.update(
            HOME=str(self.home),
            XDG_RUNTIME_DIR=str(self.run_dir),
            LUX_SOCKET=str(self.socket),
            LUX_CLIENT=CLIENT_NAME,
            DISPLAY=self._display,
        )
        return env

    def describe(self) -> str:
        """Return the addressing summary the leader reads."""
        lines = [
            f"hub_url:  {self.hub_url}   (REST at /, MCP at /mcp)",
            f"DISPLAY:  {self._display}",
            f"socket:   {self.socket}",
            f"root:     {self._root}",
        ]
        lines += [f"pid {n}: {p.pid}" for n, p in self._processes.items()]
        return "\n".join(lines)

    def save(self, path: Path) -> None:
        """Write the state file, creating its directory."""
        raw = {
            "root": str(self._root),
            "display": self._display,
            "hub_port": self._hub_port,
            "processes": {n: p.to_json() for n, p in self._processes.items()},
        }
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            handle, temp_name = tempfile.mkstemp(
                prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
            )
        except OSError as exc:
            msg = f"cannot write the stack state {path}: {exc}"
            raise StackError(msg) from exc
        temp = Path(temp_name)  # created exclusively by mkstemp, so it is ours
        try:
            with os.fdopen(handle, "w") as out:
                out.write(json.dumps(raw, indent=2))
                out.flush()
                os.fsync(out.fileno())
            temp.replace(path)  # atomic: a reader never sees a half-written file
        except BaseException as exc:
            failure: BaseException = exc
            if isinstance(exc, OSError):
                msg = f"cannot write the stack state {path}: {exc}"
                failure = StackError(msg)
            try:
                temp.unlink(missing_ok=True)
            except OSError as leftover:
                failure.add_note(f"temp file {temp} was left behind: {leftover}")
            if failure is exc:
                raise
            raise failure from exc

    @staticmethod
    def forget(path: Path) -> None:
        """Delete the state file."""
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            msg = f"cannot remove the stack state {path}: {exc}"
            raise StackError(msg) from exc

    @classmethod
    def load(cls, path: Path) -> Self:
        """Read the state file, or raise with the fix spelled out."""
        if not path.is_file():
            msg = f"no demo stack state at {path}; run `make demo-stack` first"
            raise StackError(msg)
        try:
            raw = json.loads(path.read_text())
            processes: dict[ProcessName, StackProcess] = {
                name: StackProcess.from_json(raw["processes"][name])
                for name in PROCESS_ORDER
                if name in raw["processes"]
            }
            return cls(
                Path(raw["root"]), raw["display"], int(raw["hub_port"]), processes
            )
        except (ValueError, KeyError, TypeError) as exc:
            msg = (
                f"state file {path} is unreadable ({exc!r}); "
                "delete it after checking nothing of the stack still runs"
            )
            raise StackError(msg) from exc
