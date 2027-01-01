"""Check report admission and legacy reads through the mounted REST routes."""

from __future__ import annotations

import secrets
from typing import TYPE_CHECKING

import pytest

from punt_lux.hub import publications
from punt_lux.kernel.hub_paths import HubPaths

from ._fakes import DEFAULT_IDENTITY, make_client

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    HubPaths().prepare()


def _report() -> dict[str, object]:
    return {
        "request": secrets.token_hex(32),
        "proof": secrets.token_hex(32),
        "name": "canary-title",
        "elements": [{"kind": "text", "content": "canary-content"}],
    }


@pytest.mark.usefixtures("isolated")
def test_legacy_reads_exclude_passive_publications() -> None:
    with make_client(identity={}) as client:
        receipt = client.post("/reports", json=_report()).json()
        frame = receipt["frame"]
        for headers in ({}, DEFAULT_IDENTITY):
            listing = client.get("/scenes", headers=headers)
            assert listing.status_code == 200
            assert frame not in listing.text and "canary" not in listing.text
            inspection = client.get(f"/scenes/{frame}", headers=headers)
            assert inspection.status_code in (401, 404)
            assert "canary" not in inspection.text
            assert receipt["token"] not in inspection.text


@pytest.mark.usefixtures("isolated")
def test_oversize_chunked_request_is_rejected_before_json_decode() -> None:
    with make_client() as client:
        response = client.post(
            "/reports",
            headers={"content-type": "application/json"},
            content=iter([b" " * 700_000, b" " * 700_000, b"not JSON"]),
        )
        assert response.status_code == 413


@pytest.mark.usefixtures("isolated")
def test_report_quota_preserves_grants_and_spent_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(publications, "MAX_LIVE", 1, raising=False)
    monkeypatch.setattr(publications, "MAX_ISSUED", 2, raising=False)
    store = publications.Publications(HubPaths().dir)
    with make_client() as client:
        original = _report()
        receipt = client.post("/reports", json=original).json()
        assert client.post("/reports", json=_report()).status_code == 429
        assert client.post("/reports", json=original).json() == receipt
        store.revoke(receipt["frame"])
        second = client.post("/reports", json=_report()).json()
        refresh = dict(second, elements=original["elements"])
        assert client.post("/reports", json=refresh).status_code == 200
        store.revoke(second["frame"])
        assert client.post("/reports", json=_report()).status_code == 429
        assert client.post("/reports", json=original).status_code == 403
        assert client.post("/reports", json=refresh).status_code == 403
        assert not store.live()


@pytest.mark.usefixtures("isolated")
def test_inert_table_cells_survive_submission() -> None:
    report = _report()
    report["elements"] = [
        {"kind": "table", "columns": ["Ready"], "rows": [[True], [False], [None]]}
    ]
    with make_client() as client:
        assert client.post("/reports", json=report).status_code == 200
        (live,) = publications.Publications(HubPaths().dir).live()
        assert "[[true], [false], [null]]" in live.body
