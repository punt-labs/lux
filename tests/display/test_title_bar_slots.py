"""TitleBarSlots — which buttons a floating title bar holds, packed to the right."""

from __future__ import annotations

from punt_lux.display.replica.frame import Frame
from punt_lux.display.title_bar_slots import TitleBarSlots
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.identity import HubId

_BAND = 24.0


def _slots(*, closable: bool = True, **flags: bool) -> TitleBarSlots:
    frame = Frame(
        hub=HubId.stub(),
        frame_id="f1",
        title="Save",
        owner_fds=set(),
        scenes={},
        scene_order=[],
        flags=flags,
        end_action="hub_remove" if closable else "none",
        generation=FrameGeneration.never_shown(),
    )
    return TitleBarSlots.of(frame)


def test_the_buttons_read_info_then_dash_then_close() -> None:
    slots = _slots()

    assert slots.info_inset(_BAND) >= slots.dock_inset(_BAND) + slots.size(_BAND)


def test_without_a_close_button_the_others_close_the_gap() -> None:
    closable, fixed = _slots(), _slots(closable=False)

    assert fixed.dock_inset(_BAND) < closable.dock_inset(_BAND)
    assert fixed.info_inset(_BAND) == closable.dock_inset(_BAND)


def test_no_collapse_withholds_the_dash_and_the_disc_takes_its_slot() -> None:
    slots = _slots(no_collapse=True)

    assert not slots.has_dock
    assert slots.info_inset(_BAND) == _slots().dock_inset(_BAND)


def test_a_frame_without_a_title_bar_has_no_buttons() -> None:
    slots = _slots(no_title_bar=True)

    assert not slots.has_dock
    assert slots.reserved_width(_BAND) == 0.0
