"""The marks a drawing can carry: which exist, where they show, and the user's pick."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field, replace
from typing import Final, Self, cast, final

from punt_lux.wire.model.elements.draw_command_kind import DrawCommand
from punt_lux.wire.model.elements.draw_decoder import DrawCommandDecoder
from punt_lux.wire.model.patch_value_error import PatchValueError

__all__ = ["DrawMarks", "DrawPick"]

# The bound the regions have, for mark names and for one mark's commands.
_LIMIT: Final = 256
_NAME_LIMIT: Final = 128


@final
@dataclass(frozen=True, slots=True)
class DrawPick:
    """The region a click chose: a ``picked`` value that no JSON can spell."""

    region: str


@final
@dataclass(frozen=True, slots=True)
class DrawMarks:
    """Named command lists, the regions showing them, and the user's pick.

    Commands in a mark are placed from the top-left corner of the region that
    shows it. No field is ever changed in place; a change returns a copy.
    """

    definitions: Mapping[str, tuple[DrawCommand, ...]] = field(
        default_factory=dict[str, tuple[DrawCommand, ...]]
    )
    marked: Mapping[str, str] = field(default_factory=dict[str, str])
    pick_mark: str | None = None  # absent: a click leaves no mark
    picked: str | None = None  # absent: the user has chosen nothing

    @classmethod
    def decode(cls, raw: Mapping[str, object]) -> Self:
        """Read the mark fields of a drawing's wire dict; each is optional."""
        marks = cls().with_definitions(raw.get("marks", {}))
        picked = raw.get("picked")
        return replace(
            marks.with_marked(raw.get("marked", {})).with_pick_mark(
                raw.get("pick_mark")
            ),
            picked=None if picked is None else cls._name(picked, "picked"),
        )

    @property
    def records_picks(self) -> bool:
        """Return whether a click leaves a mark."""
        return self.pick_mark is not None

    @property
    def shows_any(self) -> bool:
        """Return whether any region has a mark to paint."""
        return bool(self.marked) or self.picked is not None

    def takes(self, region_id: str) -> bool:
        """Return whether a click may still choose ``region_id``."""
        return self.picked is None and region_id not in self.marked

    def commands_for(self, region_id: str) -> tuple[DrawCommand, ...]:
        """Return what ``region_id`` shows, nothing for a region with no mark."""
        name = self.pick_mark if region_id == self.picked else None
        name = self.marked.get(region_id, name)
        return () if name is None else self.definitions.get(name, ())

    def with_definitions(self, value: object) -> Self:
        """Return a copy with the named command lists ``value`` holds."""
        decoder = DrawCommandDecoder.default()
        definitions: dict[str, tuple[DrawCommand, ...]] = {}
        for key, commands in self._entries(value, "marks").items():
            name = self._name(key, "a mark name")
            definitions[name] = decoder.decode_all(commands, f"marks[{name!r}]")
            if len(definitions[name]) > _LIMIT:
                msg = f"marks[{name!r}] takes at most {_LIMIT} commands"
                raise PatchValueError(msg)
        return replace(self, definitions=definitions)

    def with_marked(self, value: object) -> Self:
        """Return a copy showing ``value``, with the user's pick cleared."""
        marked = {
            self._name(region, "a marked region"): self._name(mark, "a marked mark")
            for region, mark in self._entries(value, "marked").items()
        }
        return replace(self, marked=marked, picked=None)

    def with_pick_mark(self, value: object) -> Self:
        """Return a copy where a click leaves the mark ``value``; ``None`` for none."""
        if value is None:
            return replace(self, pick_mark=None, picked=None)
        return replace(self, pick_mark=self._name(value, "pick_mark"))

    def with_picked(self, value: object) -> Self:
        """Return a copy holding a click's choice, or none for ``None``."""
        if value is None:
            return replace(self, picked=None)
        if not isinstance(value, DrawPick):
            msg = "picked is set by a click; update may only clear it, with null"
            raise PatchValueError(msg)
        return replace(self, picked=value.region)

    def without_pick(self) -> Self:
        """Return a copy with no pick."""
        return replace(self, picked=None)

    def errors(self, regions: Collection[str]) -> tuple[str, ...]:
        """Name every mark and marked region that does not exist."""
        errors: list[str] = []
        if self.pick_mark is not None and self.pick_mark not in self.definitions:
            errors.append(f"pick_mark names no mark in marks: {self.pick_mark!r}")
        for region, mark in self.marked.items():
            if region not in regions:
                errors.append(f"marked names no region of this drawing: {region!r}")
            if mark not in self.definitions:
                errors.append(f"marked[{region!r}] names no mark in marks: {mark!r}")
        return tuple(errors)

    def to_dict(self) -> dict[str, object]:
        """Encode only the fields that hold something."""
        fields = self.every_field()
        return {key: value for key, value in fields.items() if value not in (None, {})}

    def every_field(self) -> dict[str, object]:
        """Encode all four fields, the empty ones included."""
        return {
            "marks": {
                name: [command.to_dict() for command in commands]
                for name, commands in self.definitions.items()
            },
            "marked": dict(self.marked),
            "pick_mark": self.pick_mark,
            "picked": self.picked,
        }

    @staticmethod
    def _entries(value: object, where: str) -> Mapping[object, object]:
        """Narrow ``value`` to a mapping no larger than the bound."""
        if not isinstance(value, Mapping):
            msg = f"{where} must be a mapping; got {type(value).__name__}"
            raise PatchValueError(msg)
        entries = cast("Mapping[object, object]", value)
        if len(entries) > _LIMIT:
            msg = f"{where} takes at most {_LIMIT} entries"
            raise PatchValueError(msg)
        return entries

    @staticmethod
    def _name(value: object, where: str) -> str:
        """Return ``value`` as a name: 1 to 128 printable characters."""
        if (
            not isinstance(value, str)
            or not value.strip()
            or len(value) > _NAME_LIMIT
            or not value.isprintable()
        ):
            msg = f"{where} must be 1 to {_NAME_LIMIT} printable characters: {value!r}"
            raise PatchValueError(msg)
        return value
