"""The display perf query port."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from punt_lux.wire.operations.common import OpError
    from punt_lux.wire.operations.display_perf import DisplayPerf


@runtime_checkable
class DisplayPerfOps(Protocol):
    """The ops surface :mod:`punt_lux.commands.display_perf` reads."""

    def get_display_perf(self) -> DisplayPerf | OpError:
        """Return the display's frame-smoothness readout, proxied."""
        ...
