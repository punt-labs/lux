"""TerminalOrigin -- the Lux terminal a request says it was sent from."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.wire.stream.control_fields import ControlError, ControlFields

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["TerminalOrigin"]


@final
class TerminalOrigin:
    """Name one terminal session, or none.

    The id is caller text and attribution only, never proof: it chooses the Room
    a new frame opens in and nothing else. None is a value of its own, so a
    blank, malformed or unexpanded id is simply no origin.

    Inside tmux there is no origin: the variable there dates from when the tmux
    server or session was made and can name an old terminal.
    """

    HEADER: ClassVar[str] = "X-Lux-Origin-Terminal"
    TMUX_HEADER: ClassVar[str] = "X-Lux-Origin-In-Tmux"
    _VARIABLE: ClassVar[str] = "LUX_TERM_SESSION"

    _session: str  # empty for none
    __slots__ = ("_session",)

    def __new__(cls, session: str = "") -> Self:
        """Name the terminal ``session``; empty names none.

        Raises:
            ValueError: ``session`` is not a session id. The text is left out
                of the message.
        """
        if session:
            try:
                ControlFields({"session": session}).session()
            except ControlError:
                msg = "terminal origin is not a session id"
                raise ValueError(msg) from None
        self = super().__new__(cls)
        self._session = session
        return self

    @classmethod
    def none(cls) -> Self:
        """Return the origin of a request no terminal sent."""
        return cls()

    @classmethod
    def parse(cls, raw: object) -> Self:
        """Return the origin ``raw`` names; none when it is not a session id."""
        if not isinstance(raw, str):
            return cls.none()
        try:
            return cls(raw)
        except ValueError:
            return cls.none()

    @classmethod
    def from_environment(cls, environ: Mapping[str, str]) -> Self:
        """Return the origin of a process with the environment ``environ``."""
        if environ.get("TMUX", "").strip():
            return cls.none()
        return cls.parse(environ.get(cls._VARIABLE, ""))

    @classmethod
    def from_headers(cls, headers: Mapping[str, str]) -> Self:
        """Return the origin a request's ``headers`` declare."""
        if headers.get(cls.TMUX_HEADER, "").strip():
            return cls.none()
        return cls.parse(headers.get(cls.HEADER, ""))

    def to_headers(self) -> dict[str, str]:
        """Return the headers that declare this origin; none declares nothing."""
        return {self.HEADER: self._session} if self._session else {}

    @property
    def session(self) -> str:
        """Return the terminal's session id; empty for none."""
        return self._session

    def __bool__(self) -> bool:
        return bool(self._session)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, TerminalOrigin):
            return NotImplemented
        return self._session == other._session

    def __hash__(self) -> int:
        return hash((TerminalOrigin, self._session))

    def __repr__(self) -> str:
        # The id stays out: a repr is what reaches log lines and error text.
        return f"TerminalOrigin({'...' if self._session else ''})"
