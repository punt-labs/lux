"""WarnOnce -- the first sighting of a key is reported, repeats are not."""

from __future__ import annotations

from punt_lux.display.renderers.imgui.warn_once import WarnOnce


def test_the_first_sighting_of_a_key_is_new() -> None:
    assert WarnOnce().first("a")


def test_a_repeat_of_a_key_is_not_new() -> None:
    seen = WarnOnce()
    seen.first("a")

    assert not seen.first("a")


def test_a_different_key_is_new() -> None:
    seen = WarnOnce()
    seen.first("a")

    assert seen.first("b")


def test_memory_is_bounded_so_a_flood_of_keys_cannot_grow_it_forever() -> None:
    seen = WarnOnce()
    for n in range(WarnOnce.MAX_KEYS + 5):
        seen.first(n)

    assert len(seen) <= WarnOnce.MAX_KEYS


def test_looking_a_key_up_does_not_record_it() -> None:
    seen = WarnOnce()

    assert "a" not in seen
    assert seen.first("a")
    assert "a" in seen
