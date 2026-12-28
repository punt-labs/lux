"""``text`` carries ``elide`` through the codec, a patch and inspection."""

from __future__ import annotations

import pytest

from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.patch_value_error import PatchValueError


def test_elide_round_trips_and_is_omitted_when_off() -> None:
    wire = TextElement(id="t", content="a/b", elide=True).to_dict()
    assert wire["elide"] is True
    assert TextElement.from_dict(wire).elide
    assert "elide" not in TextElement(id="t", content="a/b").to_dict()
    assert not TextElement.from_dict({"kind": "text", "id": "t", "content": ""}).elide


@pytest.mark.parametrize("bad", ["yes", 1, None])
def test_elide_must_be_a_bool(bad: object) -> None:
    raw = {"kind": "text", "id": "t", "content": "", "elide": bad}
    with pytest.raises(ValueError, match="elide"):
        TextElement.from_dict(raw)


def test_elide_is_patched_and_inspected() -> None:
    elem = TextElement(id="t", content="a/b")
    elem.apply_patch({"elide": True})
    assert elem.resolved_props()["elide"] is True
    with pytest.raises(PatchValueError, match="elide"):
        elem.apply_patch({"elide": "no"})
