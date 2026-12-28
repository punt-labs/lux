"""The list of checkouts where Lux is enabled, kept in the user's Lux directory."""

from __future__ import annotations

import fcntl
import json
import logging
import os
import tempfile
import time
from collections.abc import Generator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Self, cast, final

from punt_lux.kernel.checkout import Checkout
from punt_lux.kernel.checkout_roll import CheckoutRoll, UnreadableCheckout
from punt_lux.kernel.home_paths import LuxHome

__all__ = ["EnabledCheckouts"]

logger = logging.getLogger(__name__)

# A writer holds the lock for one small read and write; waiting longer means a
# stuck process, and no command or hook may hang behind it.
_LOCK_WAIT = 2.0


@final
class EnabledCheckouts:
    """Keep the enabled checkouts for programs that act on every one of them.

    The list only remembers folders. Each folder's markers decide whether it is
    reported, so an entry that outlives its marker or folder is never believed.
    A list that cannot be understood is set aside and logged, and starts empty.
    """

    __slots__ = ("_home",)
    _home: LuxHome

    def __new__(cls, home: LuxHome) -> Self:
        """Keep the list under ``home``; nothing is read or created yet."""
        self = super().__new__(cls)
        self._home = home
        return self

    @property
    def path(self) -> Path:
        """Return the file holding the list."""
        return self._home.root / "checkouts.json"

    def current(self) -> CheckoutRoll:
        """Return the listed checkouts that are, or may still be, enabled.

        Raises:
            OSError: The list cannot be read, or damage cannot be set aside.
        """
        enabled: list[Checkout] = []
        unreadable: list[UnreadableCheckout] = []
        for folder in self._stored():
            checkout = Checkout(Path(folder))
            try:
                if checkout.belongs_on_list:
                    enabled.append(checkout)
            except OSError as error:
                unreadable.append(UnreadableCheckout(checkout, error))
        return CheckoutRoll(tuple(enabled), tuple(unreadable))

    @classmethod
    def sync(cls, checkout: Checkout) -> str:
        """Make the user's list agree with ``checkout``'s markers.

        Return the empty string, or the line that says why the list could not
        be updated. It never raises for a bad list, because the list must not
        stop enable, disable or a session starting.
        """
        try:
            listing = cls(LuxHome.resolve())
            listing._record(Checkout(checkout.root.resolve()))
        except (OSError, ValueError, RuntimeError) as error:
            line = f"Lux checkout list not updated for {checkout.root}: {error}"
            logger.warning("Lux checkout list not updated: %s", type(error).__name__)
            logger.debug("%s", line)
            return line
        return ""

    def learn(self, folder: str) -> None:
        """List the checkout holding ``folder``, if its own markers say so.

        ``folder`` is only a place to look. A relative path, a missing folder or
        one outside any checkout adds nothing.

        Raises:
            OSError: The folder, its markers or the list cannot be read or written.
        """
        start = Path(folder)
        # A missing folder would otherwise be taken for the checkout above it.
        if not start.is_absolute() or not start.is_dir():
            return
        if (checkout := Checkout.find(start.resolve())) is not None:
            self._record(checkout)

    def _record(self, checkout: Checkout) -> None:
        folder, belongs = str(checkout.root), checkout.belongs_on_list
        # Most calls change nothing, and those take no lock and create no file.
        if (folder in self._stored()) == belongs:
            return
        with self._locked():
            others = [entry for entry in self._recovered() if entry != folder]
            self._replace([*others, folder] if belongs else others)

    def _stored(self) -> list[str]:
        try:
            return self._parsed()
        except (ValueError, RecursionError):
            # Look again under the lock: a writer may have replaced it since.
            with self._locked():
                return self._recovered()

    def _recovered(self) -> list[str]:
        """Return the list, setting a damaged one aside; the lock must be held."""
        try:
            return self._parsed()
        except (ValueError, RecursionError) as error:
            aside = self.path.with_name(f"{self.path.name}.damaged-{time.time_ns()}")
            self.path.replace(aside)
            logger.warning("Cannot read the list of checkouts, kept as %s", aside)
            logger.debug("Why it was not read: %s", error)
            return []

    def _parsed(self) -> list[str]:
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        entries: object = json.loads(text)
        items = cast("list[object]", entries if isinstance(entries, list) else [None])
        folders = [entry for entry in items if isinstance(entry, str)]
        if len(folders) != len(items):
            msg = "not a list of paths"
            raise ValueError(msg)
        return folders

    def _replace(self, folders: list[str]) -> None:
        handle, name = tempfile.mkstemp(dir=self.path.parent, prefix=".checkouts-")
        temporary = Path(name)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(folders, stream, indent=1)
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self.path)
        finally:
            temporary.unlink(missing_ok=True)

    @contextmanager
    def _locked(self) -> Generator[None]:
        lock = self._home.prepare_root() / "checkouts.lock"
        descriptor = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            self._acquire(descriptor, lock)
            yield
        finally:
            os.close(descriptor)

    @staticmethod
    def _acquire(descriptor: int, lock: Path) -> None:
        deadline = time.monotonic() + _LOCK_WAIT
        while True:
            with suppress(BlockingIOError):
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            if time.monotonic() > deadline:
                msg = f"Another process has held {lock} for {_LOCK_WAIT:.0f} s"
                raise TimeoutError(msg)
            time.sleep(0.01)
