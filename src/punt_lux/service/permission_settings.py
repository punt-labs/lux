"""Plan and apply permission-file updates without reordering existing rules."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Self

from punt_lux.service.activation_file import ActivationFile
from punt_lux.service.repo_activation import Scope
from punt_lux.service.settings_document import SettingsDocument


@dataclass(frozen=True, slots=True)
class PermissionChange:
    """What a grant or revoke did to a checkout's scoped settings file.

    ``changed`` lists the rules added (grant) or removed (revoke); ``retired``
    lists the rules an earlier lux granted that either verb strips. Both empty
    with no ``error`` means the file already matched. ``error`` explains why the
    file was left untouched.
    """

    changed: tuple[str, ...] = ()
    error: str = ""
    retired: tuple[str, ...] = ()
    # Names the file in reports; two changes to different files can be equal.
    file_name: str = field(default="settings.json", compare=False)

    @property
    def removal_line(self) -> str:
        """Return the report line naming the retired rules, or ``""`` for none."""
        if not self.retired:
            return ""
        rules = ", ".join(self.retired)
        return f"Permissions removed from .claude/{self.file_name}: {rules}"

    def lines(self, verb: str) -> list[str]:
        """Return the report lines, or none if nothing changed."""
        if self.error:
            return [f"Permissions not changed: {self.error}"]
        lines: list[str] = []
        if self.changed:
            rules = ", ".join(self.changed)
            lines.append(f"Permissions {verb} .claude/{self.file_name}: {rules}")
        if self.retired:
            lines.append(self.removal_line)
        return lines


@dataclass(frozen=True, slots=True)
class PermissionEdit:
    file: ActivationFile
    data: bytes | None
    changed: tuple[str, ...]
    retired: tuple[str, ...]

    @property
    def change(self) -> PermissionChange:
        """Return the report of what committing this edit changes."""
        return PermissionChange(
            changed=self.changed,
            retired=self.retired,
            file_name=self.file.path.name,
        )

    def commit(self) -> None:
        if self.data is not None:
            self.file.write(self.data)


class PermissionSettings:
    __slots__ = ("_file",)

    _file: ActivationFile

    def __new__(cls, root: Path | str, scope: Scope = "project") -> Self:
        """Bind the permission manager to a project root."""
        self = super().__new__(cls)
        name = "settings.json" if scope == "project" else "settings.local.json"
        self._file = ActivationFile(Path(root) / ".claude" / name)
        return self

    def apply(self, *, add: bool) -> PermissionChange:
        """Apply the grant or revoke under the lock, reporting any refusal."""
        try:
            with self.prepare(add=add) as edit:
                edit.commit()
                return edit.change
        except ValueError as exc:
            return PermissionChange(error=str(exc))
        except OSError as exc:
            return PermissionChange(error=exc.strerror or type(exc).__name__)

    @contextmanager
    def prepare(self, *, add: bool) -> Generator[PermissionEdit]:
        """Validate and plan a settings update while holding the settings lock."""
        self._refuse_home()
        if not add and not self._file.path.exists():
            yield PermissionEdit(self._file, None, (), ())
            return
        with self._file.locked():
            yield self._plan(add=add)

    def has_retired_rules(self) -> bool:
        """Say whether the file holds a retired rule, reading without the lock.

        The answer only decides whether to take the lock: taking it creates the
        lock file, which a file with nothing to strip must not leave behind.
        """
        self._refuse_home()
        return self._document().has_retired_rules()

    @contextmanager
    def prepare_retirement(self) -> Generator[PermissionEdit]:
        """Plan removing only the retired rules, granting nothing, under the lock.

        The plan is made from a read taken under the lock, so a change another
        tool made since :meth:`has_retired_rules` is kept.
        """
        self._refuse_home()
        with self._file.locked():
            document = self._document()
            retired = document.retire_legacy()
            yield self._edit_of(document, (), retired)

    def _refuse_home(self) -> None:
        if self._file.path.parent.parent.resolve() == Path.home().resolve():
            msg = (
                "the repo is the home directory, whose Claude settings are user-global"
            )
            raise ValueError(msg)

    def _document(self) -> SettingsDocument:
        return SettingsDocument.read(self._file.path)

    def _plan(self, *, add: bool) -> PermissionEdit:
        """Edit each tier in memory and serialize only if a rule changed."""
        document = self._document()
        changed = document.edit_owned(add=add)
        return self._edit_of(document, changed, document.retire_legacy())

    def _edit_of(
        self,
        document: SettingsDocument,
        changed: tuple[str, ...],
        retired: tuple[str, ...],
    ) -> PermissionEdit:
        """Serialize *document* only when a rule was added or removed."""
        data = document.serialize() if changed or retired else None
        return PermissionEdit(self._file, data, changed, retired)
