"""What the daemon knows about a session at birth: its id and request."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Self, cast

from punt_lux.pty.launcher import Launcher
from punt_lux.wire.stream.new_request import NewRequest

if TYPE_CHECKING:
    from punt_lux.pty.record_fields import RecordFields


@dataclass(frozen=True, slots=True)
class SessionSpec:
    """A session's identity, the request that started it and what it runs.

    The launcher is the one resolved at birth, so a later edit of the list never
    changes a running session.
    """

    SESSION_ENVIRONMENT: ClassVar[str] = "LUX_TERM_SESSION"

    name: str
    request: NewRequest
    launcher: Launcher = Launcher.SHELL

    def __post_init__(self) -> None:
        if self.request.launcher != self.launcher.name:
            raise ValueError(f"request names launcher {self.request.launcher!r}")

    def record(self) -> dict[str, object]:
        """Return the spec for a hand-over, with the launcher resolved at birth."""
        return {
            "name": self.name,
            "request": self.request.to_dict(),
            "command": self.launcher.command,
            "cwd": self.launcher.project or self.launcher.cwd,
            "hosts": list(self.launcher.hosts),
        }

    @classmethod
    def from_record(cls, fields: RecordFields) -> Self:
        """Take back the spec a hand-over record holds."""
        request = NewRequest.from_dict(fields.child("request").plain())
        hosts = fields.plain().get("hosts")
        launcher = Launcher(
            request.launcher,
            fields.text("command"),
            fields.text("cwd"),
            tuple(map(str, cast("list[object]", hosts))),
        )
        return cls(fields.text("name"), request, launcher)

    @property
    def cols(self) -> int:
        return self.request.cols

    @property
    def rows(self) -> int:
        return self.request.rows

    @property
    def shell_environment(self) -> dict[str, str]:
        """Return the variables that tell this session's shell which one it is."""
        return {self.SESSION_ENVIRONMENT: self.name}

    def identity(self) -> dict[str, object]:
        """Return the fields that name this session in a listing."""
        return {
            "session": self.name,
            "launcher": self.request.launcher,
        }
