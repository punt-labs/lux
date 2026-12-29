"""Direct Display TLS is opt-in and never binds a public address."""

from __future__ import annotations

import argparse
from ipaddress import IPv4Address
from pathlib import Path

import pytest

from punt_lux.trust.display_tls_settings import DisplayTlsSettings


def test_configuration_is_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HOST", "PORT", "CA", "CERT", "KEY"):
        monkeypatch.delenv(f"LUX_DISPLAY_TLS_{name}", raising=False)
    parser = argparse.ArgumentParser()
    DisplayTlsSettings.add_arguments(parser)
    assert DisplayTlsSettings.from_args(parser.parse_args([])) is None
    with pytest.raises(ValueError, match="requires host"):
        DisplayTlsSettings.from_args(parser.parse_args(["--display-tls-host", "::1"]))


def test_flags_override_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in (
        ("HOST", "::1"),
        ("PORT", "8431"),
        ("CA", "ca.pem"),
        ("CERT", "cert.pem"),
        ("KEY", "key.pem"),
    ):
        monkeypatch.setenv(f"LUX_DISPLAY_TLS_{name}", value)
    parser = argparse.ArgumentParser()
    DisplayTlsSettings.add_arguments(parser)
    settings = DisplayTlsSettings.from_args(
        parser.parse_args(["--display-tls-host", "127.0.0.1"])
    )
    assert settings is not None
    assert settings.host == "127.0.0.1"
    assert settings.port == 8431


@pytest.mark.parametrize(
    "host", ["127.0.0.1", "::1", "10.89.1.2", "100.64.1.2", "fd00::1"]
)
def test_bind_resolves_to_a_private_address(host: str) -> None:
    settings = DisplayTlsSettings(
        host, 8431, ca=Path("ca"), cert=Path("cert"), key=Path("key")
    )
    assert settings.bind_address() == host


@pytest.mark.parametrize(
    "host", [str(IPv4Address(0)), "::", "8.8.8.8", "2001:4860:4860::8888"]
)
def test_public_or_wildcard_bind_is_refused(host: str) -> None:
    settings = DisplayTlsSettings(
        host, 8431, ca=Path("ca"), cert=Path("cert"), key=Path("key")
    )
    with pytest.raises(ValueError, match="requires a private or loopback address"):
        settings.bind_address()
