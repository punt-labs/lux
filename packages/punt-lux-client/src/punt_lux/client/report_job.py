"""Serialize independent cron invocations with a durable private receipt."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from punt_lux.client.report_journal import ReportJournal
from punt_lux.client.rest_http_call import HttpCall
from punt_lux.client.rest_loopback import LoopbackTransport
from punt_lux.kernel.hub_paths import HubPaths

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.client.rest_transport import HttpTransport


@dataclass(frozen=True, slots=True)
class ReportJob:
    """Scope each job to the local Hub state directory, profile and label."""

    root: Path
    profile: str
    name: str

    @classmethod
    def local(cls, name: str) -> Self:
        """Select a stable local publisher profile across cron processes."""
        paths = HubPaths()
        paths.prepare()
        return cls(paths.dir, os.environ.get("LUX_REPORT_PROFILE", "default"), name)

    def publish(self, raw: dict[str, object], *, fresh: bool) -> None:
        """Reject presentation overrides and send only the report elements."""
        if set(raw) != {"elements"}:
            raise ReportRefusedError(
                "Outside reports accept only elements. Remove presentation fields."
            )
        port = HubPaths(self.root).read_port()
        if port is None:
            raise ConnectionError("Hub unavailable")
        self.send(LoopbackTransport(port, 10), raw["elements"], fresh=fresh)

    def send(
        self, http: HttpTransport, elements: object, *, fresh: bool = False
    ) -> None:
        """Hold the per-job lock across private persistence and acknowledgement."""
        journal = ReportJournal.open(self.root, self.profile, self.name)
        with journal.locked():
            state = journal.recover(fresh=fresh)
            if state:
                try:
                    self._recover(http, elements, journal, state)
                except _RevokedError:
                    if not fresh:
                        raise
                else:
                    return
            state = journal.begin(self.name)
            self._submit(http, elements, journal, state)

    def _recover(
        self,
        http: HttpTransport,
        elements: object,
        journal: ReportJournal,
        state: dict[str, str],
    ) -> None:
        if "request" in state:
            state = self._submit(http, elements, journal, state)
        self._post(http, dict(state, elements=elements))

    def _submit(
        self,
        http: HttpTransport,
        elements: object,
        journal: ReportJournal,
        state: dict[str, str],
    ) -> dict[str, str]:
        reply = self._post(http, dict(state, elements=elements))
        if set(reply) != {"frame", "token"}:
            raise ConnectionError("Missing report receipt")
        journal.commit(reply)
        return reply

    @staticmethod
    def _post(http: HttpTransport, payload: dict[str, object]) -> dict[str, str]:
        call = HttpCall("POST", "/reports", json.dumps(payload).encode(), {})
        response = http.request(call)
        if response.status == 403:
            raise _RevokedError("Report closed or expired")
        if response.status == 413:
            raise ReportRefusedError("Report exceeds the 1 MiB request limit.")
        if response.status == 429:
            raise ReportRefusedError("Hub report capacity reached. No report created.")
        if response.status != 200:
            raise ValueError("Report rejected")
        result: dict[str, str] = json.loads(response.body)
        return result


class _RevokedError(PermissionError):
    """Only a definitive Hub refusal authorizes an explicit resubmission."""


class ReportRefusedError(ValueError):
    """A fixed, credential-free refusal message suitable for the CLI."""
