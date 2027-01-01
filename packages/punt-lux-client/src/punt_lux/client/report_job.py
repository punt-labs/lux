"""Serialize independent cron invocations with a durable private receipt."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import secrets
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

from punt_lux.client.rest_http_call import HttpCall
from punt_lux.client.rest_loopback import LoopbackTransport
from punt_lux.kernel.hub_paths import HubPaths

if TYPE_CHECKING:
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
            raise ValueError("Expected an elements object")
        port = HubPaths(self.root).read_port()
        if port is None:
            raise ConnectionError("Hub unavailable")
        self.send(LoopbackTransport(port, 10), raw["elements"], fresh=fresh)

    def send(
        self, http: HttpTransport, elements: object, *, fresh: bool = False
    ) -> None:
        """Hold the per-job lock across private persistence and acknowledgement."""
        key = hashlib.sha256(json.dumps([self.profile, self.name]).encode()).hexdigest()
        directory = self.root / "report-jobs"
        directory.mkdir(mode=0o700, exist_ok=True)
        path = directory / key
        with path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if path.exists():
                try:
                    self._send_locked(path, http, elements, recovering=True)
                except _RevokedError:
                    if not fresh:
                        raise
                else:
                    return
            self._send_locked(path, http, elements, recovering=False)

    def _send_locked(
        self, path: Path, http: HttpTransport, elements: object, *, recovering: bool
    ) -> None:
        if recovering:
            state = json.loads(path.read_bytes())
        else:
            state = {
                "name": self.name,
                "request": secrets.token_hex(32),
                "proof": secrets.token_hex(32),
            }
            self._save(path, state)
        reply = self._post(http, dict(state, elements=elements))
        if "request" in state:
            if set(reply) != {"frame", "token"}:
                raise ConnectionError("Missing report receipt")
            self._save(path, reply)
            if recovering:
                self._post(http, dict(reply, elements=elements))

    @staticmethod
    def _post(http: HttpTransport, payload: dict[str, object]) -> dict[str, str]:
        call = HttpCall("POST", "/reports", json.dumps(payload).encode(), {})
        response = http.request(call)
        if response.status == 403:
            raise _RevokedError("Report closed or expired")
        if response.status != 200:
            raise ValueError("Report rejected")
        result: dict[str, str] = json.loads(response.body)
        return result

    @staticmethod
    def _save(path: Path, value: dict[str, str]) -> None:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            out.write(json.dumps(value).encode())
            out.flush()
            os.fsync(out.fileno())
        Path(out.name).replace(path)
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


class _RevokedError(PermissionError):
    """Only a definitive Hub refusal authorizes an explicit resubmission."""
