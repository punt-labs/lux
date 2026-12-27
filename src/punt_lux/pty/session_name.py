"""One terminal session's names, and which of them shows."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.pty.name_text import NameText
from punt_lux.pty.session_refusal import SessionRejectedError
from punt_lux.wire.stream.menu_name import MenuName

if TYPE_CHECKING:
    from punt_lux.pty.record_fields import RecordFields


@final
class SessionName:
    """Hold a session's birth, typed and followed names.

    A typed name beats every other. A launcher's session keeps the launcher's
    name. Otherwise the followed program's name shows, and the birth name when
    there is none.
    """

    _born: str
    _typed: str
    _base: str  # the followed program's name; empty while there is none
    _number: int  # tells two sessions with one base apart
    _is_launchers: bool

    def __new__(cls, born: str) -> Self:
        """Name a plain shell ``born`` until a program or a person renames it."""
        self = super().__new__(cls)
        self._born, self._typed, self._base = born, "", ""
        self._number, self._is_launchers = 1, False
        return self

    @classmethod
    def launched(cls, label: str) -> Self:
        """Name a session a launcher started; no program renames it."""
        self = cls(label)
        self._is_launchers = True
        return self

    @classmethod
    def given(cls, label: str) -> Self:
        """Name a session with the label its creator asked for."""
        self = cls(label)
        self._typed = label
        return self

    def record(self) -> dict[str, object]:
        """Return the names for a hand-over."""
        return {
            "born": self._born,
            "typed": self._typed,
            "base": self._base,
            "number": self._number,
            "launchers": self._is_launchers,
        }

    @classmethod
    def from_record(cls, fields: RecordFields) -> Self:
        """Take back the names a hand-over record holds."""
        self = cls(fields.text("born"))
        self._typed, self._base = fields.text("typed"), fields.text("base")
        self._number = fields.integer("number")
        self._is_launchers = fields.flag("launchers")
        return self

    @property
    def label(self) -> str:
        """The name that shows."""
        if self._typed:
            return self._typed
        if self._base:
            return self.numbered(self._base, self._number)
        return self._born

    @property
    def base(self) -> str:
        """The followed program's name without its number; empty when none."""
        return self._base

    @property
    def typed(self) -> str:
        """The name a person typed; empty when none."""
        return self._typed

    @property
    def follows(self) -> bool:
        """Whether a running program may name this session."""
        return not (self._typed or self._is_launchers)

    @property
    def is_launchers(self) -> bool:
        """Whether a launcher names this session, so no program ever does."""
        return self._is_launchers

    @property
    def reserved(self) -> frozenset[str]:
        """Labels no other session may take, whichever name shows."""
        return frozenset({self._born, self._typed} - {""})

    @staticmethod
    def spelled(typed: str) -> str:
        """Return the label a person's typing asks for; empty for a blank one.

        Raises:
            SessionRejectedError: The text shows nothing, or is too long.
        """
        label = NameText(typed).cleaned
        if not label and typed.strip():
            raise SessionRejectedError("this name has nothing that can be seen")
        if len(label) > MenuName.MAX_LENGTH:
            raise SessionRejectedError(
                f"this name is longer than {MenuName.MAX_LENGTH} characters"
            )
        return label

    def type_as(self, label: str) -> None:
        """Take a name a person typed; an empty one gives it up.

        The followed name is forgotten: it may be stale by the time it shows.
        """
        self._typed = label
        self._base, self._number = "", 1

    def follow(self, base: str, number: int = 1) -> None:
        """Take the followed program's name; an empty ``base`` gives it up."""
        self._base, self._number = base, number

    @staticmethod
    def numbered(base: str, number: int) -> str:
        """Return ``base`` as the ``number``-th of its kind, within the label limit."""
        if number == 1:
            return base
        suffix = f" ({number})"
        return f"{base[: MenuName.MAX_LENGTH - len(suffix)].rstrip()}{suffix}"
