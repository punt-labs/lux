"""Direct Display TLS is opt-in and never binds a public address."""

from __future__ import annotations

import argparse
import ssl
from ipaddress import IPv4Address
from pathlib import Path

import pytest

from punt_lux.trust.display_tls_settings import DisplayTlsSettings
from tests.display._mtls_harness import MtlsMaterial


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


@pytest.mark.parametrize("mode", [0o640, 0o604, 0o620, 0o601])
def test_a_private_key_open_to_other_users_is_refused(
    tmp_path: Path, mode: int
) -> None:
    key = tmp_path / "the key.pem"
    key.write_text("SECRET-KEY-BYTES")
    key.chmod(mode)
    settings = DisplayTlsSettings(
        "127.0.0.1", 8431, ca=Path("ca"), cert=Path("cert"), key=key
    )
    with pytest.raises(ValueError, match="other users") as refusal:
        settings.context(ssl.Purpose.CLIENT_AUTH)
    assert f"chmod 600 '{key}'" in str(refusal.value)
    assert "SECRET" not in str(refusal.value)


@pytest.mark.parametrize("mode", [0o600, 0o400])
def test_a_private_key_only_its_owner_can_read_is_loaded(
    tmp_path: Path, mode: int
) -> None:
    material = MtlsMaterial(tmp_path)
    anchor = tmp_path / "ca.pem"
    anchor.write_bytes(material.ca.trust_anchor().bundle_pem())
    cert, key = material.write_pair(*material.issue("localhost"))
    key.chmod(mode)
    settings = DisplayTlsSettings("localhost", 8431, ca=anchor, cert=cert, key=key)
    assert settings.context(ssl.Purpose.CLIENT_AUTH).verify_mode == ssl.CERT_REQUIRED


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
