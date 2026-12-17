"""A batch of log patches means what applying its entries one at a time means."""

from __future__ import annotations

from itertools import product

import pytest

from punt_lux.wire.model.elements.log import LogElement
from punt_lux.wire.model.patch_batch import PatchBatch
from punt_lux.wire.model.write_errors import MalformedPatchError

_MENU: tuple[dict[str, object], ...] = (
    {"lines": ["x", "y", "z"]},
    {"append_lines": ["a", "b", "c"]},
    {"append_lines": ["d"]},
    {"max_lines": 2},
    {"max_lines": 8},
    {"follow": False},
)
_BATCHES = [batch for size in (1, 2, 3, 4) for batch in product(_MENU, repeat=size)]


def _fresh() -> LogElement:
    return LogElement.from_dict(
        {"kind": "log", "id": "l", "max_lines": 5, "lines": [f"o{i}" for i in range(5)]}
    )


def _state(elem: LogElement) -> tuple[list[str], int, bool]:
    return [line.text for line in elem.lines], elem.max_lines, elem.follow


@pytest.mark.parametrize("entries", _BATCHES, ids=range(len(_BATCHES)))
def test_a_merged_batch_equals_its_entries_applied_in_turn(
    entries: tuple[dict[str, object], ...],
) -> None:
    sequential = _fresh()
    for fields in entries:
        sequential.apply_patch(fields)
    try:
        batch = PatchBatch.from_wire([{"id": "l", "set": e} for e in entries])
    except MalformedPatchError:
        return  # a batch the merge cannot keep faithful is refused, never altered
    merged = _fresh()
    merged.apply_patch(dict(batch.field_patches[0].fields))
    assert _state(merged) == _state(sequential)


def test_the_refusals_are_only_a_cap_after_what_it_trims() -> None:
    trimmed = {"lines", "append_lines", "max_lines"}
    refused = 0
    for entries in _BATCHES:
        keys = [next(iter(e)) for e in entries]
        has_late_cap = any(
            key == "max_lines" and trimmed & set(keys[:i]) for i, key in enumerate(keys)
        )
        try:
            PatchBatch.from_wire([{"id": "l", "set": e} for e in entries])
        except MalformedPatchError:
            refused += 1
            assert has_late_cap
        else:
            assert not has_late_cap
    assert refused > 0


def _ten_lines_cap_100() -> LogElement:
    return LogElement.from_dict(
        {
            "kind": "log",
            "id": "l",
            "max_lines": 100,
            "lines": [f"o{i}" for i in range(10)],
        }
    )


@pytest.mark.parametrize(
    "entries",
    [
        [
            {"max_lines": 5},
            {"append_lines": [f"n{i}" for i in range(20)]},
            {"max_lines": 50},
        ],
        [{"max_lines": 2}, {"max_lines": 100}],
    ],
    ids=["lower-append-raise", "lower-then-raise"],
)
def test_lowering_then_raising_the_cap_is_refused_not_merged_wrongly(
    entries: list[dict[str, object]],
) -> None:
    sequential = _ten_lines_cap_100()
    for fields in entries:
        sequential.apply_patch(fields)
    with pytest.raises(MalformedPatchError, match="max_lines"):
        PatchBatch.from_wire([{"id": "l", "set": e} for e in entries])
    # Sent as separate updates, each entry means what it says.
    assert len(sequential.lines) < 10
