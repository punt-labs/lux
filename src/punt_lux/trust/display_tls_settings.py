"""Explicit endpoint and device credentials for the Hub-to-Display TLS link."""

from __future__ import annotations

import json
import os
import shlex
import socket
import ssl
from ipaddress import ip_address, ip_network
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Self, cast, final

from punt_lux.trust.trust_anchor import TrustAnchor

if TYPE_CHECKING:
    import argparse

__all__ = ["DisplayTlsSettings"]

_PRIVATE_NETWORKS = tuple(
    ip_network(network)
    for network in (
        "127.0.0.0/8",
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "100.64.0.0/10",
        "::1/128",
        "fc00::/7",
    )
)
_OPTIONS = (
    ("host", "Display host (private bind address on the Display)"),
    ("port", "Display TCP port"),
    ("ca", "Trusted CA bundle (PEM file)"),
    ("cert", "This device's certificate chain (PEM file)"),
    ("key", "This device's private key (PEM file)"),
)


@final
class _CredentialFiles:
    """The three PEM files a device proves itself with, and verifies peers by."""

    __slots__ = ("_ca", "_cert", "_key")
    _ca: Path
    _cert: Path
    _key: Path

    def __new__(cls, ca: Path, cert: Path, key: Path) -> Self:
        self = super().__new__(cls)
        self._ca = ca
        self._cert = cert
        self._key = key
        return self

    def context(self, purpose: ssl.Purpose) -> ssl.SSLContext:
        """Build the TLS context these files describe.

        Raises:
            ValueError: If users other than the owner have access to the key, or
                a file cannot be read or does not load. The message names the
                flag and the path, never the contents.
        """
        self._require_private_key()
        context = self._verifying(purpose)
        self._present(context)
        return context

    def _require_private_key(self) -> None:
        self._read("key", self._key)
        if self._key.stat().st_mode & 0o077:
            raise ValueError(
                f"private key {self._key} is open to other users; "
                f"run: chmod 600 {shlex.quote(str(self._key))}"
            )

    def _verifying(self, purpose: ssl.Purpose) -> ssl.SSLContext:
        anchor = self._read("ca", self._ca)
        try:
            return TrustAnchor((anchor,)).build_ssl_context(purpose)
        except (ssl.SSLError, ValueError) as exc:
            raise ValueError(
                f"--display-tls-ca {self._ca} is not a certificate bundle: {exc}"
            ) from exc

    def _present(self, context: ssl.SSLContext) -> None:
        self._read("cert", self._cert)
        try:
            context.load_cert_chain(self._cert, self._key)
        except (ssl.SSLError, ValueError) as exc:
            raise ValueError(
                f"cannot load --display-tls-cert {self._cert} "
                f"with --display-tls-key {self._key}: {exc}"
            ) from exc

    @staticmethod
    def _read(name: str, path: Path) -> bytes:
        try:
            return path.read_bytes()
        except OSError as exc:
            raise ValueError(
                f"cannot read --display-tls-{name} {path}: {exc.strerror}"
            ) from exc


@final
class DisplayTlsSettings:
    """A Display endpoint with all three credential paths present."""

    __slots__ = ("_credentials", "_host", "_port")
    _host: str
    _port: int
    _credentials: _CredentialFiles

    def __new__(cls, host: str, port: int, *, ca: Path, cert: Path, key: Path) -> Self:
        """Set the endpoint and credential paths, rejecting invalid endpoints."""
        if not host.strip():
            raise ValueError("--display-tls-host is empty")
        if not 1 <= port <= 65535:
            raise cls._bad_port(str(port))
        self = super().__new__(cls)
        self._host = host
        self._port = port
        self._credentials = _CredentialFiles(ca, cert, key)
        return self

    @staticmethod
    def add_arguments(parser: argparse.ArgumentParser) -> None:
        """Register the flags and their environment defaults."""
        for name, help_text in _OPTIONS:
            env = f"LUX_DISPLAY_TLS_{name.upper()}"
            parser.add_argument(
                f"--display-tls-{name}",
                default=os.environ.get(env),
                help=f"{help_text} (env: {env})",
            )

    @classmethod
    def from_args(
        cls, args: argparse.Namespace, *, role: Literal["hub", "display"] | None = None
    ) -> Self | None:
        """Read explicit settings first, then saved settings for the daemon role.

        Returns:
            The endpoint, or None if neither source is configured.

        Raises:
            ValueError: A supplied configuration is incomplete or invalid.
        """
        given = {name: getattr(args, f"display_tls_{name}") for name, _ in _OPTIONS}
        if all(value is None for value in given.values()):
            return None if role is None else cls._from_loopback(role)
        cls._require_all(given)
        try:
            port = int(given["port"])
        except ValueError as exc:
            raise cls._bad_port(given["port"]) from exc
        return cls(
            given["host"],
            port,
            ca=Path(given["ca"]),
            cert=Path(given["cert"]),
            key=Path(given["key"]),
        )

    @classmethod
    def _from_loopback(cls, role: Literal["hub", "display"]) -> Self | None:
        env_dir = os.environ.get("LUX_TRUST_DIR")
        directory = (
            Path(env_dir) if env_dir else Path.home() / ".punt-labs" / "lux" / "direct"
        )
        path = directory / "loopback.json"
        fields = cls._read_loopback(path)
        if fields is None:
            return None
        host, port = fields.get("host"), fields.get("port")
        if not isinstance(host, str) or not host.strip():
            raise ValueError(f"{path}: host must be a non-empty string")
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError(f"{path}: port must be an integer in 1-65535")
        return cls(
            host,
            port,
            ca=directory / "ca.pem",
            cert=directory / f"{role}.pem",
            key=directory / f"{role}.key",
        )

    @staticmethod
    def _read_loopback(path: Path) -> dict[str, object] | None:
        try:
            data: object = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError(
                f"{path}: invalid JSON; expected a UTF-8 JSON object"
            ) from exc
        if not isinstance(data, dict):
            raise ValueError(f"{path}: expected a JSON object")
        return cast("dict[str, object]", data)

    @staticmethod
    def _require_all(given: dict[str, str]) -> None:
        missing = ", ".join(
            f"--display-tls-{name} (env: LUX_DISPLAY_TLS_{name.upper()})"
            for name, value in given.items()
            if not value
        )
        if missing:
            raise ValueError(
                "Display TLS requires host, port, CA, certificate and key; "
                f"missing {missing}"
            )

    @property
    def host(self) -> str:
        """Return the configured host name for client certificate verification."""
        return self._host

    @property
    def port(self) -> int:
        """Return the configured TCP port."""
        return self._port

    def bind_address(self) -> str:
        """Resolve to a private numeric address, rejecting wildcard or public binds."""
        addresses = self._resolved_addresses()
        if not addresses or not all(map(self._is_private, addresses)):
            raise ValueError(
                f"--display-tls-host {self._host!r}: "
                "Display TLS requires a private or loopback address"
            )
        return addresses[0]

    def _resolved_addresses(self) -> list[str]:
        try:
            entries = socket.getaddrinfo(
                self._host, self._port, type=socket.SOCK_STREAM
            )
        except OSError as exc:
            raise ValueError(
                f"cannot resolve --display-tls-host {self._host!r}: {exc.strerror}"
            ) from exc
        return [address for entry in entries if isinstance(address := entry[4][0], str)]

    @staticmethod
    def _is_private(address: str) -> bool:
        ip = ip_address(address)
        return any(ip in network for network in _PRIVATE_NETWORKS)

    def context(self, purpose: ssl.Purpose) -> ssl.SSLContext:
        """Build a mutually authenticated TLS 1.3 context with this device's leaf.

        Raises:
            ValueError: If a credential file is unusable; see
                ``_CredentialFiles.context``.
        """
        return self._credentials.context(purpose)

    @staticmethod
    def _bad_port(value: str) -> ValueError:
        return ValueError(f"--display-tls-port {value!r} is not a port (1-65535)")
