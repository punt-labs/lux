"""Compare fixed inventories of immutable board rows."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import cast

import pytest

from punt_lux.wire.mesh.inventory import (
    InventoryEntry,
    InventoryPage,
    InventoryScope,
    InventorySnapshot,
    InventoryValue,
)

SCOPE = InventoryScope("office", "blue", "hub-a", "round-1")


def entry(sequence: int) -> InventoryEntry:
    return InventoryEntry.from_row(sequence, {"text": str(sequence)})


def snapshot(*ids: int) -> InventorySnapshot:
    return InventorySnapshot(SCOPE, map(entry, ids))


def test_equal_maxima_and_room_gaps() -> None:
    local = snapshot(1, 3, 8)
    peer = snapshot(1, 2, 8)
    (delta,) = local.compare(peer.pages())
    assert delta.send == (3,)
    assert delta.request == (2,)
    assert list(local.compare(local.pages())) == []


def test_digest_uses_the_complete_canonical_row() -> None:
    first = InventoryEntry.from_row(1, {"z": {"x": 2, "a": "é"}, "b": 1})
    second = InventoryEntry.from_row(1, {"b": 1, "z": {"a": "é", "x": 2}})
    assert first == second
    assert first.digest == sha256('{"b":1,"z":{"a":"é","x":2}}'.encode()).hexdigest()


def test_digest_uses_ecmascript_number_serialization() -> None:
    row = InventoryEntry.from_row(1, {"z": 1.0, "a": -0.0})
    assert row.digest == sha256(b'{"a":0,"z":1}').hexdigest()
    assert row == InventoryEntry.from_row(1, {"a": 0, "z": 1})


def test_digest_orders_astral_keys_by_utf16_code_units() -> None:
    row = InventoryEntry.from_row(1, {"\ue000": 1, "\U00010000": 2})
    expected = '{"\U00010000":2,"\ue000":1}'.encode()
    assert row.digest == sha256(expected).hexdigest()


@pytest.mark.parametrize(
    "value", [float("nan"), float("inf"), -float("inf"), 2**53, -(2**53)]
)
def test_noncanonical_numbers_are_rejected(value: float | int) -> None:
    with pytest.raises(ValueError):
        InventoryEntry.from_row(1, {"payload": [value]})


def test_canonical_row_limit_counts_utf8_bytes_including_structure() -> None:
    payload = "é" * ((4 * 1024 * 1024 - len(b'{"x":""}')) // 2)
    InventoryEntry.from_row(1, {"x": payload})
    with pytest.raises(ValueError, match="4 MiB"):
        InventoryEntry.from_row(1, {"x": payload + "a"})


def test_fixed_snapshot_and_shifted_page_boundary() -> None:
    rows = [entry(n) for n in range(1, 258)]
    peer = InventorySnapshot(SCOPE, rows)
    rows.clear()
    pages = list(peer.pages())
    assert [len(p.entries) for p in pages] == [128, 128, 1]
    assert [p.final for p in pages] == [False, False, True]
    for value in (SCOPE, entry(3), *pages):
        assert isinstance(value, InventoryValue)
        assert type(value).from_dict(json.loads(json.dumps(value.to_dict()))) == value
    (delta,) = snapshot(*range(2, 258)).compare(pages)
    assert delta.request == (1,)
    assert delta.send == ()


def test_source_reads_one_entry_ahead_and_reopens_for_comparison() -> None:
    reads: list[int] = []

    def rows() -> Iterator[InventoryEntry]:
        reads.append(0)
        for sequence in range(1, 385):
            reads[-1] += 1
            yield entry(sequence)

    local = InventorySnapshot.from_source(SCOPE, rows)
    pages = local.pages()
    assert reads == []
    first = next(pages)
    assert reads == [129]
    second = next(pages)
    assert reads == [257]
    (last,) = pages
    assert reads == [384]
    assert [first, second, last] == list(snapshot(*range(1, 385)).pages())
    assert list(local.compare([first, second, last])) == []
    assert reads == [384, 384]
    differences = local.compare(snapshot().pages())
    assert next(differences).send == tuple(range(1, 129))
    assert reads == [384, 384, 128]


def test_external_read_transaction_pins_both_scans(tmp_path: Path) -> None:
    path = tmp_path / "inventory.db"
    with (
        closing(sqlite3.connect(path)) as reader,
        closing(sqlite3.connect(path)) as writer,
    ):
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("CREATE TABLE notes (seq INTEGER PRIMARY KEY)")
        writer.execute("INSERT INTO notes VALUES (1), (3)")
        writer.commit()

        def rows() -> Iterator[InventoryEntry]:
            for (seq,) in reader.execute("SELECT seq FROM notes ORDER BY seq"):
                yield entry(seq)

        reader.execute("BEGIN")
        local = InventorySnapshot.from_source(SCOPE, rows)
        pages = list(local.pages())
        writer.execute("INSERT INTO notes VALUES (2)")
        writer.commit()
        assert list(local.compare(pages)) == []
        reader.rollback()
        assert list(rows()) == [entry(1), entry(2), entry(3)]


def test_bad_scope_and_source_fail_before_reading_rows() -> None:
    def unreadable(_: int) -> InventoryEntry:
        raise AssertionError("must validate scope before reading")

    with pytest.raises(ValueError, match="scope"):
        InventorySnapshot(cast("InventoryScope", object()), map(unreadable, [1]))
    with pytest.raises(ValueError, match="factory"):
        InventorySnapshot.from_source(
            SCOPE, cast("Callable[[], Iterator[InventoryEntry]]", object())
        )


@pytest.mark.parametrize("end", [127, 128])
def test_source_validates_order_across_local_page_boundaries(end: int) -> None:
    def rows() -> Iterator[InventoryEntry]:
        yield from map(entry, range(1, 129))
        yield entry(end)

    local = InventorySnapshot.from_source(SCOPE, rows)
    with pytest.raises(ValueError, match="increase"):
        list(local.pages())
    with pytest.raises(ValueError, match="increase"):
        list(local.compare(snapshot().pages()))


@pytest.mark.parametrize("count", [0, 1, 127, 128, 129, 256, 257])
def test_source_and_frozen_snapshots_have_identical_pages(count: int) -> None:
    ids = range(1, count + 1)
    local = InventorySnapshot.from_source(SCOPE, lambda: map(entry, ids))
    assert list(local.pages()) == list(snapshot(*ids).pages())


def test_conflict_across_page_boundary() -> None:
    local = snapshot(*range(2, 130))
    rows = [entry(n) for n in range(1, 129)]
    rows.append(InventoryEntry.from_row(129, {"text": "changed"}))
    with pytest.raises(ValueError, match="conflict"):
        list(local.compare(InventorySnapshot(SCOPE, rows).pages()))


def test_reject_invalid_constructor_inputs_before_comparison() -> None:
    invalid = cast("InventoryEntry", object())
    foreign = cast("InventoryScope", object())
    with pytest.raises(ValueError):
        InventorySnapshot(foreign, ())
    with pytest.raises(ValueError):
        InventorySnapshot(SCOPE, [invalid])
    with pytest.raises(ValueError):
        InventoryPage(foreign, 0, (), True)
    with pytest.raises(ValueError):
        InventoryPage(SCOPE, 0, (invalid,), True)
    with pytest.raises(ValueError):
        InventoryPage(SCOPE, 0, (entry(1),) * 129, True)


def test_same_ids_with_different_content_never_match() -> None:
    peer = InventorySnapshot(SCOPE, [InventoryEntry.from_row(1, {"text": "other"})])
    with pytest.raises(ValueError, match="conflict"):
        list(snapshot(1).compare(peer.pages()))


def test_empty_inventory_is_explicit_and_differences_are_bounded() -> None:
    empty = snapshot()
    (page,) = empty.pages()
    assert page.final and not page.entries
    full = snapshot(*range(1, 257))
    assert [len(d.send) for d in full.compare([page])] == [128, 128]
    assert [len(d.request) for d in empty.compare(full.pages())] == [128, 128]


@pytest.mark.parametrize("field", ["layout_id", "room_id", "origin", "round_id"])
def test_scope_mismatch(field: str) -> None:
    (page,) = snapshot(1).pages()
    foreign = replace(page, scope=replace(SCOPE, **{field: "other"}))
    with pytest.raises(ValueError):
        list(snapshot(1).compare([foreign]))
    with pytest.raises(ValueError):
        replace(SCOPE, **{field: " "})


def test_reject_incomplete_repeated_and_overlapping_pages() -> None:
    local = snapshot(*range(1, 130))
    first, last = local.pages()
    overlap = replace(last, entries=(entry(128),))
    for stream in (
        [],
        [first],
        [last],
        [first, first],
        [first, last, last],
        [first, overlap],
    ):
        with pytest.raises(ValueError):
            list(local.compare(stream))


@pytest.mark.parametrize("ids", [(1, 1), (2, 1), (0,), (-1,), (True,), (2**63,)])
def test_reject_invalid_sequence(ids: tuple[int, ...]) -> None:
    with pytest.raises(ValueError):
        snapshot(*ids)


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        [None],
        [entry(1).to_dict()] * 129,
        [entry(2).to_dict(), entry(1).to_dict()],
        [entry(1).to_dict()] * 2,
        [{"sequence": True, "digest": "f" * 64}],
        [{"sequence": 1, "digest": "g" * 64}],
    ],
)
def test_reject_bad_wire_entries(bad: object) -> None:
    (page,) = snapshot(1).pages()
    with pytest.raises(ValueError):
        InventoryPage.from_dict(page.to_dict() | {"entries": bad})


@pytest.mark.parametrize(
    "bad",
    [
        {"scope": None},
        {"type": "other"},
        {"extra": 1},
        {"index": False},
        {"index": -1},
        {"final": 1},
        {"final": False, "entries": []},
    ],
)
def test_reject_invalid_envelope(bad: dict[str, object]) -> None:
    (page,) = snapshot(1).pages()
    with pytest.raises(ValueError):
        InventoryPage.from_dict(page.to_dict() | bad)
