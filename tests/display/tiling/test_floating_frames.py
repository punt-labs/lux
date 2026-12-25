"""FloatingFrames: which frames float, on screen and in the dock."""

from __future__ import annotations

from punt_lux.display.tiling.floating_frames import FloatingFrames
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

A = HubScopedKey(HubId.stub(), "a")
B = HubScopedKey(HubId.stub(), "b")


def test_toggle_reports_whether_the_frame_floats_now() -> None:
    floats = FloatingFrames()
    assert (floats.toggle(A), floats.toggle(A)) == (True, False)


def test_every_floating_frame_is_listed() -> None:
    floats = FloatingFrames()
    floats.toggle(A)
    floats.toggle(B)
    assert set(floats) == {A, B}


def test_tiling_frames_while_iterating_is_safe() -> None:
    floats = FloatingFrames()
    floats.toggle(A)
    floats.toggle(B)
    for frame in floats:
        floats.toggle(frame)
    assert len(floats) == 0


def test_forget_drops_a_floating_frame() -> None:
    floats = FloatingFrames()
    floats.toggle(A)
    floats.forget(A)
    assert A not in floats


def test_a_new_frame_floats_as_declared() -> None:
    floats = FloatingFrames()
    assert floats.admit(A, floats_by_default=True) is True
    assert A in floats


def test_a_frame_back_from_the_dock_floats_as_it_did() -> None:
    floats = FloatingFrames()
    floats.toggle(A)
    floats.shelve(A)
    assert A not in floats
    assert floats.admit(A, floats_by_default=False) is True


def test_a_tiled_frame_returns_tiled_though_declared_floating() -> None:
    floats = FloatingFrames()
    floats.shelve(A)
    assert floats.admit(A, floats_by_default=True) is False


def test_a_frame_gone_from_the_dock_is_forgotten() -> None:
    floats = FloatingFrames()
    floats.toggle(A)
    floats.shelve(A)
    floats.keep_shelved(set())
    assert floats.admit(A, floats_by_default=False) is False
