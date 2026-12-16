"""The table colour classes' ``__new__`` return ``Self`` so subclasses stay typed."""

from __future__ import annotations

import inspect

import pytest

from punt_lux.display.renderers.imgui.table_cell_fill import RgbaFill
from punt_lux.display.renderers.imgui.table_text_color import RgbaText


@pytest.mark.parametrize("cls", [RgbaFill, RgbaText])
def test_new_is_annotated_as_returning_self(cls: type) -> None:
    assert inspect.signature(cls.__new__).return_annotation == "Self"
