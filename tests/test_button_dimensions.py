"""Explicit button dimensions survive the wire and ordinary state changes."""

from __future__ import annotations

import pytest

from punt_lux.wire.model.elements.button import ButtonElement
from punt_lux.wire.model.patch_value_error import PatchValueError


def test_a_square_stays_square_after_a_move() -> None:
    button = ButtonElement.from_dict({"id": "tile", "width": 76, "height": 76})
    button.apply_patch({"label": "X", "disabled": True})
    restored = ButtonElement.from_dict(button.to_dict())
    assert restored.resolved_props()["width"] == 76
    assert restored.resolved_props()["height"] == 76
    assert restored.disabled
    assert restored.to_dict() == button.to_dict()


def test_each_axis_can_return_to_content_sizing() -> None:
    button = ButtonElement(id="tile")
    original = button.to_dict()
    assert "width" not in original and "height" not in original
    button.apply_patch({"height": 88, "width": 32})
    button.apply_patch({"width": None})
    assert button.to_dict() == {**original, "height": 88}
    button.apply_patch({"height": None})
    assert button.to_dict() == original


@pytest.mark.parametrize("field", ["width", "height"])
@pytest.mark.parametrize("bad", [0, -1, True, "square", 1.2, 2**40])
def test_invalid_dimensions_fail_atomically(field: str, bad: object) -> None:
    with pytest.raises(ValueError, match=field):
        ButtonElement.from_dict({"id": "tile", field: bad})
    button = ButtonElement(id="tile", label="old")
    with pytest.raises(PatchValueError, match=field):
        button.apply_patch({"label": "new", field: bad})
    assert button.label == "old"


@pytest.mark.parametrize("variant", [{"small": True}, {"arrow": "left"}])
def test_content_only_variants_require_clearing_fixed_dimensions(
    variant: dict[str, object],
) -> None:
    button = ButtonElement.from_dict({"id": "tile", "width": 44})
    with pytest.raises(PatchValueError, match="standard"):
        button.apply_patch(variant)
    assert button.to_dict()["width"] == 44
    button.apply_patch({**variant, "width": None})
    assert not button.validate()
    assert ButtonElement.from_dict({"id": "tile", **variant, "height": 44}).validate()
