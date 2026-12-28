"""A machine for the installer tests: a temporary HOME and a PATH of stubs."""

from __future__ import annotations

import io
import subprocess
from email.message import Message
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Self, cast, final
from urllib.error import URLError
from urllib.request import OpenerDirector
from urllib.response import addinfourl

from typer.testing import CliRunner, Result

from punt_lux.cli.__main__ import app
from punt_lux.installation import proxy_release
from punt_lux.service.doctor_checks import EnvironmentChecks

if TYPE_CHECKING:
    import pytest

WAKE_OFF = "Wake is off"
LINE = "Wake is off: a click will not wake Claude Code because "
RELEASE = (
    '#!/bin/sh\necho ran >> "$HOME/ran"\n[ "$1" = version ] && echo mcp-proxy 0.7.0\n'
)


@final
class Machine:
    """A temporary HOME and a PATH of stubs."""

    _home: Path
    _bin: Path
    _asked: list[str]
    __slots__ = ("_asked", "_bin", "_home")

    def __new__(cls, root: Path, monkeypatch: pytest.MonkeyPatch) -> Self:
        self = super().__new__(cls)
        self._home = root / "home"
        self._bin = root / "stubs"
        self._asked = []
        self._home.mkdir()
        self._bin.mkdir()
        monkeypatch.setenv("HOME", str(self._home))
        monkeypatch.setenv("PATH", f"{self._bin}:{self.local_bin}")
        for name in ("LUX_PLUGINS", "LUX_NO_PLUGIN"):
            monkeypatch.delenv(name, raising=False)
        self._stub_claude()
        return self

    @property
    def stubs(self) -> Path:
        return self._bin

    @property
    def local_bin(self) -> Path:
        return self._home / ".local/bin"

    @property
    def proxy(self) -> Path:
        return self.local_bin / "mcp-proxy"

    @property
    def asked(self) -> list[str]:
        return self._asked

    @property
    def ran(self) -> bool:
        return (self._home / "ran").exists()

    @property
    def brewed(self) -> bool:
        return (self._home / "brewed").exists()

    def stub(self, name: str, body: str, folder: Path | None = None) -> Path:
        path = (folder or self._bin) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)
        return path

    def _stub_claude(self) -> None:
        entry = (
            '[{"id":"lux@punt-labs","scope":"user","enabled":true,'
            f'"version":"{version("punt-lux")}"}}]'
        )
        listed = self._home / "plugins.json"
        listed.write_text("[]")
        self.stub(
            "claude",
            f'case "$*" in\n'
            f'"plugin list --json") /bin/cat "{listed}" ;;\n'
            '"plugin marketplace list --json") echo \'[{"name":"punt-labs"}]\' ;;\n'
            f"\"plugin install lux@punt-labs --scope user\") echo '{entry}' "
            f'> "{listed}" ;;\n'
            "esac",
        )

    def serve(self, monkeypatch: pytest.MonkeyPatch, body: str) -> None:
        """Answer every download with *body*."""
        asked = self._asked

        def _open(_opener: object, url: str, **_: object) -> addinfourl:
            asked.append(url)
            return addinfourl(io.BytesIO(body.encode()), Message(), url)

        monkeypatch.setattr(OpenerDirector, "open", _open)

    def fail(self, monkeypatch: pytest.MonkeyPatch, error: Exception) -> None:
        """Fail every download with *error*."""
        asked = self._asked

        def _open(_opener: object, url: str, **_: object) -> addinfourl:
            asked.append(url)
            raise error

        monkeypatch.setattr(OpenerDirector, "open", _open)

    def offline(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.fail(monkeypatch, URLError("no network"))

    def pin(self, monkeypatch: pytest.MonkeyPatch, body: str) -> None:
        """Pin *body* as the release for this platform."""
        digest = sha256(body.encode()).hexdigest()
        for key in list(proxy_release.DIGESTS):
            monkeypatch.setitem(proxy_release.DIGESTS, key, digest)

    def expire(self, monkeypatch: pytest.MonkeyPatch, program: str) -> list[float]:
        """Time out every run of a program ending in *program*; return the bounds."""
        real = subprocess.run
        waited: list[float] = []

        def _run(command: list[str], **kwargs: object) -> object:
            if command[0].endswith(program):
                waited.append(cast("float", kwargs["timeout"]))
                raise subprocess.TimeoutExpired(command, waited[-1])
            return real(command, **kwargs)  # type: ignore[call-overload]

        monkeypatch.setattr(subprocess, "run", _run)
        return waited

    def install(self, *args: str) -> Result:
        result = CliRunner().invoke(app, ["install", "--non-interactive", *args])
        print(result.output)  # the text a person reads
        return result

    def doctor(self) -> tuple[str, str]:
        """Return the mark and words of doctor's first wake line."""
        lines: list[tuple[str, str]] = []

        def _report(symbol: str, message: str, *, required: bool = True) -> None:
            assert not required
            lines.append((symbol, message))

        EnvironmentChecks(_report, "lux@punt-labs").wake()
        return lines[0]
