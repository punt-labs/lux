"""Rooms: switching, moving, what each Room remembers, and where keys can go."""

from __future__ import annotations

import random

import pytest

from punt_lux.display.tiling.gaps import Gaps
from punt_lux.display.tiling.placement import Mode
from punt_lux.display.tiling.rooms import Rooms
from punt_lux.display.tiling.tile_action import (
    MoveToRoom,
    SwitchRoom,
    TileAction,
)
from punt_lux.display.tiling.tile_layout import TileLayout
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

HUB = HubId.stub()
REGION = Rect(0, 0, 1000, 600)


def key(name: str) -> HubScopedKey:
    return HubScopedKey(HUB, name)


A, B, C, D = (key(n) for n in "abcd")


class FakePort:
    """Frames behind the layout; every frame takes keys unless muted."""

    def __init__(self, floating: set[HubScopedKey] | None = None) -> None:
        self.floating = floating or set()
        self.docked: set[HubScopedKey] = set()
        self.mute: set[HubScopedKey] = set()

    def accepts_keys(self, frame: HubScopedKey) -> bool:
        return frame not in self.mute

    def can_end(self, frame: HubScopedKey) -> bool:
        return False

    def terminal_of(self, frame: HubScopedKey) -> None:
        """No fake frame is a terminal."""

    def rename(self, terminal: HubScopedKey, label: str, answer: object) -> None:
        """Nothing is renamed here."""

    def retitle(self, frame: HubScopedKey, title: str) -> None:
        """No fake frame is retitled."""

    def end(self, frame: HubScopedKey) -> None:
        raise AssertionError(frame)

    def dock(self, frame: HubScopedKey) -> None:
        self.docked.add(frame)

    def origin_hosts(self, frame: HubScopedKey) -> tuple[HubScopedKey, ...]:
        return ()

    def holds_terminal(self, frame: HubScopedKey) -> bool:
        """These tests' frames are terminals: each takes the keys as it arrives."""
        return True

    def floats_by_default(self, frame: HubScopedKey) -> bool:
        return frame in self.floating


class Desk:
    """A layout and the frames it is shown, as the Display would drive it."""

    def __init__(
        self, *frames: HubScopedKey, floating: set[HubScopedKey] | None = None
    ) -> None:
        self.port = FakePort(floating)
        self.layout = TileLayout(self.port, Gaps.none())
        self.open: list[HubScopedKey] = []
        for frame in frames:
            self.arrive(frame)

    def arrive(self, frame: HubScopedKey) -> None:
        self.open.append(frame)
        self.sync()

    def sync(self) -> None:
        on_screen = [f for f in self.open if f not in self.port.docked]
        docked = [f for f in self.open if f in self.port.docked]
        self.layout.sync(on_screen, REGION, docked)

    def apply(self, action: TileAction | SwitchRoom | MoveToRoom) -> None:
        self.layout.apply(action)
        self.sync()

    def undock(self, frame: HubScopedKey) -> None:
        self.port.docked.discard(frame)
        self.sync()

    def shown(self) -> set[HubScopedKey]:
        return {
            f
            for f in self.open
            if f not in self.port.docked
            and self.layout.placement(f).mode is not Mode.HIDDEN
        }

    def numbers(self) -> list[int]:
        return [entry.number for entry in self.layout.rooms.entries()]


def test_an_empty_room_shows_nothing_and_takes_no_keys() -> None:
    desk = Desk(A, B)
    desk.apply(SwitchRoom(2))
    assert desk.shown() == set()
    assert desk.layout.selected is None
    assert desk.layout.input_owner is None


def test_coming_back_restores_the_selected_frame() -> None:
    desk = Desk(A, B)
    desk.layout.select(A)
    desk.apply(SwitchRoom(2))
    desk.arrive(C)
    desk.apply(SwitchRoom(1))
    assert desk.layout.selected == A
    assert desk.shown() == {A, B}


def test_switching_asks_for_focus_on_the_new_rooms_selected_frame() -> None:
    desk = Desk(A, B)
    desk.apply(SwitchRoom(2))
    desk.layout.take_focus_request()
    desk.apply(SwitchRoom(1))
    assert desk.layout.take_focus_request() == B


def test_a_new_frame_opens_in_the_room_on_screen() -> None:
    desk = Desk(A)
    desk.apply(SwitchRoom(3))
    desk.arrive(B)
    assert desk.layout.rooms.holding(B).number == 3
    assert desk.layout.rects == {B: REGION}


def test_move_keeps_the_view_and_passes_the_selection_on() -> None:
    desk = Desk(A, B)
    desk.apply(MoveToRoom(2))
    assert desk.layout.rooms.current.number == 1
    assert desk.shown() == {A}
    assert desk.layout.selected == A
    assert desk.layout.rects == {A: REGION}
    desk.apply(SwitchRoom(2))
    assert desk.shown() == {B}


def test_move_to_the_current_room_does_nothing() -> None:
    desk = Desk(A, B)
    before = desk.layout.rects
    desk.apply(MoveToRoom(1))
    assert desk.layout.rects == before
    assert desk.layout.selected == B


def test_a_move_reports_the_frames_it_put_in_front_back_to_front() -> None:
    desk = Desk(A)
    desk.apply(SwitchRoom(2))
    desk.arrive(B)
    assert desk.layout.apply(MoveToRoom(1)) == (B, A)
    assert desk.layout.apply(SwitchRoom(1)) == ()
    # Sent to the Room it is in, the selected frame keeps its level.
    assert desk.layout.apply(MoveToRoom(1)) == ()


def test_a_moved_tile_does_not_become_the_remembered_one() -> None:
    desk = Desk(A)
    desk.apply(SwitchRoom(2))
    desk.arrive(B)
    desk.apply(TileAction.TOGGLE_FULLSCREEN)
    desk.apply(SwitchRoom(1))
    desk.apply(MoveToRoom(2))
    desk.apply(SwitchRoom(2))
    assert desk.layout.selected == B
    assert desk.layout.is_full_screen
    assert desk.shown() == {B}


def test_a_floating_frame_shows_only_in_its_room() -> None:
    desk = Desk(A, B, floating={B})
    desk.apply(MoveToRoom(2))
    assert desk.shown() == {A}
    desk.apply(SwitchRoom(2))
    assert desk.shown() == {B}
    assert desk.layout.placement(B).mode is Mode.FREE


def test_tile_all_leaves_other_rooms_floating() -> None:
    desk = Desk(A, B, floating={A, B})
    desk.apply(MoveToRoom(2))
    desk.layout.tile_all()
    assert desk.layout.placement(A).mode is Mode.TILED
    desk.apply(SwitchRoom(2))
    assert desk.layout.placement(B).mode is Mode.FREE


def test_docking_in_one_room_and_undocking_in_another_carries_the_frame() -> None:
    desk = Desk(A, B)
    desk.apply(TileAction.DOCK_FRAME)
    assert B not in desk.layout.rooms
    desk.apply(SwitchRoom(2))
    desk.undock(B)
    assert desk.layout.rooms.holding(B).number == 2
    assert desk.shown() == {B}


def test_rooms_work_with_tiling_off() -> None:
    desk = Desk(A, B)
    desk.layout.set_tiling(on=False)
    desk.apply(MoveToRoom(2))
    assert desk.shown() == {A}
    desk.apply(SwitchRoom(2))
    assert desk.shown() == {B}
    assert desk.layout.input_owner == B


def test_full_screen_belongs_to_its_room() -> None:
    desk = Desk(A, B)
    desk.apply(TileAction.TOGGLE_FULLSCREEN)
    desk.apply(SwitchRoom(2))
    desk.arrive(C)
    desk.arrive(D)
    assert not desk.layout.is_full_screen
    assert desk.shown() == {C, D}
    desk.apply(SwitchRoom(1))
    assert desk.shown() == {B}
    assert desk.layout.is_full_screen


def test_keys_never_go_behind_a_full_screen_frame() -> None:
    class Deaf(FakePort):
        def accepts_keys(self, frame: HubScopedKey) -> bool:
            return frame == A

    layout = TileLayout(Deaf(), Gaps.none())
    layout.sync([A], REGION)
    layout.sync([A, B], REGION)
    layout.apply(TileAction.TOGGLE_FULLSCREEN)
    assert layout.input_owner is None


def test_four_rooms_are_always_shown() -> None:
    assert Desk().numbers() == [1, 2, 3, 4]


def test_a_fifth_room_appears_and_goes_when_left_empty() -> None:
    desk = Desk(A)
    desk.apply(SwitchRoom(5))
    assert desk.numbers() == [1, 2, 3, 4, 5]
    desk.apply(SwitchRoom(1))
    assert desk.numbers() == [1, 2, 3, 4]


def test_an_occupied_room_stays_and_numbers_do_not_shift() -> None:
    desk = Desk(A, B)
    desk.apply(MoveToRoom(7))
    assert desk.numbers() == [1, 2, 3, 4, 7]


def test_there_is_no_eleventh_room() -> None:
    with pytest.raises(ValueError, match="11"):
        SwitchRoom(11)
    with pytest.raises(ValueError, match="0"):
        MoveToRoom(0)
    desk = Desk()
    for number in range(5, 11):
        desk.apply(SwitchRoom(number))
        desk.arrive(key(str(number)))
    assert desk.numbers() == list(range(1, Rooms.MAX_COUNT + 1))


ACTIONS: tuple[TileAction | SwitchRoom | MoveToRoom, ...] = (
    *(a for a in TileAction if a is not TileAction.CLOSE),
    *(SwitchRoom(n) for n in range(1, 11)),
    *(MoveToRoom(n) for n in range(1, 11)),
)


@pytest.mark.parametrize("seed", range(40))
def test_random_sequences_over_ten_rooms_keep_the_invariants(seed: int) -> None:
    rng = random.Random(seed)  # noqa: S311 -- a reproducible sequence, not a secret
    floating = {key(f"f{n}") for n in range(0, 30, 3)}
    desk = Desk(floating=floating)
    layout = desk.layout
    born = 0
    for _ in range(300):
        roll = rng.random()
        if roll < 0.12 and len(desk.open) < 30:
            desk.arrive(key(f"f{born}"))
            born += 1
        elif roll < 0.17 and desk.open:
            gone = rng.choice(desk.open)
            desk.open.remove(gone)
            desk.port.docked.discard(gone)
            desk.sync()
        elif roll < 0.25 and desk.port.docked:
            desk.undock(rng.choice(sorted(desk.port.docked, key=str)))
        elif roll < 0.27:
            layout.set_tiling(on=not layout.is_tiling)
        elif roll < 0.29:
            layout.tile_all()
        else:
            desk.apply(rng.choice(ACTIONS))

        current = layout.rooms.current
        on_screen = [f for f in desk.open if f not in desk.port.docked]
        # Every frame on screen is in exactly one Room, and no docked frame is.
        assert all(f in layout.rooms for f in on_screen)
        assert not any(f in layout.rooms for f in desk.port.docked)
        here = {f for f in on_screen if layout.rooms.holding(f) is current}
        # Only this Room's frames show, and tiles cover only them.
        assert desk.shown() <= here
        assert layout.is_full_screen or desk.shown() == here
        assert set(layout.rects) <= here
        assert layout.selected in here if here else layout.selected is None
        shown = desk.shown()
        assert layout.input_owner in shown if shown else layout.input_owner is None
        numbers = desk.numbers()
        assert numbers == sorted(set(numbers))
        assert {1, 2, 3, 4, current.number} <= set(numbers)
        assert max(numbers) <= Rooms.MAX_COUNT


def test_visiting_a_frame_goes_to_its_room_and_selects_it() -> None:
    desk = Desk(A, B)
    desk.apply(SwitchRoom(2))
    desk.arrive(C)

    desk.layout.visit(A)
    desk.sync()

    assert (desk.layout.rooms.current.number, desk.layout.selected) == (1, A)


def test_visiting_reaches_past_a_full_screen_frame() -> None:
    desk = Desk(A, B)
    desk.apply(TileAction.TOGGLE_FULLSCREEN)
    desk.apply(SwitchRoom(2))

    desk.layout.visit(A)
    desk.sync()

    assert (desk.layout.selected, desk.shown()) == (A, {A, B})


def test_visiting_a_docked_frame_goes_nowhere() -> None:
    desk = Desk(A, B)
    desk.apply(TileAction.CLOSE)
    desk.apply(SwitchRoom(2))

    desk.layout.visit(B)
    desk.sync()

    assert (desk.layout.rooms.current.number, desk.layout.selected) == (2, None)


def test_moving_an_unseen_frame_out_of_its_room_takes_the_mark() -> None:
    rooms = Rooms()
    rooms.switch(2)
    rooms.admit(key("term"), rooms.room(1))
    rooms.admit(key("table"), rooms.room(1))
    rooms.mark(key("table"))

    rooms.move(key("table"), rooms.room(3))

    assert [e.number for e in rooms.entries() if e.is_marked] == []
