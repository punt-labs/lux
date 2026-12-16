"""WireScalarShape accepts exactly the values the Hub's WireScalar accepts."""

from __future__ import annotations

import logging

import pytest

from punt_lux.display.replica.wire_scalar_shape import WireScalarShape


@pytest.mark.parametrize(
    "value",
    [
        "text",
        "",
        True,
        3,
        1.5,
        ("a", "b"),
        (),
        (0.1, 0.2, 0.3, 1.0),
        (1, 2),
        ["a", "b"],
        frozenset({"a", "b"}),
        frozenset(),
    ],
)
def test_an_allowed_form_is_accepted(value: object) -> None:
    assert WireScalarShape.accepts(value)


@pytest.mark.parametrize(
    "value",
    [
        None,
        {"nested": 1},
        (("x",),),
        [["bad"]],
        ("a", 1.0),
        (True, False),
        frozenset({1, 2}),
        frozenset({"a", 1}),
        object(),
    ],
)
def test_a_malformed_shape_is_rejected(value: object) -> None:
    assert not WireScalarShape.accepts(value)


def test_a_frozenset_narrows_to_a_sorted_tuple() -> None:
    assert WireScalarShape.narrowed(frozenset({"b", "a"})) == ("a", "b")


def test_every_other_form_passes_through_narrowing() -> None:
    assert WireScalarShape.narrowed((0.1, 0.2)) == (0.1, 0.2)


def test_accepted_keeps_wire_scalars_and_drops_the_rest(
    caplog: pytest.LogCaptureFixture,
) -> None:
    slots = [("a:x", "ok"), ("secret:y", {"bad": 1}), ("b:z", frozenset({"q", "p"}))]
    with caplog.at_level(logging.WARNING):
        kept = WireScalarShape.accepted(slots, lambda key: key.partition(":")[2])
    assert kept == {"a:x": "ok", "b:z": ("p", "q")}
    assert [r.getMessage() for r in caplog.records] == [
        "dropped a non-wire widget slot: y"
    ]
