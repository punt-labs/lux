"""Explicit endpoint and device credentials for the Hub-to-Display TLS link."""

from __future__ import annotations

import json
import os
import socket
import ssl
from ipaddress import ip_address, ip_network
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Self, cast, final

from punt_lux.trust.display_tls_credentials import DisplayTlsCredentials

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
class DisplayTlsSettings:
    """A Display endpoint with all three credential paths present."""

    __slots__ = ("_credentials", "_host", "_port")
    _host: str
    _port: int
    _credentials: DisplayTlsCredentials

    def __new__(cls, host: str, port: int, *, ca: Path, cert: Path, key: Path) -> Self:
        """Set the endpoint and credential paths, rejecting invalid endpoints."""
        if not host.strip():
            raise ValueError("--display-tls-host is empty")
        if not 1 <= port <= 65535:
            raise cls._bad_port(str(port))
        self = super().__new__(cls)
        self._host = host
        self._port = port
        self._credentials = DisplayTlsCredentials(ca, cert, key)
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
        given = cls._explicit_values(args)
        if all(value is None for value in given.values()):
            if role is None:
                return None
            directory = cls.trust_directory()
            return cls._from_saved(
                directory / "loopback.json", role
            ) or cls._from_saved(directory / "display.json", role)
        return cls._from_explicit(cls._require_all(given))

    @staticmethod
    def _explicit_values(args: argparse.Namespace) -> dict[str, str | None]:
        return {
            "host": args.display_tls_host,
            "port": args.display_tls_port,
            "ca": args.display_tls_ca,
            "cert": args.display_tls_cert,
            "key": args.display_tls_key,
        }

    @classmethod
    def has_explicit_settings(cls, args: argparse.Namespace) -> bool:
        """Whether a TLS flag or its environment default was supplied."""
        return any(value is not None for value in cls._explicit_values(args).values())

    @classmethod
    def _from_explicit(cls, given: dict[str, str]) -> Self:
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

    @staticmethod
    def trust_directory() -> Path:
        """Return the directory shared with lux-trust."""
        env_dir = os.environ.get("LUX_TRUST_DIR")
        return (
            Path(env_dir) if env_dir else Path.home() / ".punt-labs" / "lux" / "direct"
        )

    @classmethod
    def remote_display_settings(cls, *, directory: Path | None = None) -> Self | None:
        """Load the saved remote Display bind for callers in auto-trust mode."""
        return cls._from_saved(
            (directory or cls.trust_directory()) / "display.json", "display"
        )

    @classmethod
    def _from_saved(cls, path: Path, role: Literal["hub", "display"]) -> Self | None:
        fields = cls._read_endpoint(path)
        if fields is None:
            return None
        host, port = fields.get("host"), fields.get("port")
        if not isinstance(host, str) or not host.strip():
            raise ValueError(f"{path}: host must be a non-empty string")
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError(f"{path}: port must be an integer in 1-65535")
        directory = path.parent
        return cls(
            host,
            port,
            ca=directory / "ca.pem",
            cert=directory / f"{role}.pem",
            key=directory / f"{role}.key",
        )

    @staticmethod
    def _read_endpoint(path: Path) -> dict[str, object] | None:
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
    def _require_all(given: dict[str, str | None]) -> dict[str, str]:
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
        return {name: value for name, value in given.items() if value is not None}

    @property
    def credential_paths(self) -> tuple[Path, Path, Path]:
        """Return the resolved CA, certificate and key paths for this device."""
        return self._credentials.paths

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
                ``DisplayTlsCredentials.context``.
        """
        return self._credentials.context(purpose)

    @staticmethod
    def _bad_port(value: str) -> ValueError:
        return ValueError(f"--display-tls-port {value!r} is not a port (1-65535)")
