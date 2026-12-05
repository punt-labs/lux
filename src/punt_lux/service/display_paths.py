"""Socket path discovery and display process lifecycle helpers.

Shared between the display server and client — no ImGui dependency.
"""

from __future__ import annotations

import contextlib
import fcntl
import logging
import os
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Generator
from enum import Enum, auto
from pathlib import Path
from typing import Self

from punt_lux.kernel.socket_owner import SocketOwner
from punt_lux.wire.model import ReadyMessage, recv_message
from punt_lux.wire.model.messages.wire_vocabulary import DISPLAY_VOCABULARY

logger = logging.getLogger(__name__)

_MAX_PID = 2**31 - 1

# connect() timeout — generous, since a live-but-overloaded owner's accept can lag.
_PROBE_TIMEOUT = 1.0
# Short READY read — connect-success already proves ACCEPTING; _await_ready polls.
_HANDSHAKE_TIMEOUT = 0.2

# Seconds to confirm a process has exited after SIGKILL (asynchronous delivery).
_SIGKILL_GRACE = 2.0

# An undecodable reply from a connected peer still proves a live owner (ACCEPTING):
# non-object payloads raise AttributeError; over-deep JSON raises RecursionError.
_RECV_ERRS = (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError)


class SocketLiveness(Enum):
    """Observed socket state: dead (no owner), accepting, or handshake-ready."""

    DEAD = auto()
    ACCEPTING = auto()
    READY = auto()


class DisplayPaths:
    """Resolve socket/PID/log paths and own the display process lifecycle.

    The socket is authoritative for liveness and identity: a connection
    that is accepted proves a live owner (never spawned over nor unlinked),
    and the reap target is the socket's OS peer credential, not a PID file.
    """

    _socket_path: Path

    def __new__(cls, socket_path: Path | None = None) -> Self:
        """Use the supplied socket path or discover the default on demand."""
        self = super().__new__(cls)
        self._socket_path = socket_path or cls._default_path()
        return self

    @staticmethod
    def _default_path() -> Path:
        """Resolve the display socket from LUX_SOCKET or the runtime directory."""
        env = os.environ.get("LUX_SOCKET")
        if env:
            return Path(env)

        xdg = os.environ.get("XDG_RUNTIME_DIR")
        if xdg:
            return Path(xdg) / "lux" / "display.sock"

        user = os.environ.get("USER", "unknown")
        return Path(f"/tmp/lux-{user}/display.sock")  # noqa: S108

    @property
    def socket_path(self) -> Path:
        """Return the socket path."""
        return self._socket_path

    @property
    def pid_path(self) -> Path:
        """Return the PID file path for this socket."""
        return self._socket_path.with_suffix(".sock.pid")

    @property
    def _lock_path(self) -> Path:
        """Return the spawn-lock file path for this socket."""
        return self._socket_path.with_suffix(".sock.lock")

    @property
    def _bind_lock_path(self) -> Path:
        """Return the bind-lock file path for this socket."""
        return self._socket_path.with_suffix(".sock.bindlock")

    # -- liveness -----------------------------------------------------------

    def _probe(self) -> SocketLiveness:
        """Return the socket's liveness (``DEAD`` / ``ACCEPTING`` / ``READY``)."""
        if not self._socket_path.is_socket():
            # absent or non-socket, by stat — not connect()'s platform errno
            return SocketLiveness.DEAD
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            probe.settimeout(_PROBE_TIMEOUT)
            try:
                probe.connect(str(self._socket_path))
            except (ConnectionRefusedError, FileNotFoundError):
                return SocketLiveness.DEAD  # no listener / file gone
            except OSError:
                return SocketLiveness.ACCEPTING  # timeout/EMFILE/ambiguous — not dead
            try:
                reply = recv_message(
                    probe, DISPLAY_VOCABULARY, timeout=_HANDSHAKE_TIMEOUT
                )
            except _RECV_ERRS:
                return SocketLiveness.ACCEPTING  # a live owner answered
            if isinstance(reply, ReadyMessage):
                return SocketLiveness.READY
            return SocketLiveness.ACCEPTING

    def is_running(self) -> bool:
        """Return whether a live process owns the socket (accepts a connection)."""
        return self._probe() is not SocketLiveness.DEAD

    def running_status_line(self) -> str | None:
        """Return a one-line status if running; ``None`` names the absent case."""
        if not self.is_running():
            return None
        return f"display running{self._pid_hint()} at {self._socket_path}"

    def _pid_hint(self) -> str:
        """Return ``' (pid N)'`` from the pid file, or ``' (pid unknown)'``."""
        pid = self._read_pid(self.pid_path)
        return " (pid unknown)" if pid is None else f" (pid {pid})"

    # -- spawn --------------------------------------------------------------

    def ensure(self, timeout: float = 5.0) -> Path:
        """Ensure a live display, spawning one under a file lock if needed.

        Idempotent and concurrency-safe: an existing owner is reused, and
        racing callers serialize so only one spawns. Returns the socket
        path; raises ``RuntimeError`` on start timeout.
        """
        if self.is_running():
            return self._socket_path
        with self._spawn_lock():
            # Double-checked under the lock — a racing caller may have
            # spawned the display while we waited to acquire it.
            if self.is_running():
                return self._socket_path
            self._clear_dead_files_locked()
            self._spawn()
            return self._await_ready(timeout)

    @contextlib.contextmanager
    def _file_lock(self, lock_path: Path) -> Generator[None]:
        """Hold an exclusive advisory lock on *lock_path* for the block's duration."""
        self._socket_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock_file = lock_path.open("w")
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            yield
        finally:
            lock_file.close()  # closing the fd releases the advisory lock

    def _spawn_lock(self) -> contextlib.AbstractContextManager[None]:
        """Serialize spawns via a file lock."""
        return self._file_lock(self._lock_path)

    def bind_lock(self) -> contextlib.AbstractContextManager[None]:
        """Serialize cleanup+bind+listen; distinct from the spawn lock, no cycle."""
        return self._file_lock(self._bind_lock_path)

    def _clear_dead_files_locked(self) -> None:
        """Clear dead socket/PID files while holding the bind lock.

        Serializes the unlink against a concurrent binder so cleanup can never
        remove a socket another process has just bound but not yet listened on.
        """
        with self.bind_lock():
            self._clear_dead_files()

    def _spawn(self) -> None:
        """Launch the display subprocess in the parent's GUI session.

        No ``start_new_session=True``: a new session strips macOS's GUI-session
        bootstrap, and the window never appears.
        """
        self._socket_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._socket_path.parent.chmod(0o700)
        logger.info("Starting Display subprocess")
        subprocess.Popen(  # noqa: S603
            self._display_argv(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

    def _display_argv(self) -> list[str]:
        """Run the Display entry point in the current Python environment."""
        return [sys.executable, "-P", "-m", "punt_lux.cli", "display",
                "serve", "--socket", str(self._socket_path)]  # fmt: skip

    def _await_ready(self, timeout: float) -> Path:
        """Block until the spawned display completes its handshake, or raise."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._probe() is SocketLiveness.READY:
                logger.info("Display subprocess ready")
                return self._socket_path
            time.sleep(0.1)
        msg = f"Display server failed to start within {timeout}s at {self._socket_path}"
        logger.warning("Display subprocess did not become ready")
        raise RuntimeError(msg)

    # -- cleanup / reap -----------------------------------------------------

    def cleanup_stale(self) -> None:
        """Unlink the socket and PID file only when no owner accepts the socket."""
        if self.is_running():
            return
        self._clear_dead_files()

    def reap_unless(self, abandon: Callable[[], bool], timeout: float = 5.0) -> bool:
        """Terminate the socket's owner and clear its files, unless ``abandon()``.

        Holds the spawn lock across kill→confirm→cleanup so a concurrent ``ensure()``
        cannot bind mid-reap; an unresolved or SIGKILL-surviving owner raises.

        ``abandon`` is called once the owner's pid is resolved and before it is
        signalled, inside the spawn-lock hold, so the decision to kill and the kill
        are one step with respect to anything the callback reads. ``True`` returns
        without killing or clearing anything.

        Returns whether the owner was signalled and confirmed gone. ``False`` means
        nothing was signalled: abandoned, already gone, or the owner changed while the
        reap was being decided.

        Lock order, outermost first: this spawn lock, then the ``ClientRegistry``
        lock, then ``DisplayConnection``'s state lock; ``ReconnectSignal``'s
        condition and ``DeathQueue``'s lock are leaves. The Hub's grace passes a
        callback that redials, so while the spawn lock is held the callback waits for
        the registry lock (an MCP thread may be finishing its own dial), takes the
        state lock, connects for up to its connect timeout (1 s) and declares the
        manifest (a send of about 2 s). Nothing waits on the spawn lock while holding
        the registry lock: the Hub's dialer is built with ``auto_spawn=False``, so it
        never calls ``ensure()`` and never takes this lock again, whether on a new
        file descriptor or from another thread. ``tests/test_client_registry.py``
        pins that, and it is the invariant that keeps this free of deadlock.
        """
        with self._spawn_lock():
            if not self.is_running():
                self._clear_dead_files_locked()
                return False
            pid = self.peer_pid()
            if pid is None:
                # TOCTOU: the owner may have exited between probe and peer read.
                if not self.is_running():
                    self._clear_dead_files_locked()
                    return False
                msg = (
                    f"display alive on {self._socket_path} but its owner could "
                    "not be resolved via the socket peer credential — refusing to reap"
                )
                raise RuntimeError(msg)
            if abandon():
                return False
            return self._reap_owner(pid, timeout)

    def _reap_owner(self, pid: int, timeout: float) -> bool:
        """Terminate ``pid`` if it still owns the socket, and clear the dead files.

        The decision to reap may have taken seconds: the owner can have exited and
        its pid been reused by an unrelated process, so the owner is resolved again
        and only the same pid is signalled. Called with the spawn lock held. Returns
        whether ``pid`` was signalled and confirmed gone.
        """
        if self.peer_pid() != pid:
            logger.warning(
                "display owner %d of %s changed while deciding to reap; not signalling",
                pid,
                self._socket_path,
            )
            if not self.is_running():
                self._clear_dead_files_locked()
            return False
        self._terminate(pid, timeout)  # raises if the owner outlives SIGKILL
        self._clear_dead_files_locked()
        return True

    def peer_pid(self) -> int | None:
        """Return the socket owner's PID via kernel peer credential, or ``None``.

        Absence is unresolvable owner (documented contract); a caller signalling
        the display must never fall back to a PID file — the socket wins on
        identity, and a PID file can be stale or reused by an unrelated process.
        """
        return SocketOwner(self._socket_path).pid()

    def _clear_dead_files(self) -> None:
        """Unlink the dead display's socket-path entry and PID file.

        Each removal logs only what the code observed: something existed at the
        socket path (or at the pid path when the socket path held nothing), and
        the pid file recorded this pid when a pid could be parsed. It does not
        say what kind of entry was removed, whether anything refused a
        connection, or whether the recorded process exists; the pid is never
        signalled.
        """
        if self.is_running():
            return  # a live owner bound the socket after confirm-dead
        pid = self._read_pid(self.pid_path)
        recorded = "" if pid is None else f" (pid file recorded pid={pid})"
        if os.path.lexists(self._socket_path) and not self._socket_path.is_dir():
            # clear a leftover file or broken symlink too — it blocks a fresh bind()
            logger.warning(
                "removing stale entry at Display socket path %s%s",
                self._socket_path,
                recorded,
            )
            self._socket_path.unlink(missing_ok=True)
        elif os.path.lexists(self.pid_path):
            logger.warning(
                "removing stale Display pid file %s%s", self.pid_path, recorded
            )
        self.remove_pid()

    @staticmethod
    def _read_pid(path: Path) -> int | None:
        """Return the pid the pid file records, or ``None`` for no usable pid."""
        # None is the contract: absent, unreadable, non-integer and out-of-range
        # all mean "no usable pid", and callers act the same on each.
        try:
            pid = int(path.read_text().strip())
        except (OSError, ValueError):
            return None
        return pid if 1 <= pid <= _MAX_PID else None

    def _terminate(self, pid: int, timeout: float) -> None:
        """Terminate *pid* (SIGTERM→SIGKILL), confirming death; raise if it survives.

        ``PermissionError`` propagates; ``os.kill`` retries EINTR itself (PEP 475).
        """
        if pid <= 0:  # never signal a process group; the caller must resolve one
            msg = f"refusing to signal non-positive PID {pid}"
            raise ValueError(msg)
        for sig, grace in ((signal.SIGTERM, timeout), (signal.SIGKILL, _SIGKILL_GRACE)):
            logger.warning(
                "sending %s to display pid=%d (from pid=%d)",
                sig.name,
                pid,
                os.getpid(),
            )
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                return  # exited
            if self._await_exit(pid, grace):
                return
        msg = f"PID {pid} survived SIGKILL"
        raise RuntimeError(msg)

    def _await_exit(self, pid: int, timeout: float) -> bool:
        """Return ``True`` once *pid* has exited (by PID slot or released socket)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with contextlib.suppress(ChildProcessError):
                os.waitpid(pid, os.WNOHANG)  # reap a child zombie; ignore non-children
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return True
            if not self.is_running():  # zombie released the socket — owner gone
                return True
            time.sleep(0.05)
        return False

    def write_pid(self) -> None:
        """Write the current process PID next to the socket file."""
        self.pid_path.write_text(str(os.getpid()))

    def remove_pid(self) -> None:
        """Remove the PID file for the socket path."""
        self.pid_path.unlink(missing_ok=True)
