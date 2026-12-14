"""MachineName: what this machine is called on a network, as a Hub declares it."""

from __future__ import annotations

import ipaddress
import logging
import socket
from typing import final

__all__ = ["MachineName"]

logger = logging.getLogger(__name__)

# What a reverse lookup of an address returns instead of a machine name.
_REVERSE_SUFFIXES = (".in-addr.arpa", ".ip6.arpa")

# A name every Hub identity accepts, for a machine whose own name cannot be encoded.
_FALLBACK_NAME = "localhost"


@final
class MachineName:
    """The machine's fully qualified name, or its plain name when that is no name."""

    __slots__ = ()

    @staticmethod
    def resolve() -> str:
        """Return the FQDN, or the plain name when the FQDN names no machine.

        On a machine whose name does not resolve, ``getfqdn`` returns the reverse
        lookup of loopback (``1.0.0.127.in-addr.arpa``) or an address, which
        would label every window of the Hub. The fallback is always ASCII,
        as a Hub's identity requires.
        """
        fqdn = socket.getfqdn()
        if fqdn and not MachineName._is_address(fqdn):
            return fqdn
        name = socket.gethostname()
        logger.info(
            "machine name: getfqdn returned %r, which names no machine; using %r",
            fqdn,
            name,
        )
        return MachineName._ascii(name)

    @staticmethod
    def _ascii(name: str) -> str:
        """Return *name* as punycode when not ASCII, else ``localhost``."""
        if name.isascii():
            return name
        try:
            ascii_name = name.encode("idna").decode("ascii")
        except UnicodeError:
            ascii_name = _FALLBACK_NAME
        logger.info("machine name: %r is not ASCII; using %r", name, ascii_name)
        return ascii_name

    @staticmethod
    def _is_address(name: str) -> bool:
        """Return whether *name* is an address or its reverse-lookup spelling."""
        # DNS names are case-insensitive and may carry the root dot.
        folded = name.lower().removesuffix(".")
        if folded.endswith(_REVERSE_SUFFIXES):
            return True
        try:
            ipaddress.ip_address(folded)
        except ValueError:
            return False
        return True
