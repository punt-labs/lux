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
        fqdn, reason = MachineName._lookup()
        if reason is None:
            return fqdn
        return MachineName.fallback(reason, socket.gethostname())

    @staticmethod
    @cache
    def fallback(reason: str, hostname: str) -> str:
        """Return the name declared instead, logged once per reason and hostname."""
        try:
            name, note = MachineName._ascii(hostname), ""
        except UnicodeError as exc:
            name, note = "", f" (its punycode failed: {exc})"
        if MachineName._declarable(name):
            logger.warning("machine name: %s; using hostname %r%s", reason, name, note)
            return name
        logger.warning(
            "machine name: %s; hostname %r cannot be declared either%s; using %r",
            reason,
            hostname,
            note,
            _FALLBACK_NAME,
        )
        return _FALLBACK_NAME

    @staticmethod
    def _lookup() -> tuple[str, str | None]:
        """Return the FQDN and why it cannot be declared, ``None`` when it can."""
        try:
            reported = socket.getfqdn()
        except UnicodeError as exc:
            return "", f"getfqdn raised {exc!r}"
        if MachineName._declarable(reported):
            return reported, None
        return reported, f"getfqdn reported {reported!r}, which a Hub cannot declare"

    @staticmethod
    def _ascii(name: str) -> str:
        """Return *name* as punycode when it is not ASCII; raise if it cannot be."""
        return name if name.isascii() else name.encode("idna").decode("ascii")

    @staticmethod
    def _declarable(name: str) -> bool:
        """Say whether a Hub identity can carry *name* as its host."""
        return (
            bool(name.strip())
            and name.isascii()
            and name.isprintable()
            and all(len(label) <= _MAX_LABEL for label in name.split("."))
        )
