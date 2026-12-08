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

import re
from dataclasses import dataclass
from typing import Self, final

from mcp.server.transport_security import TransportSecuritySettings

__all__ = ["LoopbackTransportPolicy"]

# A bracketed IPv6 literal (which always holds a colon, so "[127.0.0.1]" is
# refused) or a colon-free name, then an optional port.
_AUTHORITY = (
    r"(?:\[(?P<v6>[0-9a-f.]*:[0-9a-f:.]*)\]|(?P<name>[a-z0-9._-]+))"
    r"(?::(?P<port>[0-9]{1,5}))?"
)
_HOST_HEADER = re.compile(_AUTHORITY)
# A serialized origin: scheme://host[:port], nothing after the port.
_ORIGIN_HEADER = re.compile(r"https?://" + _AUTHORITY)


@dataclass(frozen=True, slots=True)
class LoopbackHosts:
    """The two host sets luxd keeps apart: where it may bind, what a header may name.

    A browser on the IPv6 loopback sends ``[::1]`` in Host and Origin, so the
    header set carries it. Clients dial the IPv4 loopback, so an IPv6-only bind
    would start a Hub nothing can reach; the bind set leaves it out.
    """

    bind: tuple[str, ...]
    header: tuple[str, ...]

    @classmethod
    def loopback(cls) -> LoopbackHosts:
        """Return the default sets."""
        bind = ("127.0.0.1", "localhost")
        return cls(bind=bind, header=(*bind, "::1"))

    @classmethod
    def only(cls, names: tuple[str, ...]) -> LoopbackHosts:
        """Return sets that both hold exactly ``names``."""
        return cls(bind=names, header=names)

    def admits(self, pattern: re.Pattern[str], value: str) -> bool:
        """Return whether ``value`` matches ``pattern`` and names a header host."""
        match = pattern.fullmatch(value.lower())
        if match is None:
            return False
        port = match["port"]
        if port is not None and not 1 <= int(port) <= 65535:
            return False
        return (match["v6"] or match["name"]) in self.header

    def settings(self) -> TransportSecuritySettings:
        """Project the header set into the SDK's DNS-rebinding allowlists."""
        return TransportSecuritySettings(
            allowed_hosts=[f"{self._authority(host)}:*" for host in self.header],
            allowed_origins=[
                f"{scheme}://{self._authority(host)}{suffix}"
                for host in self.header
                for scheme in ("http", "https")
                for suffix in ("", ":*")
            ],
        )

    @staticmethod
    def _authority(host: str) -> str:
        return f"[{host}]" if ":" in host else host


@final
class LoopbackTransportPolicy:
    """The loopback allowlist that governs luxd's bind and transport guards."""

    _hosts: LoopbackHosts

    def __new__(cls, hostnames: tuple[str, ...] = ()) -> Self:
        """Set the bind and Host/Origin allowlist, defaulting to loopback."""
        self = super().__new__(cls)
        self._hosts = (
            LoopbackHosts.only(hostnames) if hostnames else LoopbackHosts.loopback()
        )
        return self

    def allows_bind_host(self, host: str) -> bool:
        """Return whether luxd may bind ``host``.

        Only a loopback interface is permitted: an off-loopback bind needs
        authentication and a bind-derived origin policy that this unit does not
        carry, so luxd refuses it at startup rather than binding a wider
        interface while the transport guards stay fixed to loopback.
        """
        return host in self._hosts.bind

    def allows_host_header(self, value: str) -> bool:
        """Return whether a ``Host`` header names an allowed loopback host.

        The value must be ``host`` or ``host:port`` with a port of 1 to 65535;
        anything else is refused.
        """
        return self._hosts.admits(_HOST_HEADER, value)

    def allows_origin_header(self, value: str) -> bool:
        """Return whether an ``Origin`` header is a loopback http(s) origin.

        Only a serialized origin passes: scheme, host and an optional port.
        Userinfo, a path (even ``/``), a query or a fragment is refused.
        """
        return self._hosts.admits(_ORIGIN_HEADER, value)

    def security_settings(self) -> TransportSecuritySettings:
        """Build the SDK's DNS-rebinding guard for the streamable-HTTP transport.

        Hosts carry a ``:*`` port suffix because luxd always binds an explicit
        port, so the Host header always includes one; origins mirror the
        loopback allowlist across http/https with any port. The transport
        rejects a foreign Host with 421 and a foreign Origin with 403.
        """
        return self._hosts.settings()
