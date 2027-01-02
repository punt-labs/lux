"""A drawing's marks: what decodes, what is refused, and what a change clears."""

from __future__ import annotations

import pytest

from punt_lux.wire.model.elements.draw_marks import DrawMarks, DrawPick
from punt_lux.wire.model.patch_value_error import PatchValueError

_X: list[dict[str, object]] = [{"cmd": "line", "p1": [1, 1], "p2": [9, 9]}]


def _marks(**fields: object) -> DrawMarks:
    return DrawMarks.decode({"marks": {"x": _X}, **fields})


def test_no_mark_fields_encode_to_nothing() -> None:
    assert DrawMarks.decode({}).to_dict() == {}


def test_the_four_fields_read_back_as_sent() -> None:
    sent: dict[str, object] = {"marked": {"4": "x"}, "pick_mark": "x", "picked": "0"}
    marks = _marks(**sent)
    assert DrawMarks.decode(marks.to_dict()) == marks
    assert {k: v for k, v in marks.to_dict().items() if k != "marks"} == sent


def test_picked_shows_the_pick_mark_and_marked_shows_its_own() -> None:
    marks = DrawMarks.decode(
        {
            "marks": {"x": _X, "o": []},
            "marked": {"4": "o"},
            "pick_mark": "x",
            "picked": "0",
        }
    )
    assert [bool(marks.commands_for(r)) for r in ("0", "4", "8")] == [
        True,
        False,
        False,
    ]


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"pick_mark": "y"}, "pick_mark names no mark in marks: 'y'"),
        ({"marked": {"4": "y"}}, r"marked\['4'\] names no mark in marks: 'y'"),
        ({"marked": {"9": "x"}}, "marked names no region of this drawing: '9'"),
    ],
)
def test_a_name_that_does_not_exist_is_named(
    fields: dict[str, object], message: str
) -> None:
    (error,) = _marks(**fields).errors({"4"})
    with pytest.raises(PatchValueError, match=message):
        raise PatchValueError(error)


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"marks": []}, "marks must be a mapping"),
        ({"marks": {str(i): [] for i in range(257)}}, "at most 256 entries"),
        ({"marks": {"x": _X * 257}}, "at most 256 commands"),
        ({"marks": {"": []}}, "a mark name must be"),
        ({"marks": {"x": [{"cmd": "nope"}]}}, "unknown 'cmd'"),
        ({"marked": ["4"]}, "marked must be a mapping"),
        ({"marked": {"4": 1}}, "a marked mark must be"),
        ({"pick_mark": 1}, "pick_mark must be"),
    ],
)
def test_a_bad_field_is_refused(fields: dict[str, object], message: str) -> None:
    with pytest.raises(PatchValueError, match=message):
        DrawMarks.decode(fields)


def test_marked_clears_the_pick() -> None:
    assert _marks(pick_mark="x", picked="0").with_marked({"0": "x"}).picked is None


def test_dropping_the_pick_mark_drops_the_pick() -> None:
    assert _marks(pick_mark="x", picked="0").with_pick_mark(None).picked is None


def test_only_a_click_can_name_a_pick() -> None:
    marks = _marks(pick_mark="x")
    assert marks.with_picked(DrawPick("0")).picked == "0"
    with pytest.raises(PatchValueError, match="picked is set by a click"):
        marks.with_picked("0")


def test_a_pick_is_cleared_with_null() -> None:
    assert _marks(pick_mark="x", picked="0").with_picked(None).picked is None
