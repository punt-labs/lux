"""Exercise recovery with a lost first response and a denied refresh."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from punt_lux.client.report_job import ReportJob
from punt_lux.client.rest_transport import HttpResponse
from punt_lux.hub.publications import Publications

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.client.rest_http_call import HttpCall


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
