"""WireTreeDecoder: a refused value is a rejection; a codec defect is not one."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest

from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.wire_tree import WireTreeDecoder
from punt_lux.wire.model.nesting_cap import NestingCap
from punt_lux.wire.model.patch_value_error import PatchValueError
from punt_lux.wire.operations.common import OpError
from tests.conftest import _build_test_factory

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.operations.ports import ElementFactoryFor
    from punt_lux.wire.model.element_factory import JsonElementFactory

_OWNER = ConnectionId("local")


class _Raising:
    """A factory whose decode raises ``error``."""

    _error: BaseException

    def __new__(cls, error: BaseException) -> _Raising:
        self = super().__new__(cls)
        self._error = error
        return self

    def element_from_dict(self, wire: Mapping[str, object]) -> object:
        _ = wire
        raise self._error


def _decoder(error: BaseException) -> WireTreeDecoder:
    def factory_for(owner: ConnectionId) -> _Raising:
        _ = owner
        return _Raising(error)

    return WireTreeDecoder(cast("ElementFactoryFor", factory_for))


def test_a_value_the_codec_refuses_comes_back_as_a_rejection_with_its_text() -> None:
    result = _decoder(PatchValueError("label must be str, got int")).decode(
        [{"kind": "button"}], _OWNER
    )

    assert result == OpError(code="rejected", reason="label must be str, got int")


def test_a_tree_nested_past_the_cap_is_a_rejection() -> None:
    result = _decoder(RecursionError()).decode([{"kind": "group"}], _OWNER)

    assert result == OpError(code="rejected", reason=NestingCap.reason())


@pytest.mark.parametrize("defect", [TypeError("planted"), ValueError("planted")])
def test_a_defect_in_a_codec_propagates_instead_of_becoming_a_rejection(
    defect: BaseException,
) -> None:
    with pytest.raises(type(defect), match="planted"):
        _decoder(defect).decode([{"kind": "button"}], _OWNER)


def test_a_valid_tree_decodes() -> None:
    factory = _build_test_factory()

    def factory_for(owner: ConnectionId) -> JsonElementFactory:
        _ = owner
        return factory

    result = WireTreeDecoder(cast("ElementFactoryFor", factory_for)).decode(
        [{"kind": "text", "id": "t", "content": "hi"}], _OWNER
    )

    assert not isinstance(result, OpError)
