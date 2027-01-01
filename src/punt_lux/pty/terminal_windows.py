"""The terminal windows the helper has shown in the Hub, one scene per session."""

from __future__ import annotations

import asyncio
from itertools import chain
from types import MappingProxyType
from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.kernel.peer_text import PeerText
from punt_lux.pty.listed_session import ListedSession
from punt_lux.pty.shown_window import ShownWindow
from punt_lux.pty.sync_plan import SyncPlan
from punt_lux.pty.terminal_scenes import TerminalScenes
from punt_lux.wire.operations import OpError

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.pty.menu_clients import TerminalClients
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.operations.query_scenes import SceneSummary


class WindowRefusedError(RuntimeError):
    """The Hub could not show or remove one terminal's window."""


class TerminalWindows:
    """Show a window per session and take it down when the session ends.

    A window is a scene; the Display drops the frame with the scene. The Hub is
    the authority on what is shown, so ``refresh`` reads it before a reconcile.
    Only scenes owned by this helper's own Hub client, or by no one, count as its
    windows. A
    quarantined scene still counts: publishing it again resets the Hub's crash
    tally and ends the quarantine, so the window is left alone and cleared only
    when its session ends.
    """

    MAX_NAMED: ClassVar[int] = 5  # failures a refusal names; the rest are counted

    _clients: TerminalClients
    _scenes: TerminalScenes
    _shown: dict[str, ShownWindow]

    def __new__(cls, clients: TerminalClients) -> Self:
        self = super().__new__(cls)
        self._clients = clients
        self._scenes = TerminalScenes()
        self._shown = {}
        return self

    @property
    def shown(self) -> frozenset[str]:
        """The session ids with a window."""
        return frozenset(self._shown)

    @property
    def titles(self) -> Mapping[str, str]:
        """Each window's title, by session id."""
        return MappingProxyType({s: w.title for s, w in self._shown.items()})

    async def refresh(self) -> None:
        """Learn which windows the Hub holds.

        Raises:
            WindowRefusedError: The Hub is unreachable or refused the query.
        """
        try:
            result = await self._clients.client().scene.ls()
        except OSError as error:
            raise self._unreadable(str(error)) from error
        if isinstance(result, OpError):
            raise self._unreadable(result.reason)
        mine = self._clients.client().identity
        titles = {frame.frame_id: frame.title for frame in result.frames}
        self._shown = {
            self._scenes.session_of(scene.local_id): ShownWindow(
                titles.get(scene.frame_id, ""), scene.status == "quarantined"
            )
            for scene in result.scenes
            if self._scenes.owns(scene.local_id) and self._is_mine(scene, mine)
        }
        self._clients.launches.observed(self._shown)

    async def open(self, session: ListedSession) -> None:
        """Show ``session`` in its own window, titled with its label.

        A window already so titled is not sent again, nor is a quarantined one.

        Raises:
            WindowRefusedError: The Hub is unreachable or refused the scene.
        """
        launches = self._clients.launches
        if launches.needs_refresh(session.session):
            await self.refresh()
        window = self._shown.get(session.session)
        if window is not None and window.keeps(session.label):
            return
        request = self._scenes.for_session(session)
        try:
            launch = await launches.attempt(session.session)
            with launch.serving():
                result = await self._clients.client().scene.show(request)
        except OSError as error:
            raise self._failure("shown", session.session, str(error)) from error
        if isinstance(result, OpError):
            raise self._failure("shown", session.session, result.reason)
        launches.finished(session.session)
        self._shown[session.session] = ShownWindow(session.label)

    async def close(self, session_id: str) -> None:
        """Remove ``session_id``'s window and nothing else.

        Raises:
            WindowRefusedError: The Hub is unreachable or refused the removal;
                a window it no longer holds is removed.
        """
        self._clients.launches.finished(session_id)
        if session_id not in self._shown:
            return
        scene = self._scenes.scene_id(session_id)
        try:
            result = await self._clients.client().scene.clear(scene)
        except OSError as error:
            raise self._failure("removed", session_id, str(error)) from error
        # not_found: the Hub removed it already, as it does for an end owed to an
        # absent owner; the window is gone, which is what was asked.
        if isinstance(result, OpError) and result.code != "not_found":
            raise self._failure("removed", session_id, result.reason)
        self._shown.pop(session_id, None)

    async def clear(self, *, deadline: float | None = None) -> None:
        """Remove every window this helper shows, as it stops.

        Raises:
            WindowRefusedError: One or more windows could not be removed; it
                names each.
        """
        self._clients.launches.retain(())
        failures: list[str] = []

        async def remove(session: str) -> None:
            try:
                await self.close(session)
            except WindowRefusedError as error:
                failures.append(str(error))

        # All windows share one shutdown deadline. A slow reply for one
        # must not prevent another request from reaching the Hub.
        try:
            async with asyncio.timeout_at(deadline), asyncio.TaskGroup() as tasks:
                for session in sorted(self._shown):
                    tasks.create_task(remove(session))
        except TimeoutError as error:
            unfinished = len(self._shown) - len(failures)
            message = f"cleanup timed out: {unfinished} unfinished"
            if failures:
                message += f"; {self._summary(sorted(failures))}"
            raise WindowRefusedError(message) from error
        if failures:
            raise WindowRefusedError(self._summary(sorted(failures)))

    async def apply(self, plan: SyncPlan) -> None:
        """Open and close every window the plan names.

        A window the Hub refuses does not hold back the others.

        Raises:
            WindowRefusedError: One or more windows failed; it names each.
        """
        self._clients.launches.retain(session.session for session in plan.opened)
        steps = chain(
            (self.close(session_id) for session_id in plan.closed),
            (self.open(session) for session in plan.opened),
        )
        failures: list[str] = []
        for step in steps:
            try:
                await step
            except WindowRefusedError as error:
                failures.append(str(error))
        if failures:
            raise WindowRefusedError(self._summary(failures))

    @staticmethod
    def _is_mine(scene: SceneSummary, mine: ClientIdentity) -> bool:
        """Say whether ``scene`` is a window of this helper.

        A window is the helper's when it has an owner and every owner is the same
        Hub client: the declarations may differ in a field that is no part of the
        connection id, as a release that declared no friendly name differs from
        this one. A scene nobody owns, or one with another client among its owners,
        is never touched: another terminal daemon may still hold its shell.
        """
        return bool(scene.owners) and all(
            owner.identity is not None
            and owner.identity.connection_id == mine.connection_id
            for owner in scene.owners
        )

    @classmethod
    def _summary(cls, failures: list[str]) -> str:
        """Join the first few failures, each already bounded, and count the rest."""
        named = failures[: cls.MAX_NAMED]
        if len(failures) > cls.MAX_NAMED:
            named.append(f"and {len(failures) - cls.MAX_NAMED} more")
        return "; ".join(named)

    @staticmethod
    def _unreadable(reason: str) -> WindowRefusedError:
        """Return the refusal for a window list that could not be read."""
        return WindowRefusedError(
            f"terminal windows unreadable: {PeerText(reason).logged()}"
        )

    @staticmethod
    def _failure(what: str, session_id: str, reason: str) -> WindowRefusedError:
        """Return the refusal for a window not ``what``; the Hub chose ``reason``."""
        # Each piece is bounded here, so a list of refusals names every window.
        shown, window = PeerText(reason).line(64), PeerText(session_id).line(32)
        return WindowRefusedError(f"terminal {window} not {what}: {shown}")
