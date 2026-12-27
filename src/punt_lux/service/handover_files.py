"""The two files through which a restart command and a terminal daemon talk."""

from __future__ import annotations

import json
import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Literal, Self, cast, final

from punt_lux.kernel.home_paths import LuxHome

logger = logging.getLogger(__name__)


@final
class _PrivateJson:
    """One private JSON object, replaced whole so no reader sees half of it."""

    @staticmethod
    def write(path: Path, fields: dict[str, object]) -> bool:
        """Replace ``path``, or log why not: a daemon outlives a failing disk."""
        try:
            _PrivateJson.replace(path, fields)
        except OSError:
            logger.exception("Terminal daemon could not write %s", path.name)
            return False
        return True

    @staticmethod
    def replace(path: Path, fields: dict[str, object]) -> None:
        """Replace ``path``.

        Raises:
            OSError: The file cannot be written.
        """
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.TemporaryDirectory(dir=path.parent) as scratch:
            whole = Path(scratch) / path.name
            whole.write_text(json.dumps(fields), encoding="utf-8")
            whole.replace(path)

    @staticmethod
    def read(path: Path) -> dict[str, object]:
        """Return the object in ``path``; empty when there is no usable file."""
        try:
            value: object = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(value, dict):
            return {}
        table = cast("dict[object, object]", value)
        return {str(key): item for key, item in table.items()}


@final
@dataclass(frozen=True, slots=True)
class OwnerNote:
    """``pty-owner.json``: the daemon that can take a hand-over signal.

    A daemon that wrote none is never signalled, since an unhandled signal
    would end it and its programs.
    """

    pid: int  # 0 when no daemon has written a note
    handover_format: int

    @staticmethod
    def path() -> Path:
        return LuxHome.resolve().root / "pty-owner.json"

    @classmethod
    def read(cls) -> Self:
        fields = _PrivateJson.read(cls.path())
        pid, form = fields.get("pid"), fields.get("format")
        if not isinstance(pid, int) or not isinstance(form, int):
            return cls(0, 0)
        return cls(pid, form)

    def write(self) -> None:
        _PrivateJson.write(
            self.path(), {"pid": self.pid, "format": self.handover_format}
        )

    def withdraw(self) -> None:
        """Remove the note, unless another daemon has since written its own."""
        try:
            if self.read().pid == self.pid:
                self.path().unlink(missing_ok=True)
        except OSError:
            logger.exception("Terminal daemon could not remove its owner note")


@final
@dataclass(frozen=True, slots=True)
class HandoverOutcome:
    """``pty-handover.json``: what became of one hand-over."""

    # "unrecorded": the daemon finished but could not write what became of it.
    result: Literal["pending", "kept", "refused", "ended", "unrecorded"]
    terminals: tuple[str, ...] = ()
    reason: str = ""

    _NAMES: ClassVar[str] = "terminals"

    @staticmethod
    def path() -> Path:
        return LuxHome.resolve().root / "pty-handover.json"

    @classmethod
    def read(cls) -> Self:
        fields = _PrivateJson.read(cls.path())
        result, names = fields.get("result"), fields.get(cls._NAMES)
        reason = str(fields.get("reason", ""))
        listed = cast("list[object]", names) if isinstance(names, list) else []
        terminals = tuple(map(str, listed))
        if result == "kept":
            return cls("kept", terminals)
        if result == "refused":
            return cls("refused", terminals, reason)
        if result == "ended":
            return cls("ended", terminals)
        if result is None and not cls.path().exists():
            return cls("unrecorded")
        return cls("pending", terminals)

    @classmethod
    def begin(cls) -> None:
        """Forget the last outcome, proving the next one can be recorded.

        Raises:
            OSError: The file cannot be written.
        """
        _PrivateJson.replace(cls.path(), {"result": "pending"})

    def write(self) -> None:
        """Record this outcome.

        A final one that cannot be written removes the file, so a waiting
        command stops waiting: removing works on a full disk.
        """
        fields: dict[str, object] = {
            "result": self.result,
            self._NAMES: list(self.terminals),
            "reason": self.reason,
        }
        is_written = _PrivateJson.write(self.path(), fields)
        if not is_written and self.result in ("kept", "refused"):
            try:
                self.path().unlink(missing_ok=True)
            except OSError:
                logger.exception("Terminal daemon could not remove the old outcome")

    def summary(self) -> str:
        """Say how many terminals were kept and which.

        Raises:
            RuntimeError: The hand-over was refused.
        """
        if self.result == "unrecorded":
            raise RuntimeError(
                "The terminal daemon could not write the result of the restart. "
                "Your programs are still running. "
                "See ~/.punt-labs/lux/logs/lux.log."
            )
        if self.result != "kept":
            raise RuntimeError(
                f"The terminal daemon kept its old code: {self.reason}. "
                "Your programs are still running."
            )
        if not self.terminals:
            return "Kept 0 terminals."
        count = len(self.terminals)
        noun = "terminal" if count == 1 else "terminals"
        return f"Kept {count} {noun}: {', '.join(self.terminals)}."
