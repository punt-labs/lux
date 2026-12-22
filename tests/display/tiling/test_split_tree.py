"""SplitTree: dwindle insert, remove, swap, toggle and neighbour answers."""

from __future__ import annotations

from typing import TypeVar

import pytest

from punt_lux.display.tiling.direction import Direction
from punt_lux.display.tiling.gaps import Gaps
from punt_lux.display.tiling.split_tree import SplitTree
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

HUB = HubId.stub()
WIDE = Rect(0, 0, 1000, 600)
TALL = Rect(0, 0, 600, 1000)
FLAT = Gaps.none()


def key(name: str) -> HubScopedKey:
    return HubScopedKey(HUB, name)


def tree_of(*names: str, region: Rect = WIDE, gaps: Gaps = FLAT) -> SplitTree:
    tree = SplitTree()
    previous = key(names[0])
    for name in names:
        tree.insert(previous, key(name), region, gaps)
        previous = key(name)
    return tree


def test_first_frame_fills_the_region() -> None:
    tree = tree_of("a")
    assert tree.rects(WIDE, FLAT) == {key("a"): WIDE}


def test_insert_splits_focused_right_or_below() -> None:
    tree = tree_of("a", "b")
    rects = tree.rects(WIDE, FLAT)
    assert rects[key("a")] == Rect(0, 0, 500, 600)
    assert rects[key("b")] == Rect(500, 0, 500, 600)


def test_insert_in_a_tall_region_stacks() -> None:
    rects = tree_of("a", "b", region=TALL).rects(TALL, FLAT)
    assert rects[key("b")] == Rect(0, 500, 600, 500)


def test_split_orientation_follows_tile_aspect() -> None:
    # a|b, then b (500x600, taller than wide) splits stacked: spiral.
    rects = tree_of("a", "b", "c").rects(WIDE, FLAT)
    assert rects[key("b")] == Rect(500, 0, 500, 300)
    assert rects[key("c")] == Rect(500, 300, 500, 300)


def test_insert_into_a_tile_that_is_not_the_last() -> None:
    tree = tree_of("a", "b")
    tree.insert(key("a"), key("c"), WIDE, FLAT)
    rects = tree.rects(WIDE, FLAT)
    assert rects[key("a")] == Rect(0, 0, 500, 300)
    assert rects[key("c")] == Rect(0, 300, 500, 300)


def test_insert_rejects_a_frame_already_tiled() -> None:
    tree = tree_of("a", "b")
    with pytest.raises(ValueError, match="already tiled"):
        tree.insert(key("a"), key("b"), WIDE, FLAT)


def test_insert_rejects_an_untiled_focus() -> None:
    tree = tree_of("a")
    with pytest.raises(ValueError, match="not tiled"):
        tree.insert(key("zzz"), key("b"), WIDE, FLAT)


def test_remove_gives_space_to_sibling() -> None:
    tree = tree_of("a", "b", "c")
    tree.remove(key("c"))
    rects = tree.rects(WIDE, FLAT)
    assert rects[key("b")] == Rect(500, 0, 500, 600)


def test_remove_the_last_tile_empties_the_tree() -> None:
    tree = tree_of("a")
    tree.remove(key("a"))
    assert len(tree) == 0


def test_remove_unknown_is_a_no_op() -> None:
    tree = tree_of("a", "b")
    tree.remove(key("zzz"))
    assert tree.frames == (key("a"), key("b"))


def test_preserve_split_removal_never_flips_a_sibling() -> None:
    tree = tree_of("a", "b", "c")  # a | (b / c)
    tree.remove(key("a"))
    rects = tree.rects(WIDE, FLAT)
    assert rects[key("b")] == Rect(0, 0, 1000, 300)  # still stacked


def test_swap_exchanges_leaves() -> None:
    tree = tree_of("a", "b")
    tree.swap(key("a"), key("b"))
    rects = tree.rects(WIDE, FLAT)
    assert rects[key("b")].x == 0
    assert rects[key("a")].x == 500


def test_swap_rejects_an_untiled_frame() -> None:
    with pytest.raises(ValueError, match="not tiled"):
        tree_of("a").swap(key("a"), key("b"))


def test_toggle_split_flips_parent_only() -> None:
    tree = tree_of("a", "b", "c")  # a | (b / c)
    tree.toggle_split(key("c"))  # flips only the b/c split
    rects = tree.rects(WIDE, FLAT)
    assert rects[key("a")] == Rect(0, 0, 500, 600)
    assert rects[key("b")] == Rect(500, 0, 250, 600)
    assert rects[key("c")] == Rect(750, 0, 250, 600)


def test_toggle_split_on_a_lone_tile_changes_nothing() -> None:
    tree = tree_of("a")
    tree.toggle_split(key("a"))
    assert tree.rects(WIDE, FLAT) == {key("a"): WIDE}


def test_ratio_is_fixed() -> None:
    tree = tree_of("a", "b", "c", "d")
    before = tree.rects(WIDE, FLAT)
    after = tree.rects(Rect(0, 0, 2000, 1200), FLAT)
    for frame, rect in before.items():
        assert after[frame].width == pytest.approx(rect.width * 2)
        assert after[frame].height == pytest.approx(rect.height * 2)


def test_gaps_inset_the_region_and_separate_tiles() -> None:
    rects = tree_of("a", "b").rects(WIDE, Gaps.minimal())
    assert rects[key("a")] == Rect(10, 10, 485, 580)
    assert rects[key("b")] == Rect(505, 10, 485, 580)


def test_neighbour_right_and_left() -> None:
    tree = tree_of("a", "b")
    assert tree.neighbours(key("a"), Direction.RIGHT, WIDE, FLAT) == (key("b"),)
    assert tree.neighbours(key("b"), Direction.LEFT, WIDE, FLAT) == (key("a"),)


def test_neighbour_nothing_at_an_edge() -> None:
    tree = tree_of("a", "b")
    assert tree.neighbours(key("a"), Direction.LEFT, WIDE, FLAT) == ()
    assert tree.neighbours(key("a"), Direction.UP, WIDE, FLAT) == ()


def test_neighbour_up_and_down() -> None:
    tree = tree_of("a", "b", "c")  # a | (b / c)
    assert tree.neighbours(key("b"), Direction.DOWN, WIDE, FLAT) == (key("c"),)
    assert tree.neighbours(key("c"), Direction.UP, WIDE, FLAT) == (key("b"),)


def test_neighbour_ties_return_every_nearest_tile() -> None:
    tree = tree_of("a", "b", "c")  # a | (b / c): a's right edge touches both
    assert tree.neighbours(key("a"), Direction.RIGHT, WIDE, FLAT) == (
        key("b"),
        key("c"),
    )


def test_neighbour_needs_overlap_on_the_other_axis() -> None:
    tree = tree_of("a", "b", "c")  # a | (b / c)
    # c is below b, not right of it.
    assert tree.neighbours(key("b"), Direction.RIGHT, WIDE, FLAT) == ()


def test_neighbour_with_gaps_still_finds_the_adjacent_tile() -> None:
    tree = tree_of("a", "b")
    found = tree.neighbours(key("a"), Direction.RIGHT, WIDE, Gaps.minimal())
    assert found == (key("b"),)


T = TypeVar("T")


class Lcg:
    """A seeded sequence for reproducible operation mixes (no crypto needed)."""

    def __init__(self, seed: int) -> None:
        self._state = seed * 2654435761 + 12345

    def below(self, n: int) -> int:
        self._state = (self._state * 6364136223846793005 + 1442695040888963407) % 2**64
        return (self._state >> 33) % n

    def choice(self, items: list[T] | tuple[T, ...]) -> T:
        return items[self.below(len(items))]

    def sample2(self, items: list[T]) -> tuple[T, T]:
        i = self.below(len(items))
        j = (i + 1 + self.below(len(items) - 1)) % len(items)
        return items[i], items[j]


@pytest.mark.parametrize("seed", range(20))
def test_random_edits_keep_tiles_disjoint_and_covering(seed: int) -> None:
    rng = Lcg(seed)
    tree = SplitTree()
    live: list[HubScopedKey] = []
    for n in range(60):
        step = rng.choice(("insert", "insert", "remove", "swap", "toggle"))
        if step == "insert" or not live:
            new = key(f"f{n}")
            tree.insert(rng.choice(live) if live else new, new, WIDE, FLAT)
            live.append(new)
        elif step == "remove":
            gone = rng.choice(live)
            tree.remove(gone)
            live.remove(gone)
        elif step == "swap" and len(live) > 1:
            tree.swap(*rng.sample2(live))
        else:
            tree.toggle_split(rng.choice(live))
        rects = tree.rects(WIDE, FLAT)
        assert sorted(k.local for k in rects) == sorted(k.local for k in live)
        assert sum(r.width * r.height for r in rects.values()) == pytest.approx(
            WIDE.width * WIDE.height if live else 0.0
        )
        for a in rects.values():
            for b in rects.values():
                if a is not b:
                    assert not _overlap(a, b)


def _overlap(a: Rect, b: Rect) -> bool:
    return (
        a.x < b.x + b.width - 1e-6
        and b.x < a.x + a.width - 1e-6
        and a.y < b.y + b.height - 1e-6
        and b.y < a.y + a.height - 1e-6
    )
