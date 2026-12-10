"""The parsed Claude settings file and every question asked of its rule lists."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Self, cast

from punt_lux.service.permission_rules import LUX_RULES, RETIRED_RULES


class SettingsDocument:
    """A settings file's JSON object, with its rule lists edited in place."""

    __slots__ = ("_data", "_label")

    _data: dict[str, object]
    _label: str

    def __new__(cls, label: str, data: dict[str, object]) -> Self:
        """Bind a parsed object to the *label* that names its file in errors."""
        self = super().__new__(cls)
        self._label = label
        self._data = data
        return self

    @classmethod
    def read(cls, path: Path) -> Self:
        """Return the document at *path*, empty when absent; refuse a non-object.

        Raises:
            ValueError: The file is not UTF-8 JSON holding an object; the message
                names the file.
        """
        label = f".claude/{path.name}"
        try:
            data: object = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls(label, {})
        except json.JSONDecodeError as exc:
            msg = f"{label} is not valid JSON ({exc.msg})"
            raise ValueError(msg) from exc
        except UnicodeDecodeError as exc:
            msg = f"{label} is not valid UTF-8"
            raise ValueError(msg) from exc
        if not isinstance(data, dict):
            msg = f"{label} is not a JSON object"
            raise ValueError(msg)
        return cls(label, cast("dict[str, object]", data))

    def has_retired_rules(self) -> bool:
        """Say whether any retired rule is listed, changing nothing."""
        return any(
            rule in self._rules(tier, create=False)
            for tier, retired in RETIRED_RULES.items()
            for rule in retired
        )

    def retire_legacy(self) -> tuple[str, ...]:
        """Remove every retired rule; return those removed."""
        removed: tuple[str, ...] = ()
        for tier, legacy in RETIRED_RULES.items():
            rules = self._rules(tier, create=False)
            removed = (*removed, *(rule for rule in legacy if rule in rules))
            rules[:] = [rule for rule in rules if rule not in legacy]
        return removed

    def edit_owned(self, *, add: bool) -> tuple[str, ...]:
        """Add the missing lux rules to each tier, or remove them; return those."""
        return tuple(
            rule
            for tier, owned in LUX_RULES.items()
            for rule in self._edit(self._rules(tier, create=add), owned, add=add)
        )

    def serialize(self) -> bytes:
        """Return the document as the file's bytes."""
        return (json.dumps(self._data, indent=2) + "\n").encode()

    def _rules(self, tier: str, *, create: bool) -> list[object]:
        """Return ``permissions.<tier>``, created if absent and *create*.

        A ``permissions`` or tier of the wrong type is the user's data, so it
        is reported rather than overwritten. Containers created here are only
        written when a rule changes.
        """
        permissions = self._data.setdefault("permissions", {})
        if not isinstance(permissions, dict):
            msg = f"{self._label} 'permissions' is not an object"
            raise ValueError(msg)
        tiers = cast("dict[str, object]", permissions)
        rules = tiers.setdefault(tier, []) if create else tiers.get(tier, [])
        if not isinstance(rules, list):
            msg = f"{self._label} 'permissions.{tier}' is not a list"
            raise ValueError(msg)
        return cast("list[object]", rules)

    @staticmethod
    def _edit(rules: list[object], owned: tuple[str, ...], *, add: bool) -> list[str]:
        """Add the missing *owned* rules to *rules*, or remove them; return those."""
        if add:
            added = [rule for rule in owned if rule not in rules]
            for rule in sorted(added):
                rules.insert(SettingsDocument._insertion_index(rules, rule), rule)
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
