"""Exercise recovery with a lost first response and a denied refresh."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest

from punt_lux.client.report_job import ReportJob
from punt_lux.client.rest_transport import HttpResponse
from punt_lux.hub.publications import Publications

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.client.rest_http_call import HttpCall


@dataclass(frozen=True)
class _Local:
    store: Publications

    def request(self, call: HttpCall) -> HttpResponse:
        try:
            result = self.store.publish(json.loads(call.body or b"{}"))
        except PermissionError:
            return HttpResponse(status=403, body=b"{}")
        return HttpResponse(status=200, body=json.dumps(result).encode())


def _receipt(root: Path) -> Path:
    (path,) = [p for p in (root / "report-jobs").iterdir() if not p.suffix]
    return path


@pytest.mark.parametrize("revoked", [False, True])
def test_missing_receipt_preserves_lifetime(tmp_path: Path, *, revoked: bool) -> None:
    store = Publications(tmp_path)
    data = [{"kind": "text", "content": "first"}]
    ReportJob(tmp_path, "daily", "sales").send(_Local(store), data)
    (first,) = store.live()
    receipt = _receipt(tmp_path)
    receipt.rename(tmp_path / "lost")
    assert receipt.with_suffix(".lock").exists()
    job = ReportJob(tmp_path, "daily", "sales")
    if revoked:
        store.revoke(first.frame)
        with pytest.raises(PermissionError):
            job.send(_Local(store), data)
        assert store.live() == []
        job.send(_Local(store), data, fresh=True)
        (replacement,) = store.live()
        assert replacement.frame != first.frame
    else:
        job.send(_Local(store), [{"kind": "text", "content": "updated"}])
        assert len(store.live()) == 1
        (updated,) = store.live()
        assert updated.frame == first.frame
        assert "updated" in updated.body
        assert receipt.read_bytes() == (tmp_path / "lost").read_bytes()
    assert receipt.stat().st_mode & 0o777 == 0o600


def test_lost_ack(tmp_path: Path) -> None:
    store = Publications(tmp_path)
    calls: list[str] = []

    class Transport:
        def request(self, call: HttpCall) -> HttpResponse:
            calls.append(call.path)
            try:
                result = store.publish(json.loads(call.body or b"{}"))
            except PermissionError:
                return HttpResponse(status=403, body=b"{}")
            if len(calls) == 1:
                raise ConnectionError
            return HttpResponse(status=200, body=json.dumps(result).encode())

    def run_job(profile: str = "daily") -> None:
        job = ReportJob(tmp_path, profile, "sales")
        job.send(Transport(), [{"kind": "text", "content": len(calls)}])

    with pytest.raises(ConnectionError):
        run_job()
    _receipt(tmp_path).rename(tmp_path / "pending-lost")
    run_job()
    (first,) = store.live()
    assert '"1"' in first.body
    run_job("other")
    assert len(store.live()) == 2
    store.revoke(first.frame)
    with pytest.raises(PermissionError):
        run_job()
    assert len(store.live()) == 1


def test_repeated_deliberate_submission_after_lost_response(tmp_path: Path) -> None:
    store = Publications(tmp_path)
    requests: list[str] = []

    class Transport:
        def request(self, call: HttpCall) -> HttpResponse:
            raw = json.loads(call.body or b"{}")
            requests.append(raw.get("request", "refresh"))
            result = store.publish(raw)
            if len(requests) == 1:
                raise ConnectionError
            return HttpResponse(status=200, body=json.dumps(result).encode())

    job = ReportJob(tmp_path, "daily", "sales")
    data = [{"kind": "text", "content": 10}]
    with pytest.raises(ConnectionError):
        job.send(Transport(), data, fresh=True)
    job.send(Transport(), data, fresh=True)
    assert len(store.live()) == 1
