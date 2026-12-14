"""RosterName: the name the roster gave a session, and the name it is a number of."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["RosterName"]


@final
@dataclass(frozen=True, slots=True)
class RosterName:
    """``lux (2)`` and the ``lux`` it is a number of.

    The roster numbers a name across every machine, for frame titles (DES-100).
    A submenu is numbered again within its machine, so it starts from
    :attr:`base`, which carries no number the other machines caused.
    """

    label: str
    base: str

    @classmethod
    def unnumbered(cls, label: str) -> RosterName:
        """Return a name that is not a number of anything else."""
        return cls(label, label)

    @classmethod
    def paired[K](
        cls, labels: Mapping[K, str], bases: Mapping[K, str]
    ) -> dict[K, RosterName]:
        """Return each key's label together with its base, in the keys' order."""
        names = map(cls, labels.values(), map(bases.__getitem__, labels))
        return dict(zip(labels, names, strict=True))
