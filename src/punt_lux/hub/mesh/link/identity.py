"""Pins from an authenticated Display introduction and local TLS material."""

from __future__ import annotations

import ipaddress
import re
import socket
import ssl
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, Self, final

from cryptography import x509

from punt_lux.trust.trust_anchor import TrustAnchor

_NETWORKS = tuple(
    map(
        ipaddress.ip_network,
        (
            "10.0.0.0/8",
            "172.16.0.0/12",
            "192.168.0.0/16",
            "100.64.0.0/10",
            "fc00::/7",
            "127.0.0.0/8",
            "::1/128",
        ),
    )
)


class Introduction(Protocol):
    """The fields supplied by a validated roster entry."""

    @property
    def instance_id(self) -> str:
        """Return the persistent store ID."""
        ...

    @property
    def hostname(self) -> str:
        """Return the enrolled DNS name."""
        ...

    @property
    def host(self) -> str:
        """Return the private numeric address."""
        ...

    @property
    def port(self) -> int:
        """Return the dedicated listener port."""
        ...


@final
@dataclass(frozen=True, slots=True)
class Peer:
    """Immutable endpoint snapshot, independent of subsequent roster edits."""

    instance_id: str
    hostname: str
    host: str
    port: int

    @classmethod
    def pin(cls, entry: Introduction) -> Self:
        """Copy an introduction before starting network work."""
        return cls(entry.instance_id, entry.hostname, entry.host, entry.port)

    def __post_init__(self) -> None:
        address = ipaddress.ip_address(self.host)
        if "%" in self.host or not any(address in net for net in _NETWORKS):
            raise ValueError("private numeric address required")
        if type(self.port) is not int or not 0 < self.port < 65536:
            raise ValueError("invalid mesh port")
        if not re.fullmatch("[0-9a-f]{32}", self.instance_id):
            raise ValueError("invalid store ID")
        self._validate_name()

    def _validate_name(self) -> None:
        if (
            len(self.hostname) > 253
            or self.hostname.replace(".", "").isdigit()
            or not all(
                re.fullmatch("[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                for label in self.hostname.split(".")
            )
        ):
            raise ValueError("invalid pinned name")

    def socket(self) -> socket.socket:
        """Create a nonblocking socket in the advertised address family."""
        result = socket.socket(socket.AF_INET6 if ":" in self.host else socket.AF_INET)
        result.settimeout(0.0)
        return result

    def verify(self, leaf: x509.Certificate) -> float:
        """Require an exact name and both explicit usages; return expiry."""
        try:
            names = leaf.extensions.get_extension_for_class(
                x509.SubjectAlternativeName
            ).value
            roles = leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
        except x509.ExtensionNotFound as exc:
            raise ValueError("missing mesh certificate extension") from exc
        if list(names) != [x509.DNSName(self.hostname)]:
            raise ValueError("wrong peer name")
        if not {x509.OID_SERVER_AUTH, x509.OID_CLIENT_AUTH}.issubset(roles):
            raise ValueError("mesh requires both TLS roles")
        expiry = leaf.not_valid_after_utc.timestamp()
        if not leaf.not_valid_before_utc.timestamp() <= time.time() < expiry:
            raise ValueError("certificate outside validity interval")
        return expiry


@final
@dataclass(frozen=True, slots=True)
class MeshCredentials:
    """Lux PEM paths with the introduction's CA bundle pinned at construction."""

    ca: Path
    cert: Path
    key: Path
    _anchor: bytes = field(init=False, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_anchor", self.ca.read_bytes())

    @classmethod
    def from_display(
        cls, paths: tuple[Path, Path, Path], context: ssl.SSLContext
    ) -> Self:
        """Refuse a CA replacement between Display setup and mesh creation."""
        result = cls(*paths)
        pinned = TrustAnchor((result._anchor,)).build_ssl_context(
            ssl.Purpose.SERVER_AUTH
        )
        if set(pinned.get_ca_certs(binary_form=True)) != set(
            context.get_ca_certs(binary_form=True)
        ):
            raise ValueError("Display trust changed while configuring Room credentials")
        return result

    def generation(self) -> tuple[int, ...]:
        """Watch for replacements, edits and permission changes."""
        return tuple(
            value
            for path in (self.ca, self.cert, self.key)
            for stat in (path.stat(),)
            for value in (stat.st_ino, stat.st_ctime_ns)
        )

    def load(self, local: Peer, *, outbound: bool) -> tuple[ssl.SSLContext, float]:
        """Reopen protected credentials for one attempt, without system roots."""
        if self.key.stat().st_mode & 0o077 or self.ca.read_bytes() != self._anchor:
            raise ValueError("check private key permissions and Display trust")
        expiry = local.verify(x509.load_pem_x509_certificate(self.cert.read_bytes()))
        purpose = ssl.Purpose.SERVER_AUTH if outbound else ssl.Purpose.CLIENT_AUTH
        context = TrustAnchor((self._anchor,)).build_ssl_context(purpose)
        context.maximum_version = ssl.TLSVersion.TLSv1_3
        context.hostname_checks_common_name = False
        context.set_alpn_protocols(["lux-room/1"])
        context.load_cert_chain(self.cert, self.key, password=b"")
        return context, expiry
