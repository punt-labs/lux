"""AddressedHost — how a message says which machine it is about."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, final

from punt_lux.wire.operations.common import OpError

__all__ = ["AddressedHost"]


@final
@dataclass(frozen=True, slots=True)
class AddressedHost:
    """The machine a caller named; texts stay plain when it named none."""

    # The codes a daemon or its helper refuses with; the Hub's own already name it.
    _REFUSALS: ClassVar[frozenset[str]] = frozenset(
        {"rejected", "not_found", "invalid_request", "fault"}
    )

    name: str | None  # None: the caller named no machine

    def on(self, text: str) -> str:
        """Return ``text`` placed on the named machine."""
        return f"{text} on {self.name}" if self.name else text

    @property
    def there(self) -> str:
        """Return the word that points back at the named machine."""
        return " there" if self.name else ""

    @property
    def list_command(self) -> str:
        """Return the command that lists the named machine's launchers."""
        host = f" --host {self.name}" if self.name else ""
        return f"lux terminal launcher ls{host}"

    def refusal(self, error: OpError) -> OpError:
        """Return ``error``, led by the machine when its daemon refused."""
        if (
            not self.name
            or error.code not in self._REFUSALS
            or error.reason.endswith(f" on {self.name}")  # the Hub's own names it
        ):
            return error
        return error.model_copy(update={"reason": f"{self.name}: {error.reason}"})
