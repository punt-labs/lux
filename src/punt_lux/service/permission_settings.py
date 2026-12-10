"""Plan and apply permission-file updates without reordering existing rules."""

from __future__ import annotations

import json
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Self, cast

from punt_lux.service.activation_file import ActivationFile
from punt_lux.service.permission_rules import LUX_RULES, RETIRED_RULES
from punt_lux.service.repo_activation import Scope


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

    @contextmanager
    def prepare_retirement(self) -> Generator[PermissionEdit]:
        """Plan removing only the retired rules, granting nothing, under the lock."""
        self._refuse_home()
        if not self._file.path.exists():
            yield PermissionEdit(self._file, None, (), ())
            return
        with self._file.locked():
            settings = self._read()
            retired = self._retire_legacy(settings)
            yield self._edit_of(settings, (), retired)

    def _refuse_home(self) -> None:
        if self._file.path.parent.parent.resolve() == Path.home().resolve():
            msg = (
                "the repo is the home directory, whose Claude settings are user-global"
            )
            raise ValueError(msg)

    def _plan(self, *, add: bool) -> PermissionEdit:
        """Edit each tier in memory and serialize only if a rule changed."""
        settings = self._read()
        changed = tuple(
            rule
            for tier, owned in LUX_RULES.items()
            for rule in self._edit(
                self._rule_list(settings, tier, create=add), owned, add=add
            )
        )
        return self._edit_of(settings, changed, self._retire_legacy(settings))

    def _edit_of(
        self,
        settings: dict[str, object],
        changed: tuple[str, ...],
        retired: tuple[str, ...],
    ) -> PermissionEdit:
        """Serialize *settings* only when a rule was added or removed."""
        data = (
            (json.dumps(settings, indent=2) + "\n").encode()
            if changed or retired
            else None
        )
        return PermissionEdit(self._file, data, changed, retired)

    @staticmethod
    def _edit(rules: list[object], owned: tuple[str, ...], *, add: bool) -> list[str]:
        """Add the missing *owned* rules to *rules*, or remove them; return those."""
        if add:
            added = [rule for rule in owned if rule not in rules]
            for rule in sorted(added):
                rules.insert(PermissionSettings._insertion_index(rules, rule), rule)
            return added
        removed = [rule for rule in owned if rule in rules]
        rules[:] = [rule for rule in rules if rule not in owned]
        return removed

    @staticmethod
    def _insertion_index(rules: list[object], rule: str) -> int:
        return next(
            (
                i
                for i, existing in enumerate(rules)
                if isinstance(existing, str) and existing > rule
            ),
            len(rules),
        )

    def _retire_legacy(self, settings: dict[str, object]) -> tuple[str, ...]:
        """Remove every legacy lux rule from *settings*; return those removed."""
        retired: tuple[str, ...] = ()
        for tier, legacy in RETIRED_RULES.items():
            rules = self._rule_list(settings, tier, create=False)
            retired = (*retired, *(rule for rule in legacy if rule in rules))
            rules[:] = [rule for rule in rules if rule not in legacy]
        return retired

    def _read(self) -> dict[str, object]:
        """Return the parsed settings, ``{}`` when absent; refuse a non-object."""
        try:
            data: object = json.loads(self._file.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except json.JSONDecodeError as exc:
            msg = f"{self._label} is not valid JSON ({exc.msg})"
            raise ValueError(msg) from exc
        except UnicodeDecodeError as exc:
            msg = f"{self._label} is not valid UTF-8"
            raise ValueError(msg) from exc
        if not isinstance(data, dict):
            msg = f"{self._label} is not a JSON object"
            raise ValueError(msg)
        return cast("dict[str, object]", data)

    @property
    def _label(self) -> str:
        return f".claude/{self._file.path.name}"

    def _rule_list(
        self, settings: dict[str, object], tier: str, *, create: bool
    ) -> list[object]:
        """Return ``permissions.<tier>``, created if absent and *create*.

        A ``permissions`` or tier of the wrong type is the user's data, so it
        is reported rather than overwritten. Containers created here are only
        written when a rule changes.
        """
        permissions = settings.setdefault("permissions", {})
        if not isinstance(permissions, dict):
            msg = f"{self._label} 'permissions' is not an object"
            raise ValueError(msg)
        tiers = cast("dict[str, object]", permissions)
        rules = tiers.setdefault(tier, []) if create else tiers.get(tier, [])
        if not isinstance(rules, list):
            msg = f"{self._label} 'permissions.{tier}' is not a list"
            raise ValueError(msg)
        return cast("list[object]", rules)
