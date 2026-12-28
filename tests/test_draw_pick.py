"""A drawing records a click, then refuses what can no longer be chosen."""

from __future__ import annotations

from copy import deepcopy

import pytest

from punt_lux.wire.model.elements.draw import DrawElement
from punt_lux.wire.model.ids import ClientId, SceneId
from punt_lux.wire.model.interaction import ValueChanged
from punt_lux.wire.model.interaction_errors import WrongKindError
from punt_lux.wire.model.patch_value_error import PatchValueError

_REGIONS: list[dict[str, object]] = [
    {"id": "left", "min": [0, 0], "max": [100, 100]},
    {"id": "right", "min": [100, 0], "max": [200, 100]},
]
_MARKS: dict[str, object] = {"x": [{"cmd": "line", "p1": [10, 10], "p2": [90, 90]}]}
_HEARD: list[object] = [{"event": "click", "factory": "noop"}]


def _shown(**fields: object) -> DrawElement:
    """Return a marking board as the Hub holds it once shown."""
    board = DrawElement.from_dict(
        {
            "id": "board",
            "width": 200,
            "height": 100,
            "regions": _REGIONS,
            "marks": _MARKS,
            "pick_mark": "x",
            **fields,
        }
    )
    board.stamp_show(7)
    return board


def _event(board: DrawElement, region: str) -> ValueChanged:
    """Build the event a click on ``region`` crosses the wire as."""
    event = board.build_remote_event(
        event_kind="region_selected",
        scene_id=SceneId("s"),
        owner_id=ClientId("c"),
        value=board.selection_value(region),
    )
    assert isinstance(event, ValueChanged)
    return event


def _click(board: DrawElement, region: str) -> None:
    board.fire(_event(board, region))


def test_a_click_records_the_region() -> None:
    board = _shown()
    _click(board, "right")
    assert board.marks.picked == "right"


def test_a_declared_handler_runs_after_the_pick_is_recorded() -> None:
    board = _shown(handlers=_HEARD)
    seen: list[str | None] = []
    board.add_handler(ValueChanged, lambda _event: seen.append(board.marks.picked))
    _click(board, "left")
    assert seen == ["left"]


@pytest.mark.parametrize("region", ["left", "right"])
def test_after_a_pick_no_region_takes_a_click(region: str) -> None:
    board = _shown()
    stale = board.selection_value(region)
    _click(board, "left")
    assert board.open_regions == ()
    with pytest.raises(WrongKindError):
        board.build_remote_event(
            event_kind="region_selected",
            scene_id=SceneId("s"),
            owner_id=ClientId("c"),
            value=stale,
        )


@pytest.mark.parametrize("pick_mark", ["x", None])
def test_a_marked_region_takes_no_click(pick_mark: str | None) -> None:
    board = _shown(marked={"left": "x"}, pick_mark=pick_mark, handlers=_HEARD)
    assert [region.id for region in board.open_regions] == ["right"]
    with pytest.raises(WrongKindError):
        _event(board, "left")


def test_marked_clears_the_pick_and_reopens_the_rest() -> None:
    board = _shown()
    _click(board, "left")
    board.apply_patch({"marked": {"left": "x"}})
    assert board.marks.picked is None
    assert [region.id for region in board.open_regions] == ["right"]


@pytest.mark.parametrize(
    "patch",
    [
        {"marked": {"left": "nope"}},
        {"marked": {"missing": "x"}},
        {"marked": {"left": "x"}, "width": "wide"},
        {"marked": {"left": "x"}, "pick_mark": "nope"},
    ],
)
def test_a_refused_patch_changes_neither_marked_nor_picked(
    patch: dict[str, object],
) -> None:
    board = _shown()
    _click(board, "left")
    with pytest.raises(PatchValueError):
        board.apply_patch(patch)
    assert (board.marks.marked, board.marks.picked) == ({}, "left")


def test_an_update_may_not_name_a_pick() -> None:
    board = _shown()
    with pytest.raises(PatchValueError, match="picked is set by a click"):
        board.apply_patch({"picked": "left"})


def test_a_show_may_not_name_a_pick() -> None:
    board = DrawElement.from_dict(
        {"id": "board", "regions": _REGIONS, "marks": _MARKS, "pick_mark": "x"}
        | {"picked": "left"}
    )
    messages = [error.message for error in board.validate()]
    assert messages == ["picked is set by a click; show may not set it"]


@pytest.mark.parametrize(
    ("regions", "picked"),
    [
        (_REGIONS, "left"),
        ([_REGIONS[0]], "left"),
        ([_REGIONS[1]], None),
        ([{"id": "left", "min": [0, 0], "max": [50, 50]}], None),
    ],
)
def test_new_regions_keep_a_pick_only_while_its_region_stands(
    regions: list[dict[str, object]], picked: str | None
) -> None:
    board = _shown()
    _click(board, "left")
    board.apply_patch({"regions": regions})
    assert board.marks.picked == picked


def test_marking_can_be_turned_on_and_off_by_update() -> None:
    board = _shown(pick_mark=None, handlers=_HEARD)
    assert board.remote_handler_counts() == {"region_selected": 1}
    board.apply_patch({"pick_mark": "x"})
    assert board.remote_handler_counts() == {"region_selected": 2}
    board.apply_patch({"pick_mark": None})
    assert board.remote_handler_counts() == {"region_selected": 1}


def test_a_refused_patch_leaves_marking_as_it_was() -> None:
    board = _shown(pick_mark=None, handlers=_HEARD)
    with pytest.raises(PatchValueError):
        board.apply_patch({"pick_mark": "x", "width": "wide"})
    assert board.remote_handler_counts() == {"region_selected": 1}


def test_a_snapshot_records_its_own_pick() -> None:
    board = _shown()
    copy = deepcopy(board)
    _click(copy, "left")
    assert (board.marks.picked, copy.marks.picked) == (None, "left")


def test_a_drawing_without_the_new_fields_encodes_as_before() -> None:
    plain: dict[str, object] = {
        "kind": "draw",
        "id": "c",
        "width": 200,
        "height": 100,
        "commands": [],
        "regions": _REGIONS,
    }
    board = DrawElement.from_dict(plain | {"handlers": _HEARD})
    assert board.to_dict() == plain
    assert board.remote_handler_counts() == {"region_selected": 1}
