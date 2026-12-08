"""Loopback trust policy for luxd's streamable-HTTP MCP leg.

luxd binds loopback and serves MCP over streamable HTTP beside its REST routes.
One policy is the single source of the loopback allowlist: it decides which
bind hosts luxd will start on, and it projects the same allowlist into the mcp
SDK's ``TransportSecuritySettings`` so the streamable-HTTP transport rejects a
foreign ``Host`` (DNS-rebinding) or ``Origin`` (cross-site) header. Binding and
per-request validation cannot drift because both read this one allowlist.
The REST routes and the ``/ws`` upgrade read the same allowlist through
``allows_host_header`` and ``allows_origin_header``.
"""

from __future__ import annotations

from typing import ClassVar, Self, final
from urllib.parse import urlsplit

from mcp.server.transport_security import TransportSecuritySettings


@final
class LoopbackTransportPolicy:
    """The loopback allowlist that governs luxd's bind and transport guards."""

    _hostnames: tuple[str, ...]

    # Loopback hosts luxd trusts; every guard value below derives from these.
    _DEFAULT_HOSTNAMES: ClassVar[tuple[str, ...]] = ("127.0.0.1", "localhost", "::1")

    def __new__(cls, hostnames: tuple[str, ...] = ()) -> Self:
        """Set the bind and Host/Origin allowlist, defaulting to loopback."""
        self = super().__new__(cls)
        self._hostnames = hostnames or cls._DEFAULT_HOSTNAMES
        return self

    def allows_bind_host(self, host: str) -> bool:
        """Return whether luxd may bind ``host``.

        Only a loopback interface is permitted: an off-loopback bind needs
        authentication and a bind-derived origin policy that this unit does not
        carry, so luxd refuses it at startup rather than binding a wider
        interface while the transport guards stay fixed to loopback.
        """
        return host in self._hostnames

    def allows_host_header(self, value: str) -> bool:
        """Return whether a ``Host`` header names an allowed loopback host.

        The port, when present, is ignored. An empty or malformed value is
        refused.
        """
        return self._bare_host(value) in self._hostnames

    def allows_origin_header(self, value: str) -> bool:
        """Return whether a browser ``Origin`` header is a loopback http(s) origin."""
        try:
            parts = urlsplit(value)
            host = parts.hostname
        except ValueError:
            return False
        return parts.scheme in ("http", "https") and (host or "") in self._hostnames

    @staticmethod
    def _bare_host(value: str) -> str:
        host = value.strip().lower()
        if host.startswith("["):
            return host[1:].partition("]")[0]
        if host.count(":") == 1:
            return host.partition(":")[0]
        return host

    @staticmethod
    def _authority(host: str) -> str:
        return f"[{host}]" if ":" in host else host

    def security_settings(self) -> TransportSecuritySettings:
        """Build the SDK's DNS-rebinding guard for the streamable-HTTP transport.

        Hosts carry a ``:*`` port suffix because luxd always binds an explicit
        port, so the Host header always includes one; origins mirror the
        loopback allowlist across http/https with any port. The transport
        rejects a foreign Host with 421 and a foreign Origin with 403.
        """
        return TransportSecuritySettings(
            allowed_hosts=[f"{self._authority(host)}:*" for host in self._hostnames],
            allowed_origins=[
                f"{scheme}://{self._authority(host)}{suffix}"
                for host in self._hostnames
                for scheme in ("http", "https")
                for suffix in ("", ":*")
            ],
        )
