"""Keep detached report bodies, grants and spent request IDs together."""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from punt_lux.hub.passive_body import PassiveBody
from punt_lux.hub.private_database import PrivateDatabase
from punt_lux.wire.model.frame_provenance import FrameProvenance

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

type Secret = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


_UNKNOWN = FrameProvenance(host="unknown", client="unidentified", passive=True)


class ReportDeniedError(PermissionError):
    """A missing, expired or mismatched publication credential."""


class ReportCapacityError(RuntimeError):
    """A new report would exceed the live or lifetime allocation limit."""


class Submit(BaseModel):
    """A durable request ID plus separate private recovery proof."""

    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    request: Secret = Field(repr=False)
    proof: Secret = Field(repr=False)
    name: str = Field(pattern=r"^[a-zA-Z0-9_. -]{1,80}$")
    elements: list[object] = Field(repr=False)

    def binding(self) -> str:
        """Keep only the fingerprint of the client's private recovery proof."""
        return hashlib.sha256(self.proof.encode()).hexdigest()


class Refresh(BaseModel):
    """An update cannot declare a title, source, visibility or placement."""

    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    frame: str = Field(pattern="^report-[a-f0-9]{32}$")
    token: Secret = Field(repr=False)
    elements: list[object] = Field(repr=False)


@dataclass(frozen=True, slots=True, repr=False)
class Report:
    """The public projection. No credentials reach replication."""

    frame: str
    name: str
    body: str
    deadline: float
    provenance: FrameProvenance

    @classmethod
    def from_storage(
        cls, frame: str, name: str, body: str, deadline: float, origin: str | None
    ) -> Self:
        """Keep legacy publications anonymous without borrowing a later writer."""
        source = (
            FrameProvenance.model_validate_json(origin)
            if origin is not None
            else _UNKNOWN
        )
        if not source.passive:
            raise ValueError("Invalid passive publication source")
        return cls(frame, name, body, deadline, source)

    def remaining(self, now: float) -> float:
        """Translate durable absolute time to a monotonic timer duration."""
        return max(0.0, self.deadline - now)


_REQUEST = TypeAdapter(Submit | Refresh)
_TTL = 3 * 86400
# Bound retained bodies to 64 MB at the passive body limit. Never recycle a
# spent request ID: an old retry must not reopen even a long-expired report.
MAX_LIVE = 64
MAX_ISSUED = 16_384
_REVOKE = (
    "UPDATE reports SET token=NULL, proof=NULL, body=NULL, "
    "name=NULL, provenance=NULL WHERE "
)
_PUBLIC = "SELECT frame,name,body,deadline,provenance FROM reports WHERE "
_EXPIRE = _REVOKE + "deadline <= ? AND token IS NOT NULL"


@dataclass(frozen=True, slots=True)
class Publications:
    """Serialize writes under the Hub store lock and persist before acknowledging.

    A daily schedule gets one missed run and another day of scheduling margin.
    The parent directory is the private Hub state directory.
    """

    root: Path
    now: Callable[[], float] = time.time
    renewable: Callable[[str], bool] = lambda _: True
    publisher: FrameProvenance = _UNKNOWN

    def _open(self) -> sqlite3.Connection:
        path = self.root / "publications.db"
        db = PrivateDatabase.connect(path)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS reports (request TEXT PRIMARY KEY, "
                    "proof TEXT, frame TEXT UNIQUE, token TEXT UNIQUE, name TEXT, "
                    "body TEXT, deadline REAL, provenance TEXT)"
                )
                if not any(
                    row[1] == "provenance"
                    for row in db.execute("PRAGMA table_info(reports)")
                ):
                    db.execute("ALTER TABLE reports ADD COLUMN provenance TEXT")
        except sqlite3.Error:
            db.close()
            raise
        return db

    def live(self) -> list[Report]:
        """Restore only unexpired reports, without extending their lives."""
        with closing(self._open()) as db, db:
            db.execute(_EXPIRE, (self.now(),))
            return [
                Report.from_storage(*row)
                for row in db.execute(_PUBLIC + "token IS NOT NULL")
            ]

    def revoke(self, frame: str) -> None:
        """Remove body and both credentials in one commit, retaining the tombstone."""
        with closing(self._open()) as db, db:
            db.execute(_REVOKE + "frame=?", (frame,))

    def publish(
        self,
        raw: object,
        validate: Callable[[PassiveBody], None] = lambda _: None,
        install: Callable[[Report], None] = lambda _: None,
        *,
        before_submit: Callable[[], None] = lambda: None,
    ) -> dict[str, str]:
        """Install before commit, with the caller holding the frame write lock.

        SQLite rolls back the body, grant and deadline if installation raises.
        The caller retains its scene rollback until this transaction commits.
        """
        action = _REQUEST.validate_python(raw)
        body = PassiveBody.parse(action.elements)
        validate(body)
        if isinstance(action, Submit):
            before_submit()
        with closing(self._open()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if isinstance(action, Submit):
                reply = self._submit(db, action, body)
                frame = reply["frame"]
            else:
                self._refresh(db, action, body)
                frame = action.frame
                reply = {}
            report = Report.from_storage(
                *db.execute(
                    _PUBLIC + "frame=?",
                    (frame,),
                ).fetchone()
            )
            install(report)
        return reply

    def _submit(
        self, db: sqlite3.Connection, action: Submit, body: PassiveBody
    ) -> dict[str, str]:
        row = db.execute(
            "SELECT frame,token,proof,name,deadline FROM reports WHERE request=?",
            (action.request,),
        ).fetchone()
        now = self.now()
        if row is not None:
            frame, token, proof, name, deadline = row
            if not token or deadline <= now or name != action.name:
                raise ReportDeniedError
            if not self.renewable(frame) or not secrets.compare_digest(
                proof, action.binding()
            ):
                raise ReportDeniedError
        else:
            self._require_capacity(db, now)
            frame, token = "report-" + secrets.token_hex(16), secrets.token_hex(32)
            db.execute(
                "INSERT INTO reports (request,proof,frame,token,name,body,deadline,"
                "provenance) VALUES (?,?,?,?,?,?,?,?)",
                (
                    action.request,
                    action.binding(),
                    frame,
                    token,
                    action.name,
                    body.json,
                    now + _TTL,
                    self.publisher.model_dump_json(),
                ),
            )
        return {"frame": frame, "token": token}

    @staticmethod
    def _require_capacity(db: sqlite3.Connection, now: float) -> None:
        # Free retained bodies in the same transaction as their replacements.
        # Spent IDs still count against the lifetime limit.
        db.execute(_EXPIRE, (now,))
        issued, live = db.execute(
            "SELECT count(*),count(token) FROM reports"
        ).fetchone()
        if issued >= MAX_ISSUED:
            raise ReportCapacityError("Report history limit reached")
        if live >= MAX_LIVE:
            raise ReportCapacityError("Live report limit reached")

    def _refresh(
        self, db: sqlite3.Connection, action: Refresh, body: PassiveBody
    ) -> None:
        now = self.now()
        changed = db.execute(
            "UPDATE reports SET body=?,deadline=? "
            "WHERE frame=? AND token=? AND deadline>?",
            (body.json, now + _TTL, action.frame, action.token, now),
        )
        if not changed.rowcount or not self.renewable(action.frame):
            raise ReportDeniedError
