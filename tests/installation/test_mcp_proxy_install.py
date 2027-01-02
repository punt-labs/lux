"""``lux install`` adds mcp-proxy, which a click needs to wake Claude Code.

Each test runs the CLI with a temporary HOME and a PATH holding only stub
programs, and with the one network door replaced, so nothing here can reach the
machine's Homebrew, Claude Code or the internet.
"""

from __future__ import annotations

import io
import platform
from email.message import Message
from urllib.request import HTTPHandler, HTTPSHandler, OpenerDirector, Request
from urllib.response import addinfourl

import pytest
from typer.testing import CliRunner

from punt_lux.cli.__main__ import app
from punt_lux.installation import proxy_release
from tests.installation.machine import RELEASE, WAKE_OFF, Machine

_REAL_OPEN = OpenerDirector.open


def test_homebrew_adds_a_missing_mcp_proxy(machine: Machine) -> None:
    local = machine.local_bin
    machine.stub(
        "brew",
        f'[ "$*" = "install punt-labs/tap/mcp-proxy" ] || exit 1\n'
        '[ "$HOMEBREW_NO_INSTALL_UPGRADE" = 1 ] || exit 1\n'
        f'/bin/mkdir -p "{local}"\n'
        f"printf '#!/bin/sh\\necho mcp-proxy 0.7.0\\n' > \"{local}/mcp-proxy\"\n"
        f'/bin/chmod 755 "{local}/mcp-proxy"',
    )

    result = machine.install("--plugins", "claude")

    assert result.exit_code == 0, result.output
    assert machine.proxy.is_file()
    assert WAKE_OFF not in result.output


def test_the_pinned_release_is_downloaded_when_there_is_no_homebrew(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    machine.serve(monkeypatch, RELEASE)
    machine.pin(monkeypatch, RELEASE)

    result = machine.install("--plugins", "claude")

    assert result.exit_code == 0, result.output
    assert machine.proxy.read_text() == RELEASE
    assert machine.proxy.stat().st_mode & 0o777 == 0o755
    assert WAKE_OFF not in result.output
    system = platform.system().lower()
    assert len(machine.asked) == 1
    assert machine.asked[0].startswith(
        "https://github.com/punt-labs/mcp-proxy/releases/download/v0.7.0/"
        f"mcp-proxy-{system}-"
    )
    assert [p.name for p in machine.local_bin.iterdir()] == ["mcp-proxy"]


def test_a_wrong_checksum_is_discarded_and_never_run(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    machine.serve(monkeypatch, RELEASE)  # the real pins do not match it

    result = machine.install("--plugins", "claude")

    assert result.exit_code == 0, result.output
    assert not machine.ran
    assert not machine.proxy.exists()
    assert "the mcp-proxy download failed its checksum" in result.output
    assert "Run `lux install`" in result.output


def test_a_release_of_another_version_is_not_installed(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = "#!/bin/sh\necho 'mcp-proxy 9.9.9'\n"
    machine.serve(monkeypatch, other)
    machine.pin(monkeypatch, other)

    result = machine.install("--plugins", "claude")

    assert result.exit_code == 0, result.output
    assert not machine.proxy.exists()
    assert "the downloaded mcp-proxy is not version 0.7.0" in result.output


def test_an_oversized_download_is_refused(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(proxy_release, "MAX_BYTES", 8)
    machine.serve(monkeypatch, RELEASE)
    machine.pin(monkeypatch, RELEASE)

    result = machine.install("--plugins", "claude")

    assert result.exit_code == 0, result.output
    assert not machine.proxy.exists()
    assert not machine.ran
    assert "the mcp-proxy download is too large" in result.output


def test_no_network_still_installs_lux_and_a_later_install_retries(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = machine.install("--plugins", "claude")

    assert result.exit_code == 0, result.output
    assert "plugins: claude" in result.output
    assert "mcp-proxy could not be downloaded" in result.output

    machine.serve(monkeypatch, RELEASE)
    machine.pin(monkeypatch, RELEASE)
    assert WAKE_OFF not in machine.install("--plugins", "claude").output
    assert machine.proxy.is_file()


def test_a_failing_homebrew_names_its_own_command(machine: Machine) -> None:
    machine.stub("brew", "exit 1")

    result = machine.install("--plugins", "claude")

    assert result.exit_code == 0, result.output
    assert "Run `brew install punt-labs/tap/mcp-proxy`" in result.output
    assert machine.asked == []


@pytest.mark.parametrize(
    ("said", "warned"),
    [
        ("mcp-proxy 0.7.0", False),
        ("mcp-proxy dev", False),
        ("mcp-proxy 1.0.2", False),
        ("mcp-proxy 0.6.0", True),
        ("something else", True),
    ],
)
def test_an_mcp_proxy_on_path_is_never_replaced(
    machine: Machine, said: str, warned: bool
) -> None:
    machine.stub("brew", 'echo "$*" >> "$HOME/brewed"')
    found = machine.stub("mcp-proxy", f'[ "$1" = version ] && echo "{said}"')
    before = found.read_bytes(), found.stat().st_mtime_ns

    result = machine.install("--plugins", "claude")

    assert result.exit_code == 0, result.output
    assert (found.read_bytes(), found.stat().st_mtime_ns) == before
    assert not machine.proxy.exists()
    assert machine.asked == []
    assert not machine.brewed
    assert (WAKE_OFF in result.output) is warned


def test_a_file_already_at_the_target_is_not_overwritten(machine: Machine) -> None:
    machine.local_bin.mkdir(parents=True)
    machine.proxy.write_text("mine")

    result = machine.install("--plugins", "claude")

    assert result.exit_code == 0, result.output
    assert machine.proxy.read_text() == "mine"
    assert machine.asked == []
    assert WAKE_OFF in result.output


def test_a_folder_off_path_is_named(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(machine.stubs))
    machine.serve(monkeypatch, RELEASE)
    machine.pin(monkeypatch, RELEASE)

    result = machine.install("--plugins", "claude")

    assert result.exit_code == 0, result.output
    assert machine.proxy.is_file()
    assert f"add {machine.local_bin} to PATH" in result.output

    again = machine.install("--plugins", "claude")
    assert f"add {machine.local_bin} to PATH" in again.output
    assert len(machine.asked) == 1


@pytest.mark.parametrize(
    "args", [("--plugins", "none"), ("--plugins", "claude", "--dry-run")]
)
def test_nothing_is_added_without_claude_or_in_a_dry_run(
    machine: Machine, args: tuple[str, ...]
) -> None:
    machine.stub("brew", 'echo "$*" >> "$HOME/brewed"')

    result = machine.install(*args)

    assert result.exit_code == 0, result.output
    assert not machine.brewed
    assert not machine.local_bin.exists()
    assert WAKE_OFF not in result.output


def test_removing_lux_leaves_mcp_proxy(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    machine.serve(monkeypatch, RELEASE)
    machine.pin(monkeypatch, RELEASE)
    machine.install("--plugins", "claude")
    machine.stub("claude", "echo '[]'")

    result = CliRunner().invoke(app, ["uninstall", "--plugins", "claude"])

    assert result.exit_code == 0, result.output
    assert machine.proxy.is_file()


def test_a_redirect_off_https_is_not_followed(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    plain: list[str] = []

    def _redirect(_handler: object, request: Request) -> addinfourl:
        headers = Message()
        headers["Location"] = "http://example.invalid/mcp-proxy"
        moved = addinfourl(io.BytesIO(b""), headers, request.full_url, 302)
        moved.msg = "Found"  # type: ignore[attr-defined]
        return moved

    def _plain(_handler: object, request: Request) -> None:
        plain.append(request.full_url)

    monkeypatch.setattr(OpenerDirector, "open", _REAL_OPEN)
    monkeypatch.setattr(HTTPSHandler, "https_open", _redirect)
    monkeypatch.setattr(HTTPHandler, "http_open", _plain)

    result = machine.install("--plugins", "claude")

    assert result.exit_code == 0, result.output
    assert plain == []
    assert WAKE_OFF in result.output
    assert "example.invalid" not in result.output
    assert not machine.proxy.exists()
