"""What a hand-over record holds, restored one way for rehearsal and adoption."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.pty.core import SessionCore
from punt_lux.pty.dispatch import SessionDispatch
from punt_lux.pty.held_socket import HeldSocket
from punt_lux.pty.launcher_catalogue import LauncherCatalogue
from punt_lux.pty.launcher_file import LauncherFile
from punt_lux.terminal.ffi_snapshot import SnapshotError

if TYPE_CHECKING:
    from punt_lux.pty.record_fields import RecordFields
    from punt_lux.terminal.daemon_claim import DaemonClaim
    from punt_lux.terminal.local_endpoint import LocalEndpoint


@final
class CarriedState:
    """A daemon's record: its socket, sessions and theme."""

    _record: RecordFields
    _socket: HeldSocket

    def __new__(cls, record: RecordFields) -> Self:
        self = super().__new__(cls)
        self._record, self._socket = record, HeldSocket.from_record(record)
        return self

    @staticmethod
    def written(
        claim: DaemonClaim,
        endpoint: LocalEndpoint,
        dispatch: SessionDispatch,
        core: SessionCore,
    ) -> dict[str, object]:
        """Return the record of a daemon, in the fields this class reads back."""
        return {
            **HeldSocket.holding(claim, endpoint).record(),
            "theme": dispatch.themes.theme,
            "core": core.record(),
        }

    @property
    def socket(self) -> HeldSocket:
        return self._socket

    def restore(self, core: SessionCore, dispatch: SessionDispatch) -> None:
        """Give ``core`` and ``dispatch`` what was carried."""
        core.restore(self._record.child("core"))
        theme = self._record.text("theme")
        dispatch.themes.resume("light" if theme == "light" else "dark")

    def rehearse(self) -> None:
        """Restore everything into a throwaway, touching no descriptor or process.

        Raises:
            SnapshotError: A screen it holds will not restore.
        """
        core = SessionCore(catalogue=LauncherCatalogue(LauncherFile.default()))
        self.restore(core, SessionDispatch(core))
        if lost := core.unrestored:
            raise SnapshotError(lost[0])
