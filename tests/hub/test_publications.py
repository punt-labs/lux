"""Exercise grants with a real database and simulated cron intervals."""

from __future__ import annotations

import secrets
from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.publications import Publications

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
