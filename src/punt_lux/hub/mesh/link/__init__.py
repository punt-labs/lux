"""Direct Room transport for a Hub event loop. No listener until introduction."""

from __future__ import annotations

import asyncio
import logging
import secrets
import socket
from collections.abc import Awaitable, Callable, Coroutine, Sequence
from contextlib import ExitStack
from typing import Self, final

from punt_lux.hub.mesh.link.admission import Admission
from punt_lux.hub.mesh.link.channel import Channel
from punt_lux.hub.mesh.link.identity import Introduction, MeshCredentials, Peer
from punt_lux.hub.mesh.link.session import RoomSession

__all__ = ["MeshCredentials", "Peer", "RoomMesh", "RoomSession"]
_log = logging.getLogger(__name__)
_FAILURES = (OSError, ValueError, EOFError)


@final
class RoomMesh:
    """Own one local store's opt-in listener, retry tasks and admitted links."""

    _local: Peer
    _material: MeshCredentials
    _handler: Callable[[RoomSession], Awaitable[None]]
    _roster: Admission
    _sessions: dict[Peer, RoomSession]
    _tasks: set[asyncio.Task[None]]
    _workers: dict[asyncio.Task[None], Peer]
    _slots: asyncio.Semaphore
    _inbound: int
    _closed: bool

    def __new__(
        cls,
        local: Introduction,
        credentials: MeshCredentials,
        handler: Callable[[RoomSession], Awaitable[None]],
    ) -> Self:
        self = super().__new__(cls)
        self._local = Peer.pin(local)
        self._material = credentials
        self._handler = handler
        self._roster = Admission(self._local, "", -1, ())
        self._sessions = {}
        self._tasks = set()
        self._workers = {}
        self._slots = asyncio.Semaphore(4)
        self._inbound = 0
        self._closed = False
        return self

    def update(
        self, layout_id: str, revision: int, peers: Sequence[Introduction]
    ) -> None:
        """Apply an authenticated complete roster including self, on the Hub loop."""
        if self._closed or (
            self._roster.layout_id and self._roster.layout_id != layout_id
        ):
            raise ValueError("create a fresh mesh for a new layout or consent")
        snapshot = self._roster.snapshot(layout_id, revision, peers)
        if revision < self._roster.revision:
            return
        if revision == self._roster.revision:
            if snapshot != self._roster:
                raise ValueError("conflicting Room roster")
            return
        self._replace(snapshot)

    def remote_ids(self) -> tuple[str, ...]:
        """Include offline peers from the latest accepted roster only."""
        if self._local not in self._roster.peers:
            return ()
        return tuple(p.instance_id for p in self._roster.peers if p != self._local)

    def _replace(self, roster: Admission) -> None:
        self._roster = roster
        if self._local not in roster.peers:
            self._stop()
            return
        self._withdraw_absent()
        if self._local not in self._workers.values():
            self._spawn(self._listen(), self._local)
        for peer in roster.peers:
            if (
                self._local.instance_id < peer.instance_id
                and peer not in self._workers.values()
            ):
                self._spawn(self._dial(peer), peer)

    def _withdraw_absent(self) -> None:
        for task, peer in tuple(self._workers.items()):
            if peer not in self._roster.peers:
                self._workers.pop(task)
                task.cancel()
        for peer in tuple(self._sessions):
            if peer not in self._roster.peers:
                self._sessions.pop(peer).retire()

    def _stop(self) -> None:
        for session in self._sessions.values():
            session.retire()
        self._sessions.clear()
        for task in self._workers:
            task.cancel()
        self._workers.clear()

    def revoke(self) -> None:
        """Stop traffic immediately, before awaiting any worker cleanup."""
        self._closed = True
        self._stop()

    async def close(self) -> None:
        """Permanently withdraw consent and join pending work."""
        self.revoke()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def _spawn(
        self, job: Coroutine[object, object, None], peer: Peer
    ) -> asyncio.Task[None]:
        task = asyncio.create_task(job)
        self._tasks.add(task)
        self._workers[task] = peer
        task.add_done_callback(self._finished)
        return task

    def _finished(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        self._workers.pop(task, None)
        if not task.cancelled() and (error := task.exception()):
            _log.error("Room worker stopped: %s", type(error).__name__)

    @staticmethod
    async def _retry(delay: float, error: BaseException) -> float:
        _log.warning(
            "Room link unavailable (%s); check enrollment and "
            "private endpoint; retrying",
            type(error).__name__,
        )
        await asyncio.sleep(secrets.SystemRandom().uniform(delay / 2, delay))
        return min(30, 2 * delay)

    async def _listen(self) -> None:
        delay = 0.25
        while True:
            try:
                with self._local.socket() as listener:
                    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    listener.bind((self._local.host, self._local.port))
                    listener.listen(4)
                    while True:
                        sock, _ = await asyncio.get_running_loop().sock_accept(listener)
                        delay = 0.25
                        if self._slots.locked():
                            sock.close()
                        else:
                            self._schedule(sock)
                        # A nonempty kernel backlog may satisfy sock_accept inline.
                        # Let the last accepted task claim its slot before the next.
                        await asyncio.sleep(0)
            except OSError as exc:
                delay = await self._retry(delay, exc)

    def _schedule(self, sock: socket.socket) -> None:
        def release(_: asyncio.Task[None]) -> None:
            sock.close()

        task = self._spawn(self._accept(sock), self._local)
        task.add_done_callback(release)

    async def _accept(self, sock: socket.socket) -> None:
        if self._slots.locked() or self._inbound >= self._roster.inbound_limit():
            return
        await self._slots.acquire()
        self._inbound += 1
        try:
            await self._run(sock, None)
        except _FAILURES as exc:
            _log.info("Room connection closed (%s)", type(exc).__name__)

    async def _dial(self, peer: Peer) -> None:
        delay = 0.25
        while True:
            try:
                with peer.socket() as sock:
                    await self._slots.acquire()
                    await self._run(sock, peer)
                raise ConnectionError("Room session ended")
            except _FAILURES as exc:
                delay = await self._retry(delay, exc)

    async def _run(self, sock: socket.socket, target: Peer | None) -> None:
        roster = self._roster
        with ExitStack() as cleanup:
            try:
                async with asyncio.timeout(5):
                    channel = await Channel.open(
                        sock, self._local, self._material, target
                    )
                    cleanup.callback(channel.abort)
                    session = await roster.exchange(channel, target)
                    self._reserve(roster, session)
                    cleanup.callback(self._release_session, session)
                    await roster.confirm(channel, session)
            finally:
                if target is None:
                    self._inbound -= 1
                self._slots.release()
            await session.serve(self._dispatch)

    async def _dispatch(self, session: RoomSession) -> None:
        try:
            await self._handler(session)
        except _FAILURES:
            raise
        except Exception as exc:
            _log.error(
                "Room application failed (%s); retiring session", type(exc).__name__
            )
            raise ConnectionError("Room application failed") from exc

    def _reserve(self, roster: Admission, session: RoomSession) -> None:
        if roster is not self._roster or self._closed or session.peer in self._sessions:
            raise ValueError("stale or duplicate Room session")
        self._sessions[session.peer] = session
        task = asyncio.current_task()
        if task is not None:
            self._workers[task] = session.peer

    def _release_session(self, session: RoomSession) -> None:
        session.retire()
        if self._sessions.get(session.peer) is session:
            del self._sessions[session.peer]
