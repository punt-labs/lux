"""What a user is told when mcp-proxy cannot wake Claude Code, word for word."""

from __future__ import annotations

import errno
import socket
from email.message import Message
from urllib.error import HTTPError, URLError
from urllib.request import HTTPSHandler, OpenerDirector, Request

import pytest

from tests.installation.machine import LINE, RELEASE, Machine

_REAL_OPEN = OpenerDirector.open
_BREW_RUN = "Run `brew install punt-labs/tap/mcp-proxy`."
_NOTICE = "Installing mcp-proxy, so a click can wake Claude Code..."


@pytest.mark.parametrize(
    ("error", "why"),
    [
        (
            URLError(socket.gaierror(-3, "Temporary failure in name resolution")),
            "mcp-proxy could not be downloaded (Temporary failure in name resolution)",
        ),
        (
            URLError(OSError("Tunnel connection failed: 407 hush")),
            "mcp-proxy could not be downloaded",
        ),
        (
            HTTPError("https://hush.invalid", 503, "hush", Message(), None),
            "mcp-proxy could not be downloaded (HTTP status 503)",
        ),
        (
            URLError(ConnectionRefusedError(errno.ECONNREFUSED, "hush")),
            "mcp-proxy could not be downloaded (Connection refused)",
        ),
        (URLError(TimeoutError("hush")), "the mcp-proxy download took too long"),
        (ValueError("hush"), "mcp-proxy could not be downloaded"),
    ],
)
def test_a_failed_download_is_described_without_outside_text(
    machine: Machine,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    why: str,
) -> None:
    machine.fail(monkeypatch, error)

    result = machine.install("--plugins", "claude")

    assert result.exit_code == 0, result.output
    assert f"{LINE}{why}. Run `lux install` to try again.\n" in result.output
    assert "hush" not in result.output


def test_a_mistyped_proxy_never_shows_its_password(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _never(_handler: object, _request: Request) -> None:
        raise AssertionError("the test reached the network")

    for name in ("HTTPS_PROXY", "no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("https_proxy", "http:/bob:secret@proxy:8080")
    monkeypatch.setattr(OpenerDirector, "open", _REAL_OPEN)
    monkeypatch.setattr(HTTPSHandler, "https_open", _never)

    result = machine.install("--plugins", "claude")

    assert result.exit_code == 0, result.output
    assert f"{LINE}mcp-proxy could not be downloaded." in result.output
    assert "secret" not in result.output


def test_a_slow_homebrew_is_said_plainly(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    brew = machine.stub("brew", "exit 0")
    machine.expire(monkeypatch, str(brew))

    result = machine.install("--plugins", "claude")

    line = f"{LINE}Homebrew took too long to install mcp-proxy. {_BREW_RUN}"
    assert line in result.output
    assert str(brew) not in result.output


def test_a_failing_homebrew_does_not_paste_what_it_said(machine: Machine) -> None:
    machine.stub("brew", "echo hush >&2; exit 1")

    result = machine.install("--plugins", "claude")

    assert f"{LINE}Homebrew could not install mcp-proxy. {_BREW_RUN}" in result.output
    assert "hush" not in result.output


def test_an_unlinked_homebrew_copy_is_linked_not_reinstalled(
    machine: Machine,
) -> None:
    machine.stub("brew", "exit 0")

    result = machine.install("--plugins", "claude")

    assert (
        f"{LINE}Homebrew has installed mcp-proxy but it is not on PATH. "
        "Run `brew link mcp-proxy`."
    ) in result.output


def test_a_folder_that_cannot_be_written_is_named(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    machine.serve(monkeypatch, RELEASE)
    machine.pin(monkeypatch, RELEASE)
    machine.local_bin.mkdir(parents=True)
    machine.local_bin.chmod(0o500)

    result = machine.install("--plugins", "claude")
    machine.local_bin.chmod(0o700)

    assert result.exit_code == 0, result.output
    assert (
        f"{LINE}Lux may not write to {machine.local_bin}. "
        f"Make {machine.local_bin} writable, then run `lux install`."
    ) in result.output


@pytest.mark.parametrize(
    ("body", "why"),
    [
        ("#!/nowhere/sh\n", "could not be run (No such file or directory)"),
        ("#!/bin/sh\nexit 0\n", "is not version 0.7.0"),
    ],
)
def test_a_download_that_cannot_answer_says_which(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, body: str, why: str
) -> None:
    machine.serve(monkeypatch, body)
    machine.pin(monkeypatch, body)

    result = machine.install("--plugins", "claude")

    assert f"{LINE}the downloaded mcp-proxy {why}." in result.output
    assert not machine.proxy.exists()


def test_a_version_check_that_times_out_is_not_called_the_wrong_version(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = machine.stub("mcp-proxy", "exit 0")
    waited = machine.expire(monkeypatch, str(found))

    result = machine.install("--plugins", "claude")

    line = f"{LINE}{found} did not answer a version check within 5 seconds."
    assert line in result.output
    assert waited == [5]


def test_a_fresh_download_is_given_longer_to_first_run(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    machine.serve(monkeypatch, RELEASE)
    machine.pin(monkeypatch, RELEASE)
    waited = machine.expire(monkeypatch, "mcp-proxy")

    result = machine.install("--plugins", "claude")

    why = "the downloaded mcp-proxy did not answer a version check within 60 seconds"
    assert f"{LINE}{why}." in result.output
    assert waited == [60]


def test_a_namesake_is_left_and_named(machine: Machine) -> None:
    machine.stub("brew", 'echo "$*" >> "$HOME/brewed"')
    found = machine.stub("mcp-proxy", '[ "$1" = --version ] && echo mcp-proxy 1.0.0')

    result = machine.install("--plugins", "claude")

    assert result.exit_code == 0, result.output
    assert (
        f"{LINE}the program at {found} is not Punt Labs' mcp-proxy, or is too old. "
        "Update it to 0.7.0 or later, or take it off PATH, then run `lux install`."
    ) in result.output
    assert not machine.brewed


def test_working_is_said_on_stderr_before_a_slow_step_only(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    machine.serve(monkeypatch, RELEASE)
    machine.pin(monkeypatch, RELEASE)

    first = machine.install("--plugins", "claude")
    again = machine.install("--plugins", "claude")

    assert _NOTICE in first.stderr
    assert _NOTICE not in first.stdout
    assert _NOTICE not in again.output


def test_doctor_says_a_missing_mcp_proxy_is_missing(machine: Machine) -> None:
    mark, words = machine.doctor()

    assert mark != "✓"
    assert words == f"{LINE}mcp-proxy is not installed. Run `lux install` to add it."
    assert machine.asked == []
    assert not machine.local_bin.exists()


def test_doctor_passes_our_mcp_proxy(machine: Machine) -> None:
    found = machine.stub("mcp-proxy", "echo mcp-proxy 0.7.0")

    assert machine.doctor() == ("✓", f"mcp-proxy: {found}")


@pytest.mark.parametrize("state", ["namesake", "off_path", "blocked"])
def test_doctor_says_what_install_says(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    if state == "namesake":
        machine.stub("mcp-proxy", "echo other 3.0")
    elif state == "off_path":
        monkeypatch.setenv("PATH", str(machine.stubs))
        machine.stub("mcp-proxy", "echo mcp-proxy 0.7.0", machine.local_bin)
    else:
        machine.local_bin.mkdir(parents=True)
        machine.proxy.write_text("mine")

    mark, words = machine.doctor()

    assert mark != "✓"
    assert words in machine.install("--plugins", "claude").output
    assert machine.asked == []


def test_a_bad_program_off_path_is_moved_aside_not_taken_off_path(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(machine.stubs))
    found = machine.stub("mcp-proxy", "echo other 3.0", machine.local_bin)

    _, words = machine.doctor()

    assert words == (
        f"{LINE}the program at {found} is not Punt Labs' mcp-proxy, or is too old. "
        "Update it to 0.7.0 or later, or move it aside, then run `lux install`."
    )
