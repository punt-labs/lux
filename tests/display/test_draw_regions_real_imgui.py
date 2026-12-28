"""A canvas hit is a region selection, never an arbitrary event payload."""

from __future__ import annotations

from collections.abc import Iterator
from copy import deepcopy

import pytest
from imgui_bundle import imgui

from punt_lux.display.renderers.canvas_view import CanvasView
from punt_lux.display.renderers.draw_element_renderer import DrawElementRenderer
from punt_lux.wire.model.elements.draw import DrawElement
from punt_lux.wire.model.elements.draw_region import DrawRegion
from punt_lux.wire.model.elements.draw_values import Point2
from punt_lux.wire.model.elements.input_text import InputTextElement
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.interaction import ValueChanged
from punt_lux.wire.model.interaction_errors import WrongKindError
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.model.patch_value_error import PatchValueError

# The Hub admits regions only on a drawing that hears its clicks.
_HEARD: list[object] = [{"event": "click", "factory": "noop"}]


@pytest.fixture
def context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(800, 600)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    try:
        yield
    finally:
        imgui.destroy_context()


def _paint(canvas: DrawElement) -> tuple[float, float]:
    imgui.new_frame()
    imgui.set_next_window_size(imgui.ImVec2(300, 250))
    imgui.begin("game")
    corner = imgui.get_cursor_screen_pos()
    DrawElementRenderer().render(canvas)
    imgui.end()
    imgui.end_frame()
    return corner.x, corner.y


def _canvas() -> DrawElement:
    return DrawElement.from_dict(
        {
            "id": "board",
            "width": 200,
            "height": 160,
            "handlers": _HEARD,
            "regions": [
                {"id": "left", "min": [10, 10], "max": [90, 90]},
                {"id": "right", "min": [110, 10], "max": [190, 90]},
            ],
        }
    )


def test_only_a_press_and_release_inside_a_region_selects_it(context: None) -> None:
    canvas = _canvas()
    events: list[ValueChanged] = []
    canvas.add_handler(ValueChanged, events.append)
    _paint(canvas)
    x, y = _paint(canvas)
    io = imgui.get_io()
    for start, end in [(100, 100), (50, 150), (50, 50), (150, 150)]:
        io.add_mouse_pos_event(x + start, y + 50)
        _paint(canvas)
        io.add_mouse_button_event(0, True)
        _paint(canvas)
        io.add_mouse_pos_event(x + end, y + 50)
        _paint(canvas)
        io.add_mouse_button_event(0, False)
        _paint(canvas)
    assert [event.value for event in events] == ["left", "right"]


def test_old_click_cannot_address_an_identical_replacement() -> None:
    canvas = _canvas()
    canvas.stamp_show(41)
    replica = DrawElement.from_dict(deepcopy(canvas).to_dict())
    click = replica.selection_value("left")
    assert (
        canvas.build_remote_event(
            event_kind="region_selected",
            scene_id=SceneId("s"),
            owner_id=ClientId("c"),
            value=click,
        ).value
        == "left"
    )
    canvas.stamp_show(42)
    with pytest.raises(WrongKindError):
        canvas.build_remote_event(
            event_kind="region_selected",
            scene_id=SceneId("s"),
            owner_id=ClientId("c"),
            value=click,
        )


def _queued_click(canvas: DrawElement) -> RemoteEventHandlerInvocation:
    sent: list[RemoteEventHandlerInvocation] = []
    replica = DrawElement.from_dict(canvas.to_dict())
    replica.add_handler(ValueChanged, lambda _event: None)
    replica.wrap_handlers_for_remote(sent.append)
    replica.fire(
        ValueChanged(
            scene_id=SceneId("s"),
            element_id=ElementId("board"),
            owner_id=ClientId("c"),
            value=replica.selection_value("left"),
        )
    )
    return sent[0]


def test_canvas_selection_is_not_in_the_shared_log() -> None:
    canvas = _canvas()
    canvas.stamp_show(41)
    click = _queued_click(canvas)
    assert click.to_log_entry()["value"] is None
    assert click.to_dict()["value"] == canvas.selection_value("left")


def test_canvas_click_cannot_write_a_replacement_text_input() -> None:
    canvas = _canvas()
    canvas.stamp_show(41)
    click = _queued_click(canvas)
    with pytest.raises(WrongKindError):
        InputTextElement(id="board").build_remote_event(
            event_kind=click.event_kind,
            scene_id=SceneId("s"),
            owner_id=ClientId("c"),
            value=click.value,
        )


def test_reusing_a_region_after_patch_retires_old_clicks() -> None:
    canvas = _canvas()
    canvas.stamp_show(41)
    old = _queued_click(canvas)
    canvas.apply_patch({"regions": []})
    canvas.apply_patch(
        {"regions": [{"id": "left", "min": [100, 10], "max": [150, 60]}]}
    )
    with pytest.raises(WrongKindError):
        canvas.build_remote_event(
            event_kind=old.event_kind,
            scene_id=SceneId("s"),
            owner_id=ClientId("c"),
            value=old.value,
        )
    fresh = _queued_click(canvas)
    assert (
        canvas.build_remote_event(
            event_kind=fresh.event_kind,
            scene_id=SceneId("s"),
            owner_id=ClientId("c"),
            value=fresh.value,
        ).value
        == "left"
    )


def test_constructor_enforces_disjoint_targets() -> None:
    region = DrawRegion("same", Point2(0, 0), Point2(3, 3))
    with pytest.raises(ValueError, match="disjoint"):
        DrawElement(id="board", regions=(region, region))


def test_sibling_canvases_do_not_share_an_imgui_id(context: None) -> None:
    from punt_lux.display.renderers.draw_targets import DrawTargets

    ids = []
    imgui.new_frame()
    imgui.begin("siblings")
    for name in ("first###board", "second###board"):
        canvas = DrawElement(id=name, regions=_canvas().regions)
        DrawTargets.paint(canvas, CanvasView(imgui.get_cursor_screen_pos()))
        ids.append(imgui.get_item_id())
        imgui.dummy(imgui.ImVec2(200, 160))
    imgui.end()
    imgui.end_frame()
    assert ids[0] != ids[1]


def test_hub_rejects_unknown_and_retired_targets() -> None:
    canvas = _canvas()

    def select(value: object) -> object:
        return canvas.build_remote_event(
            event_kind="region_selected",
            scene_id=SceneId("scene"),
            owner_id=ClientId("owner"),
            value=value,
        )

    assert isinstance(select("left"), ValueChanged)
    for value in ("missing", 1, True, None):
        with pytest.raises(WrongKindError):
            select(value)
    canvas.apply_patch({"regions": []})
    with pytest.raises(WrongKindError):
        select("left")


def test_canvas_update_retains_hit_regions_and_rejects_a_clipped_target() -> None:
    canvas = _canvas()
    restored = DrawElement.from_dict(deepcopy(canvas).to_dict())
    assert len(restored.regions) == 2
    assert restored.resolved_props()["regions"] == canvas.to_dict()["regions"]
    with pytest.raises(PatchValueError, match="region"):
        restored.apply_patch({"width": 120})
    assert restored.width == 200
    resized = restored.apply_patch({"regions": [], "width": 120})
    assert not resized.regions
    assert "regions" not in resized.to_dict()


@pytest.mark.parametrize(
    "region",
    [
        {"id": "", "min": [0, 0], "max": [1, 1]},
        {"id": "left", "min": [120, 100], "max": [190, 150]},
        {"id": "overlap", "min": [5, 5], "max": [50, 50]},
        {"id": "outside", "min": [-1, 0], "max": [10, 10]},
        {"id": "zero", "min": [1, 1], "max": [1, 10]},
        {"id": "tiny", "min": [0, 0], "max": [1e-50, 10]},
        {"id": "bad", "min": [False, 0], "max": [10, 10]},
    ],
)
def test_invalid_regions_never_replace_the_previous_hit_map(
    region: dict[str, object],
) -> None:
    canvas = _canvas()
    old = [item.to_dict() for item in canvas.regions]
    with pytest.raises(PatchValueError):
        canvas.apply_patch({"regions": [*old, region]})
    assert canvas.to_dict()["regions"] == old


def _installed(generation: int, **region: object) -> DrawElement:
    """Return a canvas showing one region, by default the left one."""
    wanted = {"id": "left", "min": [10, 10], "max": [90, 90], **region}
    canvas = DrawElement.from_dict(
        {"id": "board", "regions": [wanted], "handlers": _HEARD}
    )
    canvas.stamp_show(generation)
    return canvas


def _press_then_release(before: DrawElement, after: DrawElement) -> list[object]:
    """Press on ``before``, replace it with ``after``, then release in place."""
    events: list[object] = []
    for canvas in (before, after):
        canvas.add_handler(ValueChanged, lambda event: events.append(event.value))
    _paint(before)
    x, y = _paint(before)
    io = imgui.get_io()
    io.add_mouse_pos_event(x + 50, y + 50)
    _paint(before)
    io.add_mouse_button_event(0, True)
    _paint(before)
    _paint(after)
    io.add_mouse_button_event(0, False)
    _paint(after)
    return events


def test_a_click_held_across_a_new_showing_selects_the_new_one(context: None) -> None:
    after = _installed(42)
    assert _press_then_release(_installed(41), after) == [after.selection_value("left")]


def test_a_click_held_across_a_region_patch_still_lands(context: None) -> None:
    before, after = _installed(41), _installed(41)
    after.apply_patch({"regions": [region.to_dict() for region in after.regions]})
    assert _press_then_release(before, after) == [after.selection_value("left")]


@pytest.mark.parametrize("change", [{"id": "other"}, {"max": [80, 90]}])
def test_a_click_held_over_a_different_region_is_dropped(
    context: None, change: dict[str, object]
) -> None:
    assert _press_then_release(_installed(41), _installed(42, **change)) == []
