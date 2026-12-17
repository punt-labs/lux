"""Assemble the ABC spec for every migrated leaf kind (container kinds next door)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from .abc_action_leaf_kinds import ActionLeafKinds
from .abc_static_leaf_kinds import StaticLeafKinds
from .abc_streaming_leaf_kinds import StreamingLeafKinds
from .abc_value_leaf_kinds import ValueLeafKinds

if TYPE_CHECKING:
    from .abc_kind_spec import AbcKindSpec

__all__ = ["DefaultLeafKinds"]


class DefaultLeafKinds:
    """Composes the leaf-path specs: static, streaming, value-input, then action."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @staticmethod
    def specs() -> list[AbcKindSpec]:
        """Return every leaf spec, family by family."""
        return [
            *StaticLeafKinds.specs(),
            *StreamingLeafKinds.specs(),
            *ValueLeafKinds.specs(),
            *ActionLeafKinds.specs(),
        ]
