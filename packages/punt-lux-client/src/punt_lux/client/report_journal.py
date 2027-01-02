"""Keep the current request or grant independently of the CLI receipt."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import secrets
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Generator


@dataclass(frozen=True, slots=True)
class ReportJournal:
    """One authoritative record and a replaceable receipt for one job."""

    record: Path
    receipt: Path

    @classmethod
    def open(cls, root: Path, profile: str, name: str) -> Self:
        """Keep serialization and recovery independent of receipt directory loss."""
        key = hashlib.sha256(json.dumps([profile, name]).encode()).hexdigest()
        journal = root / "report-journal"
        receipts = root / "report-jobs"
        journal.mkdir(mode=0o700, exist_ok=True)
        receipts.mkdir(mode=0o700, exist_ok=True)
        cls._sync(root)
        return cls(journal / key, receipts / key)

    @contextmanager
    def locked(self) -> Generator[None]:
        """Serialize requests and atomic file replacements on stable lock inodes."""
        with self.record.with_suffix(".lock").open("a") as guard:
            fcntl.flock(guard, fcntl.LOCK_EX)
            legacy = self.receipt.with_suffix(".lock")
            known = legacy.exists()
            with legacy.open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                if not known and not self.record.exists() and not self.receipt.exists():
                    self._save(self.record, {"state": "new"})
                yield

    def recover(self, *, fresh: bool) -> dict[str, str]:
        """Repair a missing receipt or migrate an older receipt before posting."""
        try:
            state: dict[str, str] = json.loads(self.record.read_bytes())
        except FileNotFoundError:
            return self._migrate(fresh=fresh)
        if state == {"state": "new"}:
            return {}
        if not state:
            raise ValueError("Invalid report journal")
        self._save(self.receipt, state)
        return state

    def _migrate(self, *, fresh: bool) -> dict[str, str]:
        try:
            state: dict[str, str] = json.loads(self.receipt.read_bytes())
        except FileNotFoundError:
            if fresh:
                return {}
            raise PermissionError("Missing prior report binding") from None
        if not state:
            raise ValueError("Invalid report receipt")
        self._save(self.record, state)
        return state

    def begin(self, name: str) -> dict[str, str]:
        """Persist the new recovery proof before the first network request."""
        state = {
            "name": name,
            "request": secrets.token_hex(32),
            "proof": secrets.token_hex(32),
        }
        self.commit(state)
        return state

    def commit(self, state: dict[str, str]) -> None:
        """Commit journal first so a torn pair always recovers the newest intent."""
        self._save(self.record, state)
        self._save(self.receipt, state)

    @classmethod
    def _save(cls, path: Path, value: dict[str, str]) -> None:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            out.write(json.dumps(value).encode())
            out.flush()
            os.fsync(out.fileno())
        Path(out.name).replace(path)
        cls._sync(path.parent)

    @staticmethod
    def _sync(directory: Path) -> None:
        fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
