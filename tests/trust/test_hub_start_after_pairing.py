"""A Hub on the Display's own machine starts after pairing, without enrolling."""

from __future__ import annotations

import argparse
import logging
import sys
from contextlib import nullcontext
from pathlib import Path
from typing import Self, final

import pytest

from punt_lux.hub import hub_command
from punt_lux.hub.cross_host_link import CrossHostEndpoint
from punt_lux.trust.display_tls_settings import DisplayTlsSettings
from tests.display._mtls_harness import MtlsMaterial


@final
class _ServeRecorder:
    """Record what the command line asked the Hub to serve."""

    __slots__ = ("_served",)
    _served: list[CrossHostEndpoint | None]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._served = []
        return self

    def __call__(
        self, *, host: str, port: int, remote_display: CrossHostEndpoint | None
    ) -> None:
        self._served.append(remote_display)

    @property
    def served(self) -> list[CrossHostEndpoint | None]:
        return self._served


@final
class _TrustFolder:
    """A trust folder filled with the files one enrollment step writes."""

    __slots__ = ("_material", "_path")
    _path: Path
    _material: MtlsMaterial

    def __new__(cls, path: Path) -> Self:
        self = super().__new__(cls)
        self._path = path
        self._material = MtlsMaterial(path)
        (path / "ca.pem").write_bytes(self._material.ca.trust_anchor().bundle_pem())
        (path / "display.json").write_text('{"host":"10.1.2.3","port":19443}')
        return self

    def enroll(self, role: str) -> None:
        cert, key = self._material.write_pair(*self._material.issue("localhost"))
        cert.rename(self._path / f"{role}.pem")
        key.rename(self._path / f"{role}.key")


def _no_diagnostics(source: str, name: str) -> nullcontext[None]:
    return nullcontext()


def _keep_title(title: str) -> None:
    """Leave the test runner's process title alone."""


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _TrustFolder:
    for name in ("HOST", "PORT", "CA", "CERT", "KEY"):
        monkeypatch.delenv(f"LUX_DISPLAY_TLS_{name}", raising=False)
    monkeypatch.setenv("LUX_TRUST_DIR", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["luxd-hub"])
    monkeypatch.setattr(hub_command, "process_diagnostics", _no_diagnostics)
    monkeypatch.setattr(hub_command, "set_process_title", _keep_title)
    return _TrustFolder(tmp_path)


def _run() -> list[CrossHostEndpoint | None]:
    serve = _ServeRecorder()
    hub_command.run_hub_command(serve)
    return serve.served


def _refusal(capsys: pytest.CaptureFixture[str]) -> str:
    with pytest.raises(SystemExit) as stopped:
        _run()
    assert stopped.value.code == 2
    return capsys.readouterr().err


def test_the_display_machine_hub_starts_on_the_local_socket(
    folder: _TrustFolder,
) -> None:
    folder.enroll("display")

    assert _run() == [None]


def test_a_joined_hub_missing_its_key_is_refused(
    folder: _TrustFolder, capsys: pytest.CaptureFixture[str]
) -> None:
    assert "hub.key" in _refusal(capsys)


def test_a_loopback_enrolled_hub_missing_its_key_is_refused(
    folder: _TrustFolder, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder.enroll("display")
    (tmp_path / "loopback.json").write_text('{"host":"127.0.0.1","port":18443}')

    assert "hub.key" in _refusal(capsys)


def test_the_display_still_listens_where_it_was_paired(folder: _TrustFolder) -> None:
    folder.enroll("display")
    parser = argparse.ArgumentParser()
    DisplayTlsSettings.add_arguments(parser)

    settings = DisplayTlsSettings.from_args(parser.parse_args([]), role="display")

    assert settings is not None
    assert (settings.host, settings.port) == ("10.1.2.3", 19443)


def test_an_enrolled_hub_dials_the_display(folder: _TrustFolder) -> None:
    folder.enroll("display")
    folder.enroll("hub")

    (endpoint,) = _run()

    assert endpoint is not None


def test_an_enrolled_hub_missing_its_certificate_is_refused(
    folder: _TrustFolder, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder.enroll("display")
    folder.enroll("hub")
    (tmp_path / "hub.pem").rename(tmp_path / "set-aside.pem")

    assert "hub.pem" in _refusal(capsys)


def test_a_dangling_hub_key_still_counts_as_enrolled(
    folder: _TrustFolder, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder.enroll("display")
    (tmp_path / "hub.key").symlink_to(tmp_path / "gone.key")

    assert "hub.key" in _refusal(capsys)


def test_malformed_display_settings_are_still_reported(
    folder: _TrustFolder, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder.enroll("display")
    (tmp_path / "display.json").write_text("{")

    assert "display.json: invalid JSON" in _refusal(capsys)


@pytest.mark.parametrize("denied", ["display.key", "hub.key"])
def test_a_key_that_cannot_be_checked_is_reported_not_read_as_absent(
    folder: _TrustFolder,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    denied: str,
) -> None:
    folder.enroll("display")
    lstat = Path.lstat

    def refusing(path: Path) -> object:
        if path.name == denied:
            raise PermissionError(13, "Permission denied", str(path))
        return lstat(path)

    monkeypatch.setattr(Path, "lstat", refusing)

    message = _refusal(capsys)

    assert "Permission denied" in message
    assert denied in message


def _connection_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == hub_command.__name__ and record.levelno == logging.INFO
    ]


def test_the_log_names_the_local_socket(
    folder: _TrustFolder, caplog: pytest.LogCaptureFixture
) -> None:
    folder.enroll("display")
    caplog.set_level(logging.INFO)

    _run()

    assert _connection_lines(caplog) == [
        "connecting to the display over the local socket"
    ]


def test_the_log_names_the_display_dialed_over_tls(
    folder: _TrustFolder, caplog: pytest.LogCaptureFixture
) -> None:
    folder.enroll("hub")
    caplog.set_level(logging.INFO)

    _run()

    assert _connection_lines(caplog) == [
        "connecting to the display at 10.1.2.3:19443 over TLS"
    ]
