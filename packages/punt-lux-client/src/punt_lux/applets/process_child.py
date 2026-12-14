"""ProcessChild — one subprocess, owned from spawn to reap, and its call's leash.

A child process query runs on a worker thread that waits on its child with
``communicate``. A thread cannot be cancelled, so when the work it serves is
cancelled the only way to end the wait is to end the child: ``communicate`` then
returns and the thread with it.

Each call owns its own children. The coroutine that hands a job to a worker thread
makes a :class:`ProcessLeash` and binds it to its context; ``asyncio.to_thread`` carries
that context into the thread, so the child process the job starts is attached to the
leash of the call that asked for it, however many layers sit between. Cancelling
that call ends that call's children and nothing else -- there is no registry of
children, and no state that outlives the call.

A child leads its own process group, so ending it ends whatever it started too: a
grandchild that inherited the pipes would otherwise keep ``communicate`` waiting
after child process itself was gone.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import subprocess
import threading
import time
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Self, final

from punt_lux.applets.process_exit import ProcessCancelledError, ProcessExit
from punt_lux.kernel.programmer_error import ProgrammerError

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

logger = logging.getLogger(__name__)

__all__ = ["ProcessChild", "ProcessLeash"]

# How long to wait for a child to be reaped once it has been ended. A killed
# process group answers at once; a child still alive after this is stuck in the
# kernel, and the thread must not wait on it for ever.
_REAP_SECONDS = 5.0

# How long a refused group signal waits for the leader's exit to show. The kernel
# can refuse the signal a few milliseconds before it reports the exit of a leader
# it is tearing down; a leader still running after this is stuck, not dying.
_EXIT_VISIBLE_SECONDS = 0.5


@final
class ProcessLeash:
    """Let one call end the children it started, and no one else's."""

    _cancelled: bool
    _children: set[ProcessChild]
    _lock: threading.Lock
    __slots__ = ("_cancelled", "_children", "_lock")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._cancelled = False
        self._lock = threading.Lock()
        self._children = set()
        return self

    @staticmethod
    def current() -> ProcessLeash:
        """Return the leash of the call this thread is working for.

        Only a thread started by :meth:`served` -- or by ``asyncio.to_thread``
        inside it -- carries a leash. A thread nobody bound one to (the CLI, a
        test, a thread started by hand) gets a fresh leash that nothing holds, so
        what it starts is never cancelled: it belongs to no call that could be.
        """
        bound = _BOUND.get()
        return ProcessLeash() if bound is None else bound

    @property
    def cancelled(self) -> bool:
        """Whether the call this leash belongs to has been cancelled."""
        with self._lock:
            return self._cancelled

    @contextmanager
    def bound(self) -> Generator[Self]:
        """Make this the leash of every thread started from the calling context."""
        token = _BOUND.set(self)
        try:
            yield self
        finally:
            _BOUND.reset(token)

    async def served(self, job: Callable[[], None]) -> None:
        """Run *job* on a worker thread as this call; cancelling ends its child process.

        A worker thread cannot be cancelled, only outwaited, and the process
        waits for it before it can exit. So cancellation ends the children this
        call started and the thread returns with them; another call is untouched.
        The job that was waiting on one of them ends with
        :class:`ProcessCancelledError` -- a ``BaseException``, so no failure boundary
        on the thread reports it -- which is logged here at DEBUG, being an ending
        and not a failure, since nobody awaits that thread any more.
        """

        def run() -> None:
            try:
                job()
            except ProcessCancelledError as cancelled:
                logger.debug("call was cancelled; child ended: %s", cancelled)

        with self.bound():
            try:
                await asyncio.to_thread(run)
            except asyncio.CancelledError:
                self.cancel()
                raise

    def attach(self, child: ProcessChild) -> None:
        """Hold *child* as one of this call's; end it at once if the call is cancelled.

        A child ended here reads as cancelled when its caller waits on it, so no
        answer needs to come back.
        """
        with self._lock:
            if not self._cancelled:
                self._children.add(child)
                return
        child.end()

    def detach(self, child: ProcessChild) -> None:
        """Let go of *child*, which has finished and needs ending by no one."""
        with self._lock:
            self._children.discard(child)

    def cancel(self) -> None:
        """End every child this call has running, and admit no later one.

        Every child is tried whatever any of them raises. After the last, the
        first failure is raised with the others as notes; a :class:`ProgrammerError`
        (a broken rule) comes before any ordinary failure, and a later one never
        replaces an earlier one.
        """
        with self._lock:
            self._cancelled = True
            pending = deque(self._children)
        rules: list[Exception] = []
        failures: list[Exception] = []
        while pending:
            child = pending.popleft()
            try:
                failures.extend(self._ended(child))
            except ProgrammerError as rule:
                logger.exception("ending a child broke a rule: pid=%d", child.pid)
                rules.append(rule)
        self._raise_first([*rules, *failures])

    @staticmethod
    def _ended(child: ProcessChild) -> list[Exception]:
        """End *child*; return its failure, if any, for the caller to raise later."""
        try:
            child.end()
        except ProgrammerError:
            raise
        except Exception as error:
            logger.exception("ending a child failed: pid=%d", child.pid)
            return [error]
        return []

    @staticmethod
    def _raise_first(failures: list[Exception]) -> None:
        """Raise the first of *failures* with the others as notes; none, return."""
        if not failures:
            return
        first, *rest = failures
        for error in rest:
            first.add_note(f"also failed: {error!r}")
        raise first


# None is the documented state of a thread with no call behind it.
_BOUND: ContextVar[ProcessLeash | None] = ContextVar("process_leash", default=None)


@final
class ProcessChild:
    """One spawned child process and the wait on it, held by its call's leash."""

    _argv: tuple[str, ...]
    _leash: ProcessLeash
    _process: subprocess.Popen[str]
    __slots__ = ("_argv", "_leash", "_process")

    def __new__(cls, argv: list[str], leash: ProcessLeash) -> Self:
        """Start *argv* under *leash*; raises OSError if it cannot be started."""
        self = super().__new__(cls)
        self._argv = tuple(argv)
        self._leash = leash
        self._process = subprocess.Popen(  # noqa: S603  # caller-owned argv; no shell
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        leash.attach(self)
        return self

    @property
    def pid(self) -> int:
        """The process id of the child, which is also its process group's."""
        return self._process.pid

    @property
    def pipes_open(self) -> bool:
        """Whether the child's output pipes are still held open."""
        return any(
            pipe is not None and not pipe.closed
            for pipe in (self._process.stdout, self._process.stderr)
        )

    def end(self) -> None:
        """End the child and everything it started; a child already gone is fine.

        The group is signalled while its leader is still unreaped: a leader that
        has exited but not been waited for is a zombie whose group a grandchild
        may still hold, and polling it first would reap the leader and skip the
        signal. Only a leader some wait already reaped (``returncode`` is set) is
        left alone, since its process id may belong to another process by now.
        """
        if self._process.returncode is not None:
            return
        self._signal_group()

    def _signal_group(self) -> None:
        """SIGKILL the child's group; a group with nothing left to signal is fine.

        The leader may have exited between the caller's check and the signal
        (``ProcessLookupError``). A refusal (``PermissionError``) while the leader
        is still running is raised once the leader's exit has had a moment to
        show; a refusal after it exited is settled by :meth:`_sweep_group`.
        """
        try:
            os.killpg(self._process.pid, signal.SIGKILL)
        except ProcessLookupError:
            return
        except PermissionError:
            if not self._leader_exit_visible():
                raise
            self._sweep_group()

    def _leader_exit_visible(self) -> bool:
        """Wait briefly for the leader's exit to show, and reap it when it does.

        The kernel refuses a group signal a few milliseconds before the exit of a
        leader it is tearing down is visible, and ``poll`` answers ``None`` without
        checking while another thread waits in ``communicate``. So a leader that
        looks alive is polled until it shows its exit or the wait runs out.
        """
        deadline = time.monotonic() + _EXIT_VISIBLE_SECONDS
        while self._process.poll() is None:
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.002)
        return True

    def _sweep_group(self) -> None:
        """Signal the group once more after its leader was reaped.

        macOS refuses to signal a group whose only member is an unreaped zombie,
        where Linux succeeds, so the first refusal proves nothing about the other
        members. With the leader reaped the group holds only what it started:
        ``ProcessLookupError`` means it is empty, success means a remaining member
        was just killed, and a second refusal is logged at warning and left (a
        zombie member that is not this child's produces the same refusal, so
        raising would fail healthy cancels).

        The group id is the leader's pid, which was reaped an instant ago. The
        leader must be reaped first, because macOS answers ``PermissionError``
        for as long as it is an unreaped zombie. Pids are allocated sequentially,
        so one is reused only after the counter wraps the whole pid space, which
        cannot happen in the microseconds between the reap and this signal; and a
        group that still has members keeps its id from being reused at all. The
        child leads its own group (``start_new_session=True``), so the id is the
        leader's pid and never a group shared with this process.
        """
        try:
            os.killpg(self._process.pid, signal.SIGKILL)
        except ProcessLookupError:
            return
        except PermissionError:
            logger.warning(
                "process group %d: killpg refused with EPERM after the leader "
                "was reaped",
                self._process.pid,
            )

    def output(self, timeout: float) -> ProcessExit:
        """Return what the child wrote and how it exited, once it ends.

        On a timeout the child is ended and reaped, leaving no zombie, and
        ``subprocess.TimeoutExpired`` is raised for the caller to word. A child
        ended because its call was cancelled raises :class:`ProcessCancelledError`
        instead of returning the status of the kill.
        """
        try:
            stdout, stderr = self._process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            self._reaped()
            if self._leash.cancelled:
                raise ProcessCancelledError.ending(self._argv) from None
            raise
        finally:
            self._leash.detach(self)
        if self._leash.cancelled:
            raise ProcessCancelledError.ending(self._argv)
        return ProcessExit(stdout, stderr, self._process.returncode)

    def _reaped(self) -> None:
        """End the child and wait for it, giving up loudly rather than hanging."""
        self.end()
        try:
            self._process.communicate(timeout=_REAP_SECONDS)
        except subprocess.TimeoutExpired:
            logger.error(
                "child's output did not finish after being ended: pid=%d",
                self._process.pid,
            )
            self._close_pipes()

    def _close_pipes(self) -> None:
        """Close the child's output pipes, which a stuck grandchild still holds."""
        for pipe in (self._process.stdout, self._process.stderr):
            if pipe is not None:
                pipe.close()
