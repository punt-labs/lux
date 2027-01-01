"""Exercise grants with a real database and simulated cron intervals."""

from __future__ import annotations

import secrets
import sqlite3
from contextlib import closing
from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.publications import Publications
from punt_lux.wire.model.frame_provenance import FrameProvenance

if TYPE_CHECKING:
    from pathlib import Path


def test_daily_restart_and_close(tmp_path: Path) -> None:
    clock = [0.0]
    store = Publications(tmp_path, lambda: clock[0])
    request = {
        "request": secrets.token_hex(32),
        "proof": secrets.token_hex(32),
        "name": "sales",
        "elements": [{"kind": "text", "content": "12"}],
    }
    first = store.publish(request)
    other = store.publish(dict(request, request=secrets.token_hex(32)))
    assert first != other
    clock[0] = 86400
    store = Publications(tmp_path, lambda: clock[0])
    assert store.publish(request) == first
    with pytest.raises(PermissionError):
        store.publish(dict(request, proof=secrets.token_hex(32)))
    refresh = dict(first, elements=[{"kind": "text", "content": 42}])
    before = [(r.frame, r.body, r.deadline) for r in store.live()]
    with pytest.raises(PermissionError):
        store.publish(dict(refresh, token=secrets.token_hex(32)))
    with pytest.raises(PermissionError):
        store.publish(dict(refresh, frame=other["frame"]))
    with pytest.raises(ValueError):
        store.publish(dict(refresh, elements=[{"kind": "button"}]))
    assert [(r.frame, r.body, r.deadline) for r in store.live()] == before
    assert store.publish(refresh) == {}
    clock[0] = 3 * 86400
    assert [r.frame for r in store.live()] == [first["frame"]]
    assert store.live()[0].deadline == 4 * 86400
    with pytest.raises(PermissionError):
        store.publish(dict(refresh, **other))
    store.revoke(first["frame"])
    for attempt in (request, refresh):
        with pytest.raises(PermissionError):
            Publications(tmp_path, lambda: clock[0]).publish(attempt)


def test_origin_only_comes_from_first_acceptance(tmp_path: Path) -> None:
    source = FrameProvenance(host="original", client="author", passive=True)
    request = {
        "request": secrets.token_hex(32),
        "proof": secrets.token_hex(32),
        "name": "sales",
        "elements": [{"kind": "text", "content": "first"}],
    }
    receipt = Publications(tmp_path, publisher=source).publish(request)
    restarted = Publications(
        tmp_path, publisher=FrameProvenance(host="other", client="late", passive=True)
    )
    assert restarted.publish(request) == receipt
    restarted.publish(dict(receipt, elements=[{"kind": "text", "content": "changed"}]))
    [restored] = Publications(tmp_path).live()
    assert restored.provenance == source
    assert "changed" in restored.body
    restarted.revoke(restored.frame)
    with closing(sqlite3.connect(tmp_path / "publications.db")) as db:
        assert (
            db.execute("SELECT provenance, token, proof, body FROM reports").fetchone()
            == (None,) * 4
        )


def test_migration_keeps_legacy_grants_without_inventing_a_publisher(
    tmp_path: Path,
) -> None:
    with closing(sqlite3.connect(tmp_path / "publications.db")) as db, db:
        db.execute(
            "CREATE TABLE reports (request TEXT PRIMARY KEY, proof TEXT, "
            "frame TEXT UNIQUE, token TEXT UNIQUE, name TEXT, body TEXT, deadline REAL)"
        )
        db.execute(
            "INSERT INTO reports VALUES (?,?,?,?,?,?,?)",
            ("request", "proof", "report-" + "f" * 32, "a" * 64, "daily", "[]", 120),
        )
    store = Publications(tmp_path, lambda: 0)
    [legacy] = store.live()
    assert legacy.provenance.passive and legacy.provenance.client == "unidentified"
    assert legacy.deadline == 120
    assert (
        store.publish(
            {
                "frame": legacy.frame,
                "token": "a" * 64,
                "elements": [{"kind": "text", "content": "ok"}],
            }
        )
        == {}
    )
    assert store.live()[0].provenance == legacy.provenance
