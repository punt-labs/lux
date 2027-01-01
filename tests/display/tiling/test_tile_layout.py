"""TileLayout: arrival, selection, every TileAction, tiling off, random sequences."""

from __future__ import annotations

import pytest

from punt_lux.display.tiling.gaps import Gaps
from punt_lux.display.tiling.placement import Mode
from punt_lux.display.tiling.tile_action import TileAction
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
    """Frames behind the layout: which take keys, which can be ended."""

    def __init__(
        self, takes_keys: set[HubScopedKey] | None = None, ends: bool = False
    ) -> None:
        self.takes_keys = takes_keys or set()
        self.ends = ends
        self.ended: list[HubScopedKey] = []
        self.docked: list[HubScopedKey] = []

    def accepts_keys(self, frame: HubScopedKey) -> bool:
        return frame in self.takes_keys

    def can_end(self, frame: HubScopedKey) -> bool:
        return self.ends

    def terminal_of(self, frame: HubScopedKey) -> None:
        """No fake frame is a terminal."""

    def rename(self, terminal: HubScopedKey, label: str, answer: object) -> None:
        """Nothing is renamed here."""

    def retitle(self, frame: HubScopedKey, title: str) -> None:
        """No fake frame is retitled."""

    def end(self, frame: HubScopedKey) -> None:
        self.ended.append(frame)

    def dock(self, frame: HubScopedKey) -> None:
        self.docked.append(frame)

    def initial_room(self, frame: HubScopedKey) -> None:
        return None

    def origin_hosts(self, frame: HubScopedKey) -> tuple[HubScopedKey, ...]:
        return ()

    def holds_terminal(self, frame: HubScopedKey) -> bool:
        """These tests' frames are terminals: each takes the keys as it arrives."""
        return True

    def floats_by_default(self, frame: HubScopedKey) -> bool:
        return False


def layout_of(*frames: HubScopedKey, port: FakePort | None = None) -> TileLayout:
    layout = TileLayout(port or FakePort(), Gaps.none())
    shown: list[HubScopedKey] = []
    for frame in frames:
        shown.append(frame)
        layout.sync(shown, REGION)
    return layout


class QuietPort(FakePort):
    """Frames that show no terminal, except those named in ``terminals``."""

    def __init__(
        self,
        takes_keys: set[HubScopedKey] | None = None,
        terminals: set[HubScopedKey] | None = None,
        floaters: set[HubScopedKey] | None = None,
    ) -> None:
        super().__init__(takes_keys)
        self.terminals = terminals or set()
        self.floaters = floaters or set()

    def holds_terminal(self, frame: HubScopedKey) -> bool:
        return frame in self.terminals

    def floats_by_default(self, frame: HubScopedKey) -> bool:
        return frame in self.floaters


def test_new_frame_takes_focus() -> None:
    """Only a terminal, or a frame opening in an empty Room, takes it."""
    layout = layout_of(A, port=QuietPort())
    assert (layout.selected, layout.take_focus_request()) == (A, A)
    layout.sync([A, B], REGION)
    assert (layout.selected, layout.take_focus_request()) == (A, None)
    assert B in layout.unlooked
    assert layout.rects[B] == Rect(500, 0, 500, 600)


def test_a_new_terminal_takes_focus() -> None:
    layout = layout_of(A, B, port=QuietPort(terminals={B}))
    assert (layout.selected, layout.take_focus_request()) == (B, B)
    assert B not in layout.unlooked


def test_keys_do_not_fall_to_a_window_nobody_chose() -> None:
    layout = layout_of(A, B, port=QuietPort({B}))
    assert layout.input_owner is None
    layout.select(B)
    assert layout.input_owner == B


def test_a_quiet_window_is_revealed_without_focus() -> None:
    layout = layout_of(A, port=QuietPort())
    layout.take_revealed()
    layout.sync([A, B], REGION)
    assert layout.take_revealed() == {B}


def test_a_quiet_window_leaves_full_screen_alone() -> None:
    layout = layout_of(A, port=QuietPort())
    layout.apply(TileAction.TOGGLE_FULLSCREEN)
    layout.sync([A, B], REGION)
    assert layout.is_full_screen
    assert layout.selected == A
    assert B in layout.unlooked


def test_a_quiet_floating_window_floats_above_without_the_keys() -> None:
    layout = layout_of(A, port=QuietPort(floaters={B}))
    layout.sync([A, B], REGION)
    assert layout.placement(B).mode is Mode.FREE
    assert layout.selected == A


def test_a_still_pointer_claims_a_window_only_as_it_lands() -> None:
    layout = layout_of(A, port=QuietPort())
    layout.sync([A, B], REGION)
    for _ in range(3):
        layout.sync([A, B], REGION)
    layout.pointer_over(B, moved=False, button_held=False, popup_open=False)
    assert layout.selected == A
    layout.sync([A, B, C], REGION)
    layout.sync([A, B, C], REGION)
    layout.pointer_over(C, moved=False, button_held=False, popup_open=False)
    assert layout.selected == C
    assert C not in layout.unlooked


def test_a_frame_the_person_undocked_takes_focus() -> None:
    layout = layout_of(A, B, port=QuietPort())
    layout.sync([B], REGION, docked=[A])
    layout.sync([B, A], REGION)
    assert layout.selected == A


def test_the_successor_of_the_selected_frame_takes_its_place() -> None:
    layout = layout_of(A, B, port=QuietPort())
    layout.sync([B, C], REGION, closed=[A], successions=[(A, C)])
    assert layout.selected == C


def test_the_first_frame_fills_the_region() -> None:
    assert layout_of(A).rects == {A: REGION}


def test_new_frame_splits_the_selected_tile() -> None:
    layout = layout_of(A, B)
    layout.select(A)
    layout.sync([A, B, C], REGION)
    assert layout.rects[A] == Rect(0, 0, 500, 300)
    assert layout.rects[C] == Rect(0, 300, 500, 300)
    assert layout.selected == C


def test_a_frame_floated_by_the_toggle_asks_for_window_focus_to_come_to_the_front() -> (
    None
):
    layout = layout_of(A, B)
    layout.take_focus_request()
    layout.apply(TileAction.TOGGLE_FLOAT)
    assert layout.take_focus_request() == B


def test_a_focus_request_is_spent_once() -> None:
    layout = layout_of(A)
    layout.take_focus_request()
    assert layout.take_focus_request() is None


def test_new_frame_exits_fullscreen() -> None:
    layout = layout_of(A, B)
    layout.apply(TileAction.TOGGLE_FULLSCREEN)
    layout.sync([A, B, C], REGION)
    assert not layout.is_full_screen
    assert layout.selected == C


def test_a_frame_that_left_gives_its_space_to_the_sibling() -> None:
    layout = layout_of(A, B)
    layout.sync([A], REGION)
    assert layout.rects == {A: REGION}


def test_selection_falls_to_the_most_recent_survivor() -> None:
    layout = layout_of(A, B, C)
    layout.sync([A, B], REGION)
    assert layout.selected == B


def test_a_docked_frame_that_returns_is_inserted_as_new() -> None:
    layout = layout_of(A, B)
    layout.sync([B], REGION, docked=[A])
    layout.sync([B, A], REGION)
    assert layout.selected == A
    assert layout.rects[B] == Rect(0, 0, 500, 600)


def test_close_runs_end_action_else_docks() -> None:
    port = FakePort(ends=True)
    layout = layout_of(A, B, port=port)
    layout.apply(TileAction.CLOSE)
    assert port.ended == [B]
    assert port.docked == []
    assert B in layout.rects  # the frame stays until the Hub removes it


def test_close_docks_a_frame_with_no_end_action() -> None:
    port = FakePort(ends=False)
    layout = layout_of(A, B, port=port)
    layout.apply(TileAction.CLOSE)
    assert port.docked == [B]
    assert layout.rects == {A: REGION}
    assert layout.selected == A


def test_close_with_no_frames_does_nothing() -> None:
    layout = TileLayout(FakePort(), Gaps.none())
    layout.apply(TileAction.CLOSE)
    assert layout.selected is None


def test_focus_moves_to_the_neighbour() -> None:
    layout = layout_of(A, B)
    layout.apply(TileAction.FOCUS_LEFT)
    assert layout.selected == A
    layout.apply(TileAction.FOCUS_RIGHT)
    assert layout.selected == B


def test_focus_at_an_edge_stays() -> None:
    layout = layout_of(A, B)
    layout.apply(TileAction.FOCUS_RIGHT)
    layout.apply(TileAction.FOCUS_DOWN)
    assert layout.selected == B


def test_focus_tie_goes_to_the_most_recently_selected() -> None:
    layout = layout_of(A, B, C)  # a | (b / c)
    layout.select(B)
    layout.select(C)
    layout.select(A)
    layout.apply(TileAction.FOCUS_RIGHT)
    assert layout.selected == C


def test_swap_keeps_selection() -> None:
    layout = layout_of(A, B)
    layout.apply(TileAction.SWAP_LEFT)
    assert layout.selected == B
    assert layout.rects[B].x == 0
    assert layout.rects[A].x == 500


@pytest.mark.parametrize(
    ("action", "first"),
    [
        (TileAction.SWAP_RIGHT, A),
        (TileAction.SWAP_UP, A),
        (TileAction.SWAP_DOWN, A),
    ],
)
def test_swap_with_nothing_that_way_changes_nothing(
    action: TileAction, first: HubScopedKey
) -> None:
    layout = layout_of(A, B)
    layout.apply(action)
    assert layout.rects[first].x == 0


def test_toggle_split_flips_the_selected_tiles_parent() -> None:
    layout = layout_of(A, B)
    layout.apply(TileAction.TOGGLE_SPLIT)
    assert layout.rects[A] == Rect(0, 0, 1000, 300)
    assert layout.rects[B] == Rect(0, 300, 1000, 300)


def test_fullscreen_toggle_restores_tiles() -> None:
    layout = layout_of(A, B)
    tiles = layout.rects
    layout.apply(TileAction.TOGGLE_FULLSCREEN)
    assert layout.placement(B).mode is Mode.FULLSCREEN
    assert layout.placement(B).rect == REGION
    assert layout.placement(A).mode is Mode.HIDDEN
    layout.apply(TileAction.TOGGLE_FULLSCREEN)
    assert layout.rects == tiles
    assert layout.placement(A).mode is Mode.TILED


@pytest.mark.parametrize(
    "action",
    [
        TileAction.FOCUS_LEFT,
        TileAction.SWAP_LEFT,
        TileAction.TOGGLE_SPLIT,
        TileAction.TOGGLE_FLOAT,
    ],
)
def test_fullscreen_ignores_move_swap_split_and_float(action: TileAction) -> None:
    layout = layout_of(A, B)
    layout.apply(TileAction.TOGGLE_FULLSCREEN)
    tiles, selected = layout.rects, layout.selected
    layout.apply(action)
    assert (layout.rects, layout.selected, layout.is_full_screen) == (
        tiles,
        selected,
        True,
    )


def test_the_fullscreen_frame_closing_exits_fullscreen() -> None:
    layout = layout_of(A, B)
    layout.apply(TileAction.TOGGLE_FULLSCREEN)
    layout.apply(TileAction.CLOSE)  # no end action: docks
    assert not layout.is_full_screen
    assert layout.selected == A


def test_float_toggle_round_trip() -> None:
    layout = layout_of(A, B)
    layout.apply(TileAction.TOGGLE_FLOAT)
    assert layout.rects == {A: REGION}
    assert layout.placement(B).mode is Mode.FREE
    assert layout.selected == B
    layout.apply(TileAction.TOGGLE_FLOAT)
    assert layout.placement(B).mode is Mode.TILED
    assert layout.rects[A] == Rect(0, 0, 500, 600)
    assert layout.selected == B


def test_tiling_off_returns_floating_placement() -> None:
    layout = layout_of(A, B)
    layout.set_tiling(on=False)
    assert layout.placement(A).mode is Mode.FREE
    assert layout.placement(B).mode is Mode.FREE
    assert not layout.is_tiling


def test_turning_tiling_back_on_restores_the_layout() -> None:
    layout = layout_of(A, B)
    tiles = layout.rects
    layout.set_tiling(on=False)
    layout.sync([A, B, C], REGION)  # a frame arrives while off
    layout.set_tiling(on=True)
    assert layout.placement(C).mode is Mode.TILED
    assert layout.rects[A].x == tiles[A].x == 0


def test_input_owner_is_last_accepting_frame() -> None:
    layout = layout_of(A, B, C, port=FakePort({A}))
    assert layout.selected == C
    assert layout.input_owner == A


def test_input_owner_is_the_selected_frame_when_it_accepts() -> None:
    layout = layout_of(A, B, port=FakePort({A, B}))
    assert layout.input_owner == B


def test_input_owner_is_none_when_nothing_accepts() -> None:
    assert layout_of(A, B).input_owner is None


def test_pointer_motion_selects_a_tile() -> None:
    layout = layout_of(A, B)
    layout.pointer_over(A, moved=True, button_held=False, popup_open=False)
    assert layout.selected == A


def test_pointer_selection_takes_window_focus() -> None:
    layout = layout_of(A, B)
    layout.take_focus_request()
    layout.pointer_over(A, moved=True, button_held=False, popup_open=False)
    assert layout.take_focus_request() == A


def test_pointer_over_the_selected_tile_requests_no_focus() -> None:
    layout = layout_of(A, B)
    layout.take_focus_request()
    layout.pointer_over(B, moved=True, button_held=False, popup_open=False)
    assert layout.take_focus_request() is None


def test_pointer_held_or_still_requests_no_focus() -> None:
    layout = layout_of(A, B)
    layout.take_focus_request()
    layout.pointer_over(A, moved=False, button_held=False, popup_open=False)
    layout.pointer_over(A, moved=True, button_held=True, popup_open=False)
    assert layout.take_focus_request() is None


def test_pointer_is_ignored_in_fullscreen() -> None:
    layout = layout_of(A, B)
    layout.apply(TileAction.TOGGLE_FULLSCREEN)
    layout.pointer_over(A, moved=True, button_held=False, popup_open=False)
    assert layout.selected == B


def test_selecting_another_frame_leaves_fullscreen() -> None:
    layout = layout_of(A, B)
    layout.apply(TileAction.TOGGLE_FULLSCREEN)
    layout.select(A)
    assert not layout.is_full_screen
    assert layout.selected == A


def test_selecting_an_unknown_frame_changes_nothing() -> None:
    layout = layout_of(A)
    layout.select(key("zzz"))
    assert layout.selected == A


class Lcg:
    """A seeded sequence for reproducible operation mixes."""

    def __init__(self, seed: int) -> None:
        self._state = seed * 2654435761 + 12345

    def below(self, n: int) -> int:
        self._state = (self._state * 6364136223846793005 + 1442695040888963407) % 2**64
        return (self._state >> 33) % n


@pytest.mark.parametrize("seed", range(25))
def test_random_sequences_keep_the_invariants(seed: int) -> None:
    rng = Lcg(seed)
    actions = list(TileAction)
    layout = TileLayout(FakePort({key("f0")}), Gaps.none())
    live: list[HubScopedKey] = []
    counter = 0
    for _ in range(80):
        step = rng.below(6)
        if step == 0 or not live:
            counter += 1
            live.append(key(f"f{counter}"))
        elif step == 1:
            live.pop(rng.below(len(live)))
        elif step == 2:
            layout.select(live[rng.below(len(live))])
        else:
            layout.apply(actions[rng.below(len(actions))])
        layout.sync(list(live), REGION)
        _assert_invariants(layout, live)


def _assert_invariants(layout: TileLayout, live: list[HubScopedKey]) -> None:
    rects = layout.rects
    assert set(rects) <= set(live)
    assert layout.selected is None or layout.selected in live
    assert (layout.selected is None) == (not live)
    if layout.is_full_screen:
        assert layout.selected is not None
        assert layout.placement(layout.selected).mode is Mode.FULLSCREEN
    area = sum(r.width * r.height for r in rects.values())
    assert area == pytest.approx(REGION.width * REGION.height if rects else 0.0)
    tiles = list(rects.values())
    for i, a in enumerate(tiles):
        for b in tiles[i + 1 :]:
            assert not (
                a.x < b.x + b.width - 1e-6
                and b.x < a.x + a.width - 1e-6
                and a.y < b.y + b.height - 1e-6
                and b.y < a.y + a.height - 1e-6
            )


def test_tile_actions_but_close_and_dock_do_nothing_while_tiling_is_off() -> None:
    layout = layout_of(A, B)
    layout.set_tiling(on=False)
    before = layout.selected
    for action in TileAction:
        if action not in (TileAction.CLOSE, TileAction.DOCK_FRAME):
            layout.apply(action)
    assert (layout.selected, layout.is_tiling) == (before, False)
    assert layout.is_full_screen is False


def test_close_still_ends_a_frame_while_tiling_is_off() -> None:
    port = FakePort(ends=True)
    layout = layout_of(A, B, port=port)
    layout.set_tiling(on=False)
    layout.apply(TileAction.CLOSE)
    assert port.ended == [B]


class FloatingPort(FakePort):
    """A port whose frames in ``floaters`` declare the floating flag."""

    def __init__(self, floaters: set[HubScopedKey]) -> None:
        super().__init__()
        self.floaters = floaters

    def origin_hosts(self, frame: HubScopedKey) -> tuple[HubScopedKey, ...]:
        return ()

    def floats_by_default(self, frame: HubScopedKey) -> bool:
        return frame in self.floaters


def test_a_frame_declaring_floating_arrives_floating_and_tiles_are_unchanged() -> None:
    layout = layout_of(A, B)
    before = layout.rects
    port = FloatingPort({C})
    layout = TileLayout(port, Gaps.none())
    shown = [A, B]
    layout.sync(shown, REGION)
    tiles = layout.rects
    layout.sync([A, B, C], REGION)
    assert layout.placement(C).mode is Mode.FREE
    assert layout.rects == tiles == before


def test_a_frame_without_the_flag_tiles() -> None:
    layout = TileLayout(FloatingPort(set()), Gaps.none())
    layout.sync([A, B], REGION)
    assert layout.placement(B).mode is Mode.TILED


def test_the_flag_is_read_once_so_a_tiled_frame_stays_tiled() -> None:
    layout = TileLayout(FloatingPort({A}), Gaps.none())
    layout.sync([A], REGION)
    layout.select(A)
    layout.apply(TileAction.TOGGLE_FLOAT)
    assert layout.placement(A).mode is Mode.TILED
    layout.sync([A], REGION)
    assert layout.placement(A).mode is Mode.TILED


def test_toggle_float_still_floats_a_default_floating_frame_back_to_tiled() -> None:
    layout = TileLayout(FloatingPort({A}), Gaps.none())
    layout.sync([A], REGION)
    layout.apply(TileAction.TOGGLE_FLOAT)
    assert layout.placement(A).mode is Mode.TILED


def test_a_tiled_frame_arriving_after_a_floater_splits_the_last_tile() -> None:
    layout = TileLayout(FloatingPort({B}), Gaps.none())
    layout.sync([A, B], REGION)
    layout.sync([A, B, C], REGION)
    assert layout.placement(A).mode is Mode.TILED
    assert layout.placement(C).mode is Mode.TILED


def test_tile_all_tiles_every_floating_frame() -> None:
    layout = layout_of(A, B, C)
    layout.apply(TileAction.TOGGLE_FLOAT)
    floated = layout.has_floating
    assert C not in layout.rects
    layout.tile_all()
    assert (floated, layout.has_floating) == (True, False)
    assert set(layout.rects) == {A, B, C}


def test_tile_all_leaves_full_screen_so_every_frame_shows() -> None:
    layout = layout_of(A, B, C)
    layout.apply(TileAction.TOGGLE_FLOAT)
    layout.apply(TileAction.TOGGLE_FULLSCREEN)
    was_full = layout.is_full_screen
    layout.tile_all()
    assert (was_full, layout.is_full_screen, layout.has_floating) == (
        True,
        False,
        False,
    )
    assert set(layout.rects) == {A, B, C}
