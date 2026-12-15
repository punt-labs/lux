"""MachineName: the name a Hub declares for its machine -- always one it can declare."""

from __future__ import annotations

import logging
import socket
from functools import cache
from typing import final

__all__ = ["MachineName"]

logger = logging.getLogger(__name__)

# The longest a DNS label can be (RFC 1035).
_MAX_LABEL = 63

# A name every Hub identity accepts, for a machine whose own name cannot be declared.
_FALLBACK_NAME = "localhost"


@final
class MachineName:
    """This machine's FQDN, or the nearest name a Hub can declare."""

    __slots__ = ()

    @staticmethod
    def resolve() -> str:
        """Return the machine's FQDN, as it always was, when a Hub can declare it.

        ``getfqdn`` can hand back what a Hub cannot declare: the raw name of a
        machine that does not resolve (``café``), a name with a control
        character, or nothing, because the lookup raised on a label too long to
        encode. Then the machine's plain name is declared, in ASCII (punycode
        for anything else), and ``localhost`` when that cannot be declared
        either.
        """
        reported = MachineName._reported()
        if MachineName._declarable(reported):
            return reported
        return MachineName.fallback(reported, socket.gethostname())

    @staticmethod
    @cache
    def fallback(reported: str, hostname: str) -> str:
        """Return the name declared instead of *reported*, logged once per pair."""
        name = MachineName._ascii(hostname)
        declared = name if MachineName._declarable(name) else _FALLBACK_NAME
        logger.warning(
            "machine name: getfqdn reported %r, which a Hub cannot declare; using %r",
            reported,
            declared,
        )
        return declared

    @staticmethod
    def _reported() -> str:
        """Return what ``getfqdn`` says, or ``""`` when its lookup cannot run."""
        try:
            return socket.getfqdn()
        except UnicodeError:
            return ""

    @staticmethod
    def _ascii(name: str) -> str:
        """Return *name* as punycode when it is not ASCII; ``""`` if it cannot be."""
        if name.isascii():
            return name
        try:
            return name.encode("idna").decode("ascii")
        except UnicodeError:
            return ""

    @staticmethod
    def _declarable(name: str) -> bool:
        """Say whether a Hub identity can carry *name* as its host."""
        return (
            bool(name.strip())
            and name.isascii()
            and name.isprintable()
            and all(len(label) <= _MAX_LABEL for label in name.split("."))
        )
