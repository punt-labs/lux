"""``TerminalClickHost`` — what a terminal element answers when its text is clicked."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.wire.model.path_interaction import PathClicked
from punt_lux.wire.model.remote_dispatch_spec import RemoteDispatchSpec

__all__ = ["TerminalClickHost"]


class TerminalClickHost:
    """Mixin: an element whose screen text fires path clicks."""

    __slots__ = ()

    if TYPE_CHECKING:
        # Provided by the composing ``Element``.
        @property
        def id(self) -> str: ...

    def _remote_dispatch_specs(self) -> tuple[RemoteDispatchSpec, ...]:
        """Return the path click's spec, dispatched under the element id."""
        return (RemoteDispatchSpec(PathClicked, self.id, "path_clicked"),)
