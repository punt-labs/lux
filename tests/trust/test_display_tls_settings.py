"""Display TLS uses explicit or saved settings and never binds a public address."""

from __future__ import annotations

import argparse
import ssl
from ipaddress import IPv4Address
from pathlib import Path
from typing import Literal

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


def _parse(
    *argv: str, role: Literal["hub", "display"] | None = None
) -> DisplayTlsSettings | None:
    parser = argparse.ArgumentParser()
    DisplayTlsSettings.add_arguments(parser)
    return DisplayTlsSettings.from_args(parser.parse_args(list(argv)), role=role)


def _flags(**changes: str) -> list[str]:
    values = {"host": "127.0.0.1", "port": "8431", "ca": "a", "cert": "c", "key": "k"}
    values.update(changes)
    return [f"--display-tls-{name}={value}" for name, value in values.items() if value]


@pytest.fixture
def trust_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("HOST", "PORT", "CA", "CERT", "KEY"):
        monkeypatch.delenv(f"LUX_DISPLAY_TLS_{name}", raising=False)
    monkeypatch.setenv("LUX_TRUST_DIR", str(tmp_path))
    return tmp_path


@pytest.mark.parametrize(
    ("role", "purpose"),
    [("hub", ssl.Purpose.SERVER_AUTH), ("display", ssl.Purpose.CLIENT_AUTH)],
)
def test_saved_loopback_uses_the_daemon_credentials(
    trust_dir: Path, role: Literal["hub", "display"], purpose: ssl.Purpose
) -> None:
    (trust_dir / "loopback.json").write_text('{"host":"127.0.0.1","port":18443}')
    material = MtlsMaterial(trust_dir)
    (trust_dir / "ca.pem").write_bytes(material.ca.trust_anchor().bundle_pem())
    cert, key = material.write_pair(*material.issue("localhost"))
    cert.rename(trust_dir / f"{role}.pem")
    key.rename(trust_dir / f"{role}.key")

    settings = _parse(role=role)

    assert settings is not None
    assert settings.host == "127.0.0.1"
    assert settings.port == 18443
    assert settings.context(purpose).verify_mode == ssl.CERT_REQUIRED


def test_explicit_flags_win_over_saved_loopback(trust_dir: Path) -> None:
    (trust_dir / "loopback.json").write_text("not JSON")
    settings = _parse(*_flags(host="10.89.1.2"), role="hub")
    assert settings is not None
    assert settings.host == "10.89.1.2"
    assert settings.port == 8431
    with pytest.raises(ValueError, match="requires host"):
        _parse("--display-tls-host=10.89.1.2", role="hub")


def test_missing_saved_loopback_leaves_tls_disabled(trust_dir: Path) -> None:
    assert not (trust_dir / "loopback.json").exists()
    assert _parse(role="hub") is None


@pytest.mark.parametrize("role", ["hub", "display"])
def test_saved_remote_is_used_without_loopback(
    trust_dir: Path, role: Literal["hub", "display"]
) -> None:
    assert DisplayTlsSettings.remote_display_settings() is None
    (trust_dir / "display.json").write_text('{"host":"100.64.1.2","port":19443}')
    settings = _parse(role=role)
    assert settings is not None
    assert (settings.host, settings.port) == ("100.64.1.2", 19443)


def test_loopback_precedes_remote_but_display_can_load_both(trust_dir: Path) -> None:
    (trust_dir / "loopback.json").write_text('{"host":"127.0.0.1","port":18443}')
    (trust_dir / "display.json").write_text('{"host":"10.1.2.3","port":19443}')
    for settings in (_parse(role="hub"), _parse(role="display")):
        assert settings is not None
        assert (settings.host, settings.port) == ("127.0.0.1", 18443)
    remote = DisplayTlsSettings.remote_display_settings()
    assert remote is not None
    assert (remote.host, remote.port) == ("10.1.2.3", 19443)


def test_malformed_remote_settings_are_rejected(trust_dir: Path) -> None:
    (trust_dir / "display.json").write_text('{"host":"10.1.2.3","port":true}')
    with pytest.raises(ValueError, match=r"display\.json: port must be an integer"):
        DisplayTlsSettings.remote_display_settings()


def test_saved_loopback_is_ignored_without_a_daemon_role(trust_dir: Path) -> None:
    (trust_dir / "loopback.json").write_text('{"host":"127.0.0.1","port":18443}')
    assert _parse() is None


@pytest.mark.parametrize("env_dir", [None, ""])
def test_saved_loopback_defaults_to_the_home_directory(
    trust_dir: Path, monkeypatch: pytest.MonkeyPatch, env_dir: str | None
) -> None:
    monkeypatch.setattr(Path, "home", lambda: trust_dir)
    if env_dir is None:
        monkeypatch.delenv("LUX_TRUST_DIR")
    else:
        monkeypatch.setenv("LUX_TRUST_DIR", env_dir)
    directory = trust_dir / ".punt-labs" / "lux" / "direct"
    directory.mkdir(parents=True)
    (directory / "loopback.json").write_text('{"host":"127.0.0.1","port":18443}')

    settings = _parse(role="hub")

    assert settings is not None
    assert settings.port == 18443


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ("{", "invalid JSON"),
        ("[]", "expected a JSON object"),
        ('{"port":18443}', "host"),
        ('{"host":"","port":18443}', "host"),
        ('{"host":1,"port":18443}', "host"),
        ('{"host":"127.0.0.1"}', "port"),
        ('{"host":"127.0.0.1","port":true}', "port"),
        ('{"host":"127.0.0.1","port":"18443"}', "port"),
        ('{"host":"127.0.0.1","port":0}', "port"),
        ('{"host":"127.0.0.1","port":65536}', "port"),
    ],
)
def test_invalid_saved_loopback_is_not_silently_ignored(
    trust_dir: Path, data: str, message: str
) -> None:
    (trust_dir / "loopback.json").write_text(data)
    with pytest.raises(ValueError, match=rf"loopback\.json.*{message}"):
        _parse(role="hub")


@pytest.mark.parametrize("name", ["host", "port", "ca", "cert", "key"])
def test_a_missing_setting_is_named(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    for unset in ("HOST", "PORT", "CA", "CERT", "KEY"):
        monkeypatch.delenv(f"LUX_DISPLAY_TLS_{unset}", raising=False)
    with pytest.raises(ValueError) as refusal:
        _parse(*_flags(**{name: ""}))
    message = str(refusal.value)
    assert message.endswith(
        f"missing --display-tls-{name} (env: LUX_DISPLAY_TLS_{name.upper()})"
    )


@pytest.mark.parametrize("port", ["abc", "0", "70000"])
def test_a_bad_port_is_named_with_its_value(port: str) -> None:
    with pytest.raises(ValueError, match=f"--display-tls-port '{port}'"):
        _parse(*_flags(port=port))


@pytest.mark.parametrize("name", ["ca", "cert", "key"])
@pytest.mark.parametrize("state", ["absent", "junk"])
def test_an_unusable_credential_file_is_named_without_its_contents(
    tmp_path: Path, name: str, state: str
) -> None:
    material = MtlsMaterial(tmp_path)
    anchor = tmp_path / "ca.pem"
    anchor.write_bytes(material.ca.trust_anchor().bundle_pem())
    cert, key = material.write_pair(*material.issue("localhost"))
    paths = {"ca": anchor, "cert": cert, "key": key}
    bad = tmp_path / f"bad-{name}.pem"
    if state == "junk":
        bad.write_text("SECRET-BYTES")
        bad.chmod(0o600)
    paths[name] = bad
    settings = DisplayTlsSettings("localhost", 8431, **paths)
    with pytest.raises(ValueError) as refusal:
        settings.context(ssl.Purpose.CLIENT_AUTH)
    message = str(refusal.value)
    assert f"--display-tls-{name} {bad}" in message
    assert "SECRET" not in message


def test_an_unresolvable_host_is_named() -> None:
    settings = DisplayTlsSettings(
        "no-such-host.invalid", 8431, ca=Path("a"), cert=Path("c"), key=Path("k")
    )
    with pytest.raises(ValueError, match=r"--display-tls-host 'no-such-host\.invalid'"):
        settings.bind_address()


def test_a_public_address_is_named() -> None:
    settings = DisplayTlsSettings(
        "8.8.8.8", 8431, ca=Path("a"), cert=Path("c"), key=Path("k")
    )
    with pytest.raises(ValueError, match=r"--display-tls-host '8\.8\.8\.8'"):
        settings.bind_address()
