"""Explicit endpoint and device credentials for the Hub-to-Display TLS link."""

from __future__ import annotations

import os
import shlex
import socket
import ssl
from ipaddress import ip_address, ip_network
from pathlib import Path
from typing import TYPE_CHECKING, Self, final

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
class DisplayTlsSettings:
    """An opt-in Display endpoint with all three credential paths present."""

    __slots__ = ("_ca", "_cert", "_host", "_key", "_port")
    _host: str
    _port: int
    _ca: Path
    _cert: Path
    _key: Path

    def __new__(cls, host: str, port: int, *, ca: Path, cert: Path, key: Path) -> Self:
        """Set the endpoint and credential paths, rejecting invalid endpoints."""
        if not host.strip() or not 1 <= port <= 65535:
            raise ValueError("Display TLS requires a host and port in 1-65535")
        self = super().__new__(cls)
        self._host = host
        self._port = port
        self._ca = ca
        self._cert = cert
        self._key = key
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
    def from_args(cls, args: argparse.Namespace) -> Self | None:
        """Return no endpoint if unconfigured, or reject a partial configuration."""
        host, port, ca, cert, key = (
            args.display_tls_host,
            args.display_tls_port,
            args.display_tls_ca,
            args.display_tls_cert,
            args.display_tls_key,
        )
        if all(value is None for value in (host, port, ca, cert, key)):
            return None
        if not (host and port and ca and cert and key):
            raise ValueError("Display TLS requires host, port, CA, certificate and key")
        return cls(host, int(port), ca=Path(ca), cert=Path(cert), key=Path(key))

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
        addresses = [
            address
            for entry in socket.getaddrinfo(
                self._host, self._port, type=socket.SOCK_STREAM
            )
            if isinstance(address := entry[4][0], str)
        ]
        if not addresses or not all(
            any(ip_address(address) in network for network in _PRIVATE_NETWORKS)
            for address in addresses
        ):
            raise ValueError("Display TLS requires a private or loopback address")
        return addresses[0]

    def context(self, purpose: ssl.Purpose) -> ssl.SSLContext:
        """Build a mutually authenticated TLS 1.3 context with this device's leaf.

        Raises:
            ValueError: If users other than the owner have access to the key.
            OSError: If a credential file cannot be read or does not load.
        """
        if self._key.stat().st_mode & 0o077:
            raise ValueError(
                f"private key {self._key} is open to other users; "
                f"run: chmod 600 {shlex.quote(str(self._key))}"
            )
        context = TrustAnchor((self._ca.read_bytes(),)).build_ssl_context(purpose)
        context.load_cert_chain(self._cert, self._key)
        return context
