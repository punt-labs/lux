"""SavedRooms -- what rooms.json is to hold, and getting it there."""

from __future__ import annotations

import logging
import re
import time
from dataclasses import replace
from typing import TYPE_CHECKING, ClassVar, Self, final
from uuid import uuid4

from punt_lux.display.settings.rooms_content import RoomsContent
from punt_lux.display.settings.save_retry import SaveRetry
from punt_lux.display.settings.stop_guard import Unguarded

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.settings.rooms_file import RoomsFile
    from punt_lux.display.settings.stop_guard import StopGuard
    from punt_lux.display.tiling.place_key import PlaceKey

logger = logging.getLogger(__name__)

__all__ = ["SavedRooms"]


@final
class SavedRooms:
    """Write the layout once it is still, and keep trying until it holds.

    Writing costs a painted frame, so a change waits until no other has followed
    it for a second. Nothing is read or written until :meth:`open` names a file.
    A file that was never read in is moved aside before anything is written.
    """

    _SETTLE_SECONDS: ClassVar[float] = 1.0

    _clock: Callable[[], float]
    _changed_at: float
    _file: RoomsFile | None  # PY-TS-14 OK: None until there is a file
    _guard: StopGuard
    _held: RoomsContent  # what the file should hold
    _is_unsaved: bool
    _layout_id: str
    _persisted: bool
    _confirmed: dict[PlaceKey, tuple[str, bool, bool]]
    _record_error: ErrorRecorder
    _retry: SaveRetry
    _unread: str  # why the file was never read in; empty once it has been
    __slots__ = (
        "_changed_at",
        "_clock",
        "_confirmed",
        "_file",
        "_guard",
        "_held",
        "_is_unsaved",
        "_layout_id",
        "_persisted",
        "_record_error",
        "_retry",
        "_unread",
    )

    def __new__(
        cls,
        clock: Callable[[], float] = time.monotonic,
        guard: StopGuard | None = None,  # PY-TS-14 OK: None guards nothing
    ) -> Self:
        self = super().__new__(cls)
        self._clock = clock
        self._changed_at = 0.0
        self._file = None
        self._guard = guard or Unguarded()
        self._held = RoomsContent()
        self._is_unsaved = False
        self._layout_id = uuid4().hex
        self._persisted = False
        self._confirmed = {}
        self._record_error = lambda _severity, _message, _context: None
        self._retry = SaveRetry(clock)
        self._unread = ""
        return self

    @property
    def is_open(self) -> bool:
        """Return whether there is a file to keep."""
        return self._file is not None

    def open(self, file: RoomsFile, record_error: ErrorRecorder) -> RoomsContent:
        """Keep ``file`` from here on; return what it holds.

        A file that cannot be understood is set aside and counts as empty.
        """
        self._file = file
        self._record_error = record_error
        try:
            raw = file.read()
            self._held = RoomsContent.from_dict(raw) if raw else RoomsContent()
        except OSError as exc:
            self._unread = f"cannot read the layout file ({exc})"
            self._report(
                f"{self._unread}, starting afresh; it is moved aside before a save"
            )
        except ValueError as exc:
            self._unread = f"cannot read the layout file ({exc})"
            try:
                self._move_aside(file)
            except OSError as error:
                self._report(f"{self._unread} or move it ({error})")
            else:
                self._identify(None)
        else:
            self._identify(raw.get("layout_id"))
        return replace(
            self._held, layout=replace(self._held.layout, confirmed=self.confirmed)
        )

    @property
    def layout_id(self) -> str:
        """Return the durable identity only after a successful read or save."""
        if not self._persisted or self._unread or self._retry.is_owed:
            return ""
        return self._layout_id

    def confirmed(self, place: PlaceKey, assignment: tuple[str, bool, bool]) -> str:
        """Withhold authority while placement differs from its durable record."""
        if self._confirmed.get(place) != assignment:
            return ""
        return self.layout_id

    def _confirm(self) -> None:
        self._persisted = True
        self._confirmed = {
            p.place: (p.room, p.kind == "docked", p.user_placed)
            for p in self._held.layout.places
        }

    def _identify(self, raw: object) -> None:
        """Persist the layout identity before frames arrive or a move is made."""
        if isinstance(raw, str) and re.fullmatch("[0-9a-f]{32}", raw):
            self._layout_id = raw
            self._confirm()
            return
        if raw is not None:
            self._report("Invalid layout ID; assigning a new ID for this layout.")
        self._is_unsaved = True
        self._save()

    def hold(self, content: RoomsContent) -> None:
        """Save ``content`` once it is still, or when a retry is due."""
        now = self._clock()
        if content != self._held:
            self._held = content
            self._is_unsaved = True
            self._changed_at = now
        if self._is_unsaved and (
            self._retry.is_due
            if self._retry.is_owed
            else now - self._changed_at >= self._SETTLE_SECONDS
        ):
            self._save()
        self._guard_the_wait()

    def save_owed(self) -> None:
        """Try an unsaved change now: there is no later to wait for."""
        if self._is_unsaved:
            self._save()
        self._guard_the_wait()

    def _guard_the_wait(self) -> None:
        # A save that is failing is not worth holding a stop back for.
        if self._is_unsaved and not self._retry.is_owed:
            self._guard.arm(self._flush)
        else:
            self._guard.disarm()

    def _flush(self) -> None:
        """Write what is held as the process stops; touches no other state."""
        if self._file is None:
            return
        try:
            self._write_over(self._file)
        except OSError:
            logger.warning("the layout could not be saved on stop", exc_info=True)

    def _save(self) -> None:
        if self._file is None:
            return
        try:
            self._write_over(self._file)
        except OSError as exc:
            if self._retry.failed():
                self._report(
                    f"cannot save the layout ({exc}); still trying, and a restart "
                    "before it works may bring the earlier one back"
                )
            return
        self._is_unsaved = False
        self._confirm()
        if self._retry.succeeded():
            logger.info("layout saved after failing")

    def _write_over(self, file: RoomsFile) -> None:
        """Lay what is held over the file, keeping keys this version does not know.

        Raises:
            OSError: the file cannot be written, or cannot be moved aside first.
        """
        on_disk: dict[str, object] = {}
        if not self._unread:
            try:
                on_disk = file.read()
                if on_disk:
                    if self._persisted and on_disk.get("layout_id") != self._layout_id:
                        raise OSError(
                            "layout identity changed on disk; reopen the Display"
                        )
                    RoomsContent.from_dict(on_disk)
            except ValueError as exc:
                self._unread = f"cannot read the layout file ({exc})"
                on_disk = {}
        if self._unread:
            self._move_aside(file)
        if self._held.layout.ambiguous:
            raise OSError("two windows claim one saved placement")
        file.write(self._held.over(on_disk) | {"layout_id": self._layout_id})

    def _move_aside(self, file: RoomsFile) -> None:
        """Move the file that was never read in out of the way.

        Raises:
            OSError: it cannot be moved, so nothing may be written over it.
        """
        try:
            moved_to = file.set_aside()
        except FileNotFoundError:
            pass  # gone already: nothing to keep
        else:
            self._report(f"{self._unread}; moved it to {moved_to}")
        self._unread = ""

    def _report(self, message: str) -> None:
        context = "" if self._file is None else str(self._file.path)
        logger.warning("%s: %s", context, message)
        self._record_error("warning", message, context)
