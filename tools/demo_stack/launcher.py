"""StackLauncher — start Xvfb, the Hub and the Display; clean up on any failure."""

from __future__ import annotations

import os
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from pathlib import Path
from types import FrameType
from typing import Literal, Self, final

from punt_lux.client.cli_identity import CliIdentity
from tools.demo_stack.driver import StackDriver
from tools.demo_stack.errors import StackError, StackInterruptedError
from tools.demo_stack.lock import StackLock
from tools.demo_stack.process import GRACE_SECONDS, StackProcess
from tools.demo_stack.state import (
    CLIENT_NAME,
    CLIENT_WINDOW,
    ROOT_PARENT,
    ROOT_PREFIX,
    ProcessName,
    StackState,
)

SCREEN = "1280x800x24"
_INTERRUPTS = {signal.SIGINT, signal.SIGTERM, signal.SIGHUP}
type _Handler = Callable[[int, FrameType | None], object] | int | signal.Handlers | None
START_TIMEOUT = 40.0
LOG_TAIL_LINES = 20


def _unblock_interrupts() -> None:
    """Run in the child before exec: a child must not inherit the blocked mask."""
    signal.pthread_sigmask(signal.SIG_UNBLOCK, _INTERRUPTS)


@final
class StackLauncher:
    """Bring a stack up, recording each child as it spawns.

    The state file is rewritten after every spawn, so a launcher killed midway
    leaves a file ``stop`` can clean from. On any failure the children are
    killed and the state file removed, but the private directory stays: its
    logs are what the error message points at.
    """

    _state_path: Path
    _bin_dir: Path
    _root_parent: Path
    # None until start() creates the private directory (the documented contract).
    _state: StackState | None
    _children: dict[ProcessName, subprocess.Popen[bytes]]
    __slots__ = (
        "_bin_dir",
        "_children",
        "_root_parent",
        "_state",
        "_state_path",
    )

    def __new__(
        cls,
        state_path: Path,
        bin_dir: Path | None = None,
        root_parent: Path = ROOT_PARENT,
    ) -> Self:
        self = super().__new__(cls)
        self._state_path = state_path
        self._root_parent = root_parent
        self._bin_dir = bin_dir or Path(sys.executable).parent
        self._state = None
        self._children = {}
        return self

    @property
    def state(self) -> StackState:
        """Return the stack's state; raise if ``start`` has not run."""
        if self._state is None:
            msg = "stack not started"
            raise StackError(msg)
        return self._state

    @property
    def children(self) -> tuple[subprocess.Popen[bytes], ...]:
        """Return every child spawned so far, for callers that reap them."""
        return tuple(self._children.values())

    def start(self) -> StackState:
        """Bring the stack up and return its state; clean up if any step fails.

        Raises:
            StackError: not Linux, another start or stop is running, a stack is
                already recorded, or a child failed to start.
        """
        # read as a str so mypy checks both branches on every host
        running_on: str = sys.platform
        if running_on != "linux":
            msg = f"the demo stack needs Linux (/proc and Xvfb); this is {running_on}"
            raise StackError(msg)
        with StackLock(self._state_path):
            return self._start_locked()

    def _start_locked(self) -> StackState:
        if (
            self._state_path.exists()
            and StackState.load(self._state_path).is_vanished()
        ):
            StackState.forget(self._state_path)  # the stack was stopped from elsewhere
        if self._state_path.exists():
            msg = (
                f"a demo stack is already recorded at {self._state_path}; "
                "run `make demo-stack ARGS=stop` first"
            )
            raise StackError(msg)
        # /tmp, not $TMPDIR: short for the AF_UNIX path cap, and its ancestors are
        # not group-writable, which Lux's home-path guard demands.
        try:
            root = Path(tempfile.mkdtemp(prefix=ROOT_PREFIX, dir=self._root_parent))
        except OSError as exc:
            msg = f"cannot create a private directory under {self._root_parent}: {exc}"
            raise StackError(msg) from exc
        self._state = StackState(root)
        try:
            with self._interruptible():  # handlers are restored when this exits
                self._launch()
        except BaseException as exc:
            survivors = self._abort(exc)
            if survivors:
                msg = (
                    f"start failed ({exc}) and these children survived SIGKILL: "
                    f"{', '.join(survivors)}; state kept at {self._state_path}, "
                    "run `make demo-stack ARGS=stop` after killing them"
                )
                raise StackError(msg) from exc
            raise
        return self.state

    def restart(self, name: Literal["hub", "display"]) -> StackState:
        """Stop one child the normal way (SIGTERM) and start it again.

        The private directory is kept, so what the child saved there is there
        for its successor.

        Raises:
            StackError: another start or stop is running, the child could not be
                stopped, or its successor did not come up.
        """
        with StackLock(self._state_path):
            self._state = StackState.load(self._state_path)
            old = self.state.processes.get(name)
            if old is None or old.identity() in ("reused", "exe-changed"):
                msg = f"the state records no {name} process that can be stopped"
                raise StackError(msg)
            if not old.terminate():
                msg = f"{name} (pid {old.pid}) is still running after SIGKILL"
                raise StackError(msg)
            # Reap it if this process started it; another's child is not ours to.
            with suppress(ChildProcessError):
                os.waitpid(old.pid, os.WNOHANG)
            if name == "hub":
                # The old port would be read before the new Hub has written its own.
                self._port_file.unlink(missing_ok=True)
                self._start_hub()
            else:
                self._start_display()
                self._await_window()
            self._await_linked()
            return self.state

    @contextmanager
    def _interruptible(self) -> Generator[None]:
        """Turn SIGINT, SIGTERM and SIGHUP into StackError so ``start`` cleans up."""

        def handler(number: int, _frame: FrameType | None) -> None:
            msg = f"start interrupted by signal {number}"
            raise StackInterruptedError(msg)

        saved = signal.pthread_sigmask(signal.SIG_BLOCK, _INTERRUPTS)
        previous: dict[int, _Handler] = {}
        try:
            for sig in sorted(_INTERRUPTS):  # installed while the signals are held
                previous[sig] = signal.signal(sig, handler)
            signal.pthread_sigmask(signal.SIG_SETMASK, saved)
            yield
        finally:
            # Handlers and mask are restored even if a signal fires mid-restore.
            try:
                signal.pthread_sigmask(signal.SIG_BLOCK, _INTERRUPTS)
            finally:
                for number, old in previous.items():
                    signal.signal(number, old)
                signal.pthread_sigmask(signal.SIG_SETMASK, saved)

    def _launch(self) -> None:
        try:
            self.state.home.mkdir(mode=0o700)
            self.state.run_dir.mkdir(mode=0o700)
        except OSError as exc:
            msg = (
                f"cannot create the stack's directories under {self.state.root}: {exc}"
            )
            raise StackError(msg) from exc
        display = self._start_xvfb()  # records xvfb in state before we extend it
        self._state = self.state.with_display(display)
        self._save()
        self._start_hub()
        self._start_display()
        self._await_linked()
        self._await_window()

    def _save(self) -> None:
        self.state.save(self.state.own_state_path)  # found from any checkout
        self.state.save(self._state_path)

    def _spawn(
        self,
        name: ProcessName,
        argv: list[str],
        env: dict[str, str] | None = None,
        pass_fds: tuple[int, ...] = (),
    ) -> None:
        if shutil.which(argv[0]) is None and not Path(argv[0]).exists():
            msg = f"{argv[0]} not found; install it (Xvfb: apt-get install xvfb)"
            raise StackError(msg)
        blocked = signal.pthread_sigmask(signal.SIG_BLOCK, _INTERRUPTS)
        try:
            self._spawn_blocked(name, argv, env, pass_fds)
        except BaseException as original:
            # A pending signal's handler runs when the mask is restored; keep the
            # real failure and attach the interruption to it.
            try:
                signal.pthread_sigmask(signal.SIG_SETMASK, blocked)
            except StackError as interrupted:
                original.add_note(str(interrupted))
            raise
        signal.pthread_sigmask(signal.SIG_SETMASK, blocked)

    def _spawn_blocked(
        self,
        name: ProcessName,
        argv: list[str],
        env: dict[str, str] | None,
        pass_fds: tuple[int, ...],
    ) -> None:
        """Start, register and record one child with interrupts held off.

        A signal that arrives meanwhile waits until the child is in the state
        file, so cleanup can always find it.
        """
        try:
            with (self.state.root / f"{name}.log").open("wb") as log:
                proc = subprocess.Popen(
                    argv,
                    env=env,
                    cwd=self.state.root,  # keeps imgui.ini out of the caller's cwd
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,
                    pass_fds=pass_fds,
                    start_new_session=True,
                    preexec_fn=_unblock_interrupts,
                )
        except OSError as exc:
            msg = f"cannot start {name} ({argv[0]}): {exc}"
            raise StackError(msg) from exc
        self._children[name] = proc
        try:
            recorded = StackProcess.of(proc.pid)
        except StackError as exc:
            if proc.poll() is None:
                msg = f"cannot identify {name} (pid {proc.pid}) through /proc: {exc}"
                raise StackError(msg) from exc
            return  # already exited; the readiness wait reports it with its log
        self._state = self.state.with_process(name, recorded)
        self._save()

    def _start_xvfb(self) -> str:
        read_fd, write_fd = os.pipe()
        try:
            try:
                self._spawn(
                    "xvfb",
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
                )
            finally:
                os.close(write_fd)
            number = self._read_display_number(read_fd)
        finally:
            os.close(read_fd)
        return f":{number}"

    def _read_display_number(self, read_fd: int) -> str:
        """Read the display number Xvfb writes once it is ready, with a timeout."""
        deadline = time.monotonic() + START_TIMEOUT
        received = b""
        while b"\n" not in received:
            wait = deadline - time.monotonic()
            if wait <= 0 or not select.select([read_fd], [], [], wait)[0]:
                raise self._failure(
                    "xvfb", f"reported no display in {START_TIMEOUT:.0f}s"
                )
            chunk = os.read(read_fd, 64)
            if not chunk:
                raise self._failure("xvfb", "exited before reporting a display")
            received += chunk
        number = received.split()[0].decode()
        if not number.isdigit():
            raise self._failure(
                "xvfb", f"reported {number!r} instead of a display number"
            )
        return number

    def _start_hub(self) -> None:
        # Port 0 asks the OS for a free port; the Hub records the real one.
        hub = str(self._bin_dir / "luxd-hub")
        identity = CliIdentity.resolve(CLIENT_NAME).model_dump_json()
        fixture = str(Path(__file__).with_name("_room.py"))
        argv = [sys.executable, fixture, identity, CLIENT_WINDOW, hub, "--port", "0"]
        self._spawn("hub", argv, self.state.env())
        port_file = self._port_file
        deadline = time.monotonic() + START_TIMEOUT
        while time.monotonic() < deadline:
            self._require_alive("hub")
            port = self._read_port(port_file)
            if port:
                self._state = self.state.with_hub_port(port)
                self._save()
                return
            time.sleep(0.1)
        raise self._failure("hub", f"wrote no port file in {START_TIMEOUT:.0f}s")

    @property
    def _port_file(self) -> Path:
        return self.state.home / ".punt-labs" / "lux" / "hub.port"

    @staticmethod
    def _read_port(port_file: Path) -> int:
        """Return the Hub's port, or 0 while the file is absent or half-written."""
        try:
            text = port_file.read_text().strip()
        except OSError:
            return 0
        return int(text) if text.isdigit() else 0

    def _start_display(self) -> None:
        display = str(self._bin_dir / "luxd-display")
        argv = [display, "--socket", str(self.state.socket)]
        self._spawn("display", argv, self.state.env())
        deadline = time.monotonic() + START_TIMEOUT
        while time.monotonic() < deadline:
            self._require_alive("display")
            if self.state.socket.is_socket():
                return
            time.sleep(0.1)
        raise self._failure("display", f"opened no socket in {START_TIMEOUT:.0f}s")

    def _await_linked(self) -> None:
        """Wait until the Hub reports the Display linked, not merely listening."""
        driver = StackDriver(self.state, self._bin_dir)
        deadline = time.monotonic() + START_TIMEOUT
        reason = "no ping attempted"
        while time.monotonic() < deadline:
            self._require_alive("display")
            try:
                driver.ping()
                driver.inspect(CLIENT_WINDOW, geometry=False)
            except StackInterruptedError:
                raise  # a signal is not a failed ping; stop waiting
            except StackError as exc:
                reason = str(exc)
            else:
                return
            time.sleep(0.25)
        raise self._failure(
            "hub",
            f"never linked the Display in {START_TIMEOUT:.0f}s (last ping: {reason})",
        )

    def _await_window(self) -> None:
        """Wait until the Display's window is on screen.

        The Display answers its Hub from the moment it starts, before the first
        frame, so a link says nothing about whether anything is painted yet.
        """
        driver = StackDriver(self.state, self._bin_dir)
        deadline = time.monotonic() + START_TIMEOUT
        reason = "no window looked for"
        while time.monotonic() < deadline:
            self._require_alive("display")
            try:
                driver.window()
            except StackInterruptedError:
                raise
            except StackError as exc:
                reason = str(exc)
            else:
                return
            time.sleep(0.25)
        raise self._failure(
            "display", f"opened no window in {START_TIMEOUT:.0f}s ({reason})"
        )

    def _require_alive(self, name: ProcessName) -> None:
        child = self._children.get(name)
        # A restart leaves the other children to whoever started them.
        alive = (
            self.state.processes[name].is_running()
            if child is None
            else child.poll() is None
        )
        if not alive:
            raise self._failure(name, "exited early")

    def _failure(self, name: ProcessName, what: str) -> StackError:
        """Build the error for a failed child, with the tail of its log."""
        log = self.state.root / f"{name}.log"
        try:
            lines = log.read_text(errors="replace").splitlines()[-LOG_TAIL_LINES:]
        except OSError:
            lines = []
        tail = "\n".join(lines) or "(log is empty)"
        msg = (
            f"{name} {what}; logs kept in {self.state.root}\n"
            f"--- last lines of {name}.log ---\n{tail}"
        )
        return StackError(msg)

    def _abort(self, failure: BaseException) -> list[str]:
        """Kill every child's group; return the survivors, drop the state if none.

        A state file that cannot be removed is noted on ``failure``, never
        allowed to replace it.
        """
        survivors = [
            f"{name} (pid {proc.pid})"
            for name, proc in reversed(self._children.items())
            if not self._kill(proc)
        ]
        if not survivors:
            try:
                StackState.forget(self._state_path)
            except StackError as exc:
                failure.add_note(str(exc))
        return survivors

    @staticmethod
    def _kill(proc: subprocess.Popen[bytes]) -> bool:
        """Kill the child's whole group, even if the leader already exited."""
        gone = StackProcess(proc.pid, 0, "").terminate()
        with suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=GRACE_SECONDS)  # reap the leader
        return gone
