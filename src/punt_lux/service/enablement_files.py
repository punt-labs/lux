"""Plan and apply the file changes for Lux repository integration."""

from __future__ import annotations

import json
import logging
from collections.abc import Generator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

from punt_lux.service.activation_file import ActivationFile
from punt_lux.service.claude_import import ClaudeImport
from punt_lux.service.claude_permissions import ProjectPermissions
from punt_lux.service.repo_activation import Checkout, Scope

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class EnablementFiles:
    imports: ClaudeImport
    root: Path
    scope: Scope

    class WriteBatch:
        __slots__ = ("_notes", "_undo")
        _notes: list[str]
        _undo: ExitStack

        def __new__(cls) -> EnablementFiles.WriteBatch:
            self = super().__new__(cls)
            self._notes = []
            self._undo = ExitStack()
            return self

        def note(self, line: str) -> None:
            """Record a line to report to the user; an empty line is ignored."""
            if line:
                self._notes.append(line)

        @property
        def notice(self) -> str | None:
            """Return the recorded lines joined by newlines, or ``None`` for none."""
            # Absence is the contract: ActivationState.notice is itself optional.
            return "\n".join(self._notes) if self._notes else None

        def mark(self, path: Path) -> None:
            if not path.exists():
                self.write(ActivationFile(path), b"")

        def write(self, file: ActivationFile, data: bytes | None) -> None:
            if data is None:
                return
            target = ActivationFile(file.path.resolve())
            original = target.read()
            if original == data:
                return
            target.write(data)
            self._undo.callback(self._restore, target, original)

        @staticmethod
        def _restore(target: ActivationFile, original: bytes | None) -> None:
            if original is None:
                target.path.unlink(missing_ok=True)
            else:
                target.write(original)

        @classmethod
        @contextmanager
        def writes(cls) -> Generator[EnablementFiles.WriteBatch]:
            with (batch := cls())._undo as undo:
                yield batch
                undo.pop_all()

    @contextmanager
    def integration(self, *, add: bool) -> Generator[WriteBatch]:
        with (
            self.imports.prepare(add=add) as data,
            ProjectPermissions(self.root, self.scope).prepare(add=add) as edit,
            self.WriteBatch.writes() as batch,
        ):
            batch.write(self.imports.host, data)
            batch.write(edit.file, edit.data)
            batch.note(edit.change.removal_line)
            yield batch

    @contextmanager
    def retirement(self, private_paths: tuple[Path, ...]) -> Generator[WriteBatch]:
        """Strip the retired rules from this scope's settings, granting nothing.

        ``private_paths`` are the settings file and its lock file; they must be
        private before the lock file is created, and only when a rule is stripped.

        The settings lock is held for the life of the batch, as in
        :meth:`integration`, so a rollback never restores over another tool's
        edit. With no retired rule nothing is locked, written or created; with
        one, the files must be private before the lock file is created.

        Raises:
            ValueError: A retired rule is present and the settings file or its
                lock is not ignored and untracked, or the file is malformed.
        """
        permissions = ProjectPermissions(self.root, self.scope)
        if not permissions.has_retired_rules():
            with self.WriteBatch.writes() as batch:
                yield batch
            return
        Checkout(self.root).require_private(*private_paths)
        with (
            permissions.prepare_retirement() as edit,
            self.WriteBatch.writes() as batch,
        ):
            batch.write(edit.file, edit.data)
            batch.note(edit.change.removal_line)
            yield batch


@dataclass(frozen=True, slots=True)
class VendoredGuide:
    directory: Path

    @property
    def guide(self) -> ActivationFile:
        return ActivationFile(self.directory / "CLAUDE.md")

    @property
    def inventory(self) -> ActivationFile:
        return ActivationFile(self.directory / ".vendored-manifest")

    @property
    def paths(self) -> tuple[Path, Path]:
        return self.guide.path, self.inventory.path

    def _check_refresh(self, recorded: bytes, original: bytes | None) -> None:
        previous: object = json.loads(recorded)
        if previous not in ([], ["CLAUDE.md"]):
            msg = f"Unexpected vendored paths in {self.inventory.path}"
            raise ValueError(msg)
        if previous == [] and original is not None:
            msg = f"Unowned guide path is occupied: {self.guide.path}"
            raise ValueError(msg)

    def prepare(self, *, refresh: bool) -> bytes | None:
        original = self.guide.read()
        if original is not None and not refresh:
            return None
        recorded = self.inventory.read()
        if refresh and recorded is not None:
            self._check_refresh(recorded, original)
        content = files("punt_lux.service").joinpath("lux-guide.md").read_bytes()
        if original not in (None, content) and recorded is None:
            logger.warning("Replacing previously deposited guide %s", self.guide.path)
        return content

    def deposit(
        self, content: bytes | None, *, batch: EnablementFiles.WriteBatch
    ) -> None:
        if content is not None:
            batch.write(self.guide, content)
            batch.write(self.inventory, b'["CLAUDE.md"]\n')
