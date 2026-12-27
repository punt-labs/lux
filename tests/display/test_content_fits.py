"""``ContentFits`` -- the Display's per-frame record of following its content."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.fonts import FontLoader
from punt_lux.display.replica.frame import Frame
from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.agent_factory import agent_element_factory
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId
from tests.display.images.painted_picture import picture_file

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _frame(
    frame_id: str = "f1",
    initial_size: tuple[int, int] | None = None,
    hub: HubId | None = None,
) -> Frame:
    return Frame(
        hub=hub or HubId.stub(),
        frame_id=frame_id,
        title="F",
        owner_fds=set(),
        scenes={},
        scene_order=[],
        initial_size=initial_size,
        generation=FrameGeneration.never_shown(),
    )


def _corner_id(_window: object, _corner: int) -> int:
    return 1


def _idle_imgui() -> SimpleNamespace:
    """An ImGui stand-in with no item active, so no corner grip is held."""
    return SimpleNamespace(
        get_current_context=lambda: SimpleNamespace(active_id=0),
        internal=SimpleNamespace(get_window_resize_corner_id=_corner_id),
    )


def _window(height: float) -> SimpleNamespace:
    return SimpleNamespace(
        content_size=SimpleNamespace(x=0.0, y=height),
        resize_border_held=-1,
        auto_fit_only_grows=True,
        scrollbar_y=False,
        auto_fit_frames_x=0,
        auto_fit_frames_y=0,
    )


def test_a_content_fit_frame_asks_imgui_to_refit_on_a_new_height() -> None:
    window = _window(120.0)

    ContentFits().follow(_frame(), window, _idle_imgui())

    assert window.auto_fit_frames_y == 2


def test_a_frame_with_a_declared_size_is_left_alone() -> None:
    window = _window(120.0)

    ContentFits().follow(_frame(initial_size=(300, 200)), window, _idle_imgui())

    assert window.auto_fit_frames_y == 0


def test_a_closed_frame_is_forgotten() -> None:
    fits = ContentFits()
    fits.follow(_frame("gone"), _window(120.0), _idle_imgui())
    fits.keep_only([HubScopedKey(HubId.stub(), "other")])
    fits.forget(HubScopedKey(HubId.stub(), "gone"))

    window = _window(120.0)
    fits.follow(_frame("gone"), window, _idle_imgui())

    assert window.auto_fit_frames_y == 2


def test_a_height_the_user_chose_is_not_refitted_after_a_restart() -> None:
    held = _window(120.0)
    held.resize_border_held = 2
    before = ContentFits()
    before.follow(_frame(), held, _idle_imgui())
    after = ContentFits()
    after.restore(hand_sized=before.hand_sized, floated=())

    window = _window(120.0)
    after.follow(_frame(), window, _idle_imgui())

    assert window.auto_fit_frames_y == 0


_PLACE = PlaceKey.of(HubScopedKey(HubId.stub(), "f1"))


def _paint(fits: ContentFits, *heights: float) -> list[tuple[int, float]]:
    """Paint a scrolling 350 px window once per height; report refit and width."""
    size = SimpleNamespace(x=350.0, y=624.0)

    def resize(wanted: tuple[float, float]) -> None:
        size.x, size.y = wanted

    imgui = _idle_imgui()
    imgui.get_style = lambda: SimpleNamespace(scrollbar_size=14.0)
    imgui.get_window_size = lambda: size
    imgui.set_window_size = resize
    seen: list[tuple[int, float]] = []
    for height in heights:
        window = _window(height)
        window.scrollbar_y = height > 0
        fits.follow(_frame(), window, imgui)
        seen.append((window.auto_fit_frames_y, size.x))
    return seen


def _restored() -> ContentFits:
    fits = ContentFits()
    fits.restore(hand_sized=(), floated=(_PLACE,))
    return fits


def test_a_restored_float_is_neither_refitted_nor_widened() -> None:
    assert _paint(_restored(), 0.0, 900.0, 900.0) == [(0, 350.0)] * 3


def test_a_restored_float_follows_content_that_changes_later() -> None:
    fits = _restored()
    _paint(fits, 0.0, 900.0, 900.0, 900.0, 900.0, 900.0)

    assert _paint(fits, 400.0)[0][0] == 2


def test_a_lost_float_that_returns_keeps_its_size() -> None:
    fits = ContentFits()
    _paint(fits, 900.0)
    fits.keep_only([])

    assert _paint(fits, 0.0, 900.0) == [(0, 350.0)] * 2


_HERE = HubId.stub()
_THERE = HubId("elsewhere", _HERE.pid)
_HERE_KEY = HubScopedKey(_HERE, "f1")
_THERE_KEY = HubScopedKey(_THERE, "f1")


def _refit(fits: ContentFits, hub: HubId, height: float, *, held: int = -1) -> int:
    """Paint ``hub``'s frame once; return the refit passes it asked for."""
    window = _window(height)
    window.resize_border_held = held
    fits.follow(_frame(hub=hub), window, _idle_imgui())
    return int(window.auto_fit_frames_y)


def test_resizing_one_hubs_frame_leaves_the_others_following() -> None:
    fits = ContentFits()
    _refit(fits, _HERE, 120.0, held=2)

    assert _refit(fits, _THERE, 200.0) == 2


def test_only_the_hub_saved_as_hand_sized_keeps_its_size() -> None:
    fits = ContentFits()
    fits.restore(hand_sized=(PlaceKey.of(_THERE_KEY),), floated=())

    assert [_refit(fits, _HERE, 120.0), _refit(fits, _THERE, 200.0)] == [2, 0]


def test_keep_only_tells_two_hubs_frames_apart() -> None:
    fits = ContentFits()
    _refit(fits, _HERE, 120.0)
    _refit(fits, _THERE, 120.0)

    fits.keep_only([_HERE_KEY])

    # A dropped frame returns at its size; a kept one still follows its content.
    assert [_refit(fits, hub, 400.0) for hub in (_HERE, _THERE)] == [2, 0]


def _draw_in(
    size: float,
    fits: ContentFits,
    monkeypatch: pytest.MonkeyPatch,
    *,
    top: float = 30.0,
) -> None:
    """Begin a pass whose text is ``size`` high, under a bar ``top`` high."""
    monkeypatch.setattr(FontLoader, "size", size)
    fits.note_font(top)


def test_a_new_font_outdates_every_size_but_the_users_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fits = ContentFits()
    _draw_in(13.0, fits, monkeypatch)
    _refit(fits, _HERE, 120.0)
    _refit(fits, _THERE, 120.0, held=2)
    _draw_in(13.0, fits, monkeypatch)
    assert fits.outdated == frozenset()

    _draw_in(16.0, fits, monkeypatch)

    assert fits.outdated == {PlaceKey.of(_HERE_KEY)}
    assert fits.is_outdated(_frame(hub=_HERE))
    assert not fits.is_outdated(_frame(hub=_THERE))
    assert not fits.is_outdated(_frame(hub=_HERE, initial_size=(300, 200)))


def test_a_frame_that_begins_again_is_followed_as_a_new_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fits = _restored()
    _draw_in(13.0, fits, monkeypatch)
    _draw_in(16.0, fits, monkeypatch)

    fits.begin_again(_frame())

    assert not fits.is_outdated(_frame())
    assert _paint(fits, 900.0)[0][0] == 2


def test_closing_a_frame_ends_its_being_outdated() -> None:
    fits = ContentFits()
    fits.restore(hand_sized=(), floated=(_PLACE,), outdated=(_PLACE,))

    fits.forget(HubScopedKey(HubId.stub(), "f1"))

    assert fits.outdated == frozenset()


def test_the_first_font_seen_outdates_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fits = _restored()

    _draw_in(13.0, fits, monkeypatch)

    assert fits.outdated == frozenset()


def test_a_bar_that_takes_the_new_font_late_outdates_the_sizes_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fits = _restored()
    seen: list[bool] = []
    for size, top in ((13, 30), (16, 30), (16, 30), (16, 37), (16, 37), (16, 50)):
        _draw_in(size, fits, monkeypatch, top=top)
        seen.append(fits.is_outdated(_frame()))
        fits.begin_again(_frame())

    assert seen == [False, True, False, True, False, False]


def test_the_bar_first_appearing_outdates_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fits = _restored()

    _draw_in(13.0, fits, monkeypatch, top=0.0)
    _draw_in(13.0, fits, monkeypatch, top=30.0)

    assert fits.outdated == frozenset()


def test_a_held_border_makes_a_picture_frames_size_the_users(
    tmp_path: Path,
) -> None:
    frame = _frame()
    picture = {"kind": "image", "id": "p", "path": picture_file(tmp_path, 160, 120)}
    element = agent_element_factory().element_from_dict(picture)
    frame.scenes["s"] = SceneMessage(id="s", elements=[element], frame_id="f1")
    fits = ContentFits()
    window = _window(120.0)

    fits.follow(frame, window, _idle_imgui())
    assert (fits.hand_sized, window.auto_fit_frames_y) == (frozenset(), 0)
    window.resize_border_held = 1
    fits.follow(frame, window, _idle_imgui())

    assert fits.hand_sized == {_PLACE}
