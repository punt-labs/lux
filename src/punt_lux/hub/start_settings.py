"""StartSettings — the operator's settings the Hub applies once, as it starts."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.hub_store_factory import hub_grace

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.hub.grace_setting import GraceSetting

__all__ = ["StartSettings"]


@final
class StartSettings:
    """Read the Hub's operator settings from an environment and apply them."""

    _grace: GraceSetting
    __slots__ = ("_grace",)

    def __new__(cls, grace: GraceSetting) -> Self:
        self = super().__new__(cls)
        self._grace = grace
        return self

    @classmethod
    def for_process(cls) -> Self:
        """Return the settings of the process's own store."""
        return cls(hub_grace)

    def apply(self, environ: Mapping[str, str]) -> None:
        """Apply ``environ``'s settings; call before the Hub accepts a connection.

        Raises:
            ValueError: The owned-frame grace setting is not a positive number
                of seconds; the message names the variable and the value.
        """
        self._grace.use(GracePeriod.from_environment(environ))
