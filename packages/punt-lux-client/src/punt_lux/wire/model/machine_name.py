"""MachineName: the name a Hub declares for its machine -- always one it can declare."""

from __future__ import annotations

import logging
import os
import socket
import tempfile
import threading
from functools import cache
from pathlib import Path
from typing import ClassVar, Self, final

__all__ = ["MachineName", "RememberedName"]

logger = logging.getLogger(__name__)

# The longest a DNS label can be (RFC 1035).
_MAX_LABEL = 63

# What DNS puts after an address written backwards: ``1.0.0.127.in-addr.arpa``.
_REVERSE_ZONES = (".in-addr.arpa", ".ip6.arpa")

# A name every Hub identity accepts, for a machine whose own name cannot be declared.
_FALLBACK_NAME = "localhost"


@final
class RememberedName:
    """The name one Hub found, kept in a file for the next one to start."""

    __slots__ = ("_path",)
    _path: Path

    def __new__(cls, path: Path) -> Self:
        self = super().__new__(cls)
        self._path = path
        return self

    @property
    def path(self) -> Path:
        """Return the file the name is kept in."""
        return self._path

    def read(self, hostname: str) -> str:
        """Return the name stored for *hostname*, or ``""`` when there is none."""
        try:
            stored_for, name = self._path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return ""
        except (OSError, ValueError) as exc:
            logger.warning("machine name: ignoring %s: %s", self._path, exc)
            return ""
        return name if stored_for == hostname else ""

    def write(self, hostname: str, name: str) -> None:
        """Replace the file atomically, readable by its owner alone."""
        try:
            handle, temp = tempfile.mkstemp(dir=self._path.parent, prefix=".name-")
            try:
                with os.fdopen(handle, "w", encoding="utf-8") as file:
                    file.write(f"{hostname}\n{name}\n")
                Path(temp).replace(self._path)
            finally:
                Path(temp).unlink(missing_ok=True)
        except (OSError, ValueError) as exc:
            logger.warning("machine name: could not remember %r: %s", name, exc)


@final
class MachineName:
    """This machine's FQDN, or the nearest name a Hub can declare."""

    __slots__ = ()

    _lock: ClassVar[threading.Lock] = threading.Lock()
    # Empty until a lookup succeeds; ``resolve`` never returns an empty name.
    _held: ClassVar[str] = ""

    @classmethod
    def held(cls) -> str:
        """Return the one name this process declares, looking it up the first time.

        A caller that arrives during the lookup waits for it, so no two callers
        see different names. A lookup that raises holds nothing, and the next
        caller tries again.

        Raises:
            OSError: If the operating system cannot report a hostname.
            ValueError: If the hostname it reports cannot be decoded.
        """
        with cls._lock:
            if not cls._held:
                cls._held = cls.resolve()
            return cls._held

    @classmethod
    def recall(cls, memory: RememberedName) -> str:
        """Hold the name an earlier process stored for this machine, if any.

        Returns:
            The stored name, or ``""`` when nothing usable is stored.
        """
        name = memory.read(socket.gethostname())
        if name and not cls._declarable(name):
            logger.warning(
                "machine name: ignoring %s: the stored name cannot be declared",
                memory.path,
            )
            return ""
        if name:
            with cls._lock:
                cls._held = cls._held or name
        return name

    @classmethod
    def learn(cls, memory: RememberedName, recalled: str) -> None:
        """Look the name up and store it for the next process to start.

        With nothing *recalled*, this is the lookup that callers of ``held``
        wait for. Otherwise the held name stays, and a plain name does not
        replace the stored one: it is also what a failed lookup returns.

        Raises:
            OSError: If the operating system cannot report a hostname.
            ValueError: If the hostname it reports cannot be decoded.
        """
        found = cls.resolve() if recalled else cls.held()
        hostname = socket.gethostname()
        is_plain = found == hostname or "." not in found
        # Compared as a Hub declares them, where case does not count.
        differs = bool(recalled) and found.casefold() != recalled.casefold()
        if recalled and is_plain:
            if differs:
                logger.info(
                    "machine name: the lookup found only %r; keeping %r (delete %s "
                    "to clear it)",
                    found,
                    recalled,
                    memory.path,
                )
            return
        if differs:
            logger.info(
                "machine name: the lookup found %r; %r stays in use, and the new "
                "name is used from the next start",
                found,
                recalled,
            )
        memory.write(hostname, found)

    @classmethod
    def forget(cls) -> None:
        """Drop the held name, so that a test starts as a fresh process would."""
        cls._held = ""

    @staticmethod
    def resolve() -> str:
        """Return the machine's FQDN when a Hub can declare it.

        ``getfqdn`` can hand back what a Hub cannot declare: the raw name of a
        machine that does not resolve (``café``), a name with a control
        character, an address written backwards (``1.0.0.127.in-addr.arpa``),
        or nothing, because the lookup raised on a label too long to encode.
        Then the machine's plain name is declared, in ASCII (punycode for
        anything else), and ``localhost`` when that cannot be declared either.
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
        """Say whether *name* is text a Hub identity can carry and names a machine."""
        return (
            bool(name.strip())
            and name.isascii()
            and name.isprintable()
            and all(len(label) <= _MAX_LABEL for label in name.split("."))
            and not MachineName._is_backwards_address(name)
        )

    @staticmethod
    def _is_backwards_address(name: str) -> bool:
        """Say whether *name* is an address as DNS writes it, not a machine's name."""
        return name.casefold().rstrip(".").endswith(_REVERSE_ZONES)
