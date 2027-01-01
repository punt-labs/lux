"""Retain an explicit close while the owning terminal helper is unavailable."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Self, final

from pydantic import BaseModel, ConfigDict, TypeAdapter

from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.display.settings.save_retry import SaveRetry
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.id_separator import ID_SEPARATOR
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.replica.frame import Frame
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.identity import HubScopedKey
    from punt_lux.wire.model.messages.scene import SceneMessage


class ClosedShell(BaseModel):
    """Identify an exact shell by host, scoped owner window and daemon session."""

    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")
    host: str
    window: str
    session: str

    @classmethod
    def of(cls, frame: Frame) -> Self | None:
        """Match only the daemon's one-session owner window, never an arbitrary tab."""
        scene = frame.scenes.get(frame.frame_id)
        if scene is None or scene.frame_end_action != "owner":
            return None
        match scene.elements:
            case [TerminalElement(session=session)] if frame.frame_id.endswith(
                ID_SEPARATOR + "terminal-" + session
            ):
                return cls(
                    host=frame.hub.hostname, window=frame.frame_id, session=session
                )
            case _:
                return None

    def request(self, frame: Frame) -> RemoteEventHandlerInvocation:
        """Address the returning window by this Hub's generation of the same shell."""
        return RemoteEventHandlerInvocation(
            element_id=self.window,
            scene_id=self.window,
            action="frame_end",
            event_kind="frame_end",
            hub_token=frame.hub.wire_token,
            value=frame.scenes[self.window].frame_generation.model_dump(),
        )


@final
class OfflineEnds:
    """Keep desired absence until the owner's empty scene acknowledges removal."""

    _closed: set[ClosedShell]
    _sent: dict[ClosedShell, tuple[FrameGeneration, SaveRetry]]
    _file: RoomsFile | None
    _report: ErrorRecorder
    _retry: SaveRetry
    _loaded: bool
    _clock: Callable[[], float]
    __slots__ = ("_clock", "_closed", "_file", "_loaded", "_report", "_retry", "_sent")

    def __new__(cls, clock: Callable[[], float] = time.monotonic) -> Self:
        self = super().__new__(cls)
        self._closed = set()
        self._sent = {}
        self._file = None
        self._loaded = False
        self._report = lambda _severity, _message, _context: None
        self._clock = clock
        self._retry = SaveRetry(clock)
        return self

    def start(self, report: ErrorRecorder) -> None:
        """Load the Display's private close requests beside the layout."""
        self.open(
            RoomsFile(RoomsFile.at_home().path.with_name("closed-terminals.json")),
            report,
        )

    def open(self, file: RoomsFile, report: ErrorRecorder) -> None:
        """Read the requests before admitting any returning frames."""
        self._report = report
        self._file = file
        try:
            self._load(file)
        except OSError:
            self._failed(file)

    def _load(self, file: RoomsFile) -> None:
        """Merge pending closes with the saved set before the first write."""
        try:
            rows = TypeAdapter(list[ClosedShell]).validate_python(
                file.read().get("closed", [])
            )
        except ValueError:
            moved = file.set_aside()
            self._report(
                "warning",
                "Invalid saved terminal closes; moved the unreadable file aside.",
                str(moved),
            )
        else:
            self._closed.update(rows)
        self._loaded = True

    def close(self, frame: Frame) -> None:
        """Remember an offline close immediately, even when saving fails."""
        if shell := ClosedShell.of(frame):
            self._closed.add(shell)
            self._save()

    def retry(self) -> None:
        """Retry a failed save with the current set of requests."""
        if self._retry.is_owed and self._retry.is_due:
            self._save()

    def _save(self) -> None:
        if self._file is None:
            return
        try:
            if not self._loaded:
                self._load(self._file)
            self._file.write({"closed": [shell.model_dump() for shell in self._closed]})
        except OSError:
            self._failed(self._file)
        else:
            self._retry.succeeded()

    def _failed(self, file: RoomsFile) -> None:
        if self._retry.failed():
            self._report(
                "warning",
                "Cannot persist terminal closes. Retrying; restarting now may "
                "restore a closed window.",
                str(file.path),
            )

    def reconcile(
        self, frame: Frame, emit: Callable[[RemoteEventHandlerInvocation], None]
    ) -> bool:
        """Reconcile desired absence until the same shell's owner removes it.

        The Hub coalesces in-flight requests for a showing. The terminal
        helper's end is idempotent for one daemon session; input and launcher
        actions never enter this retry path.
        """
        if not self._closed:
            return False
        shell = ClosedShell.of(frame)
        if shell is None or shell not in self._closed:
            return False
        generation = frame.scenes[frame.frame_id].frame_generation
        prior = self._sent.get(shell)
        if not prior or prior[0] != generation:
            self._sent[shell] = generation, SaveRetry(self._clock)
        retry = self._sent[shell][1]
        if not retry.is_owed or retry.is_due:
            emit(shell.request(frame))
            retry.failed()
        return True

    def removed(self, key: HubScopedKey, msg: SceneMessage) -> None:
        """Retire only a request answered by its own showing."""
        for shell, (generation, _) in tuple(self._sent.items()):
            if (key.hub.hostname, key.local, msg.frame_generation) == (
                shell.host,
                shell.window,
                generation,
            ):
                del self._sent[shell]
                self._closed.discard(shell)
                self._save()
