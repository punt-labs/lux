"""The saved browsing state of every checkout, in the user's Lux directory."""

from __future__ import annotations

import fcntl
import json
import logging
import os
import shutil
import tempfile
import time
from collections.abc import Generator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Final, Self, cast, final

from punt_lux.kernel.home_paths import LuxHome

from .checkout_view import CheckoutView

__all__ = ["BrowserState"]

logger = logging.getLogger(__name__)

_VERSION: Final = 1
# A writer holds the lock for one small read and write; longer is a stuck process.
_LOCK_WAIT: Final = 2.0


@final
class BrowserState:
    """Read and write ``files.json``, which several processes may share.

    A write replaces the whole file at once and holds a lock, so it is never
    half written and never drops what another process saved. A file that cannot
    be understood is moved aside and logged, and browsing starts fresh. One bad
    checkout is dropped alone, with a copy of the old file kept. A failed read
    says nothing about the content, so its ``OSError`` reaches the caller.
    """

    _home: LuxHome
    __slots__ = ("_home",)

    def __new__(cls, home: LuxHome) -> Self:
        """Keep the file under ``home``; nothing is read or created yet."""
        self = super().__new__(cls)
        self._home = home
        return self

    @property
    def path(self) -> Path:
        """Return the file holding the state."""
        return self._home.root / "files.json"

    def view(self, checkout: Path) -> CheckoutView:
        """Return what is remembered of ``checkout``.

        Raises:
            OSError: the file cannot be read, or damage cannot be set aside.
        """
        return self._views().get(str(checkout), CheckoutView())

    def opened(self) -> frozenset[Path]:
        """Return the folders that were opened by path and not removed since.

        Raises:
            OSError: the file cannot be read, or damage cannot be set aside.
        """
        views = self._views()
        return frozenset(Path(name) for name, view in views.items() if view.is_opened)

    def save(self, checkout: Path, view: CheckoutView) -> None:
        """Remember ``view`` for ``checkout``.

        Raises:
            OSError: the file cannot be read, locked or written.
        """
        with self._locked():
            self._replace(self._recovered() | {str(checkout): view})

    def _views(self) -> dict[str, CheckoutView]:
        try:
            views, bad = self._stored()
        except (ValueError, RecursionError):
            views, bad = {}, ("the whole file",)
        if not bad:
            return views
        # Look again under the lock: a writer may have replaced it since.
        with self._locked():
            return self._recovered()

    def _recovered(self) -> dict[str, CheckoutView]:
        try:
            views, bad = self._stored()
        except (ValueError, RecursionError) as error:
            aside = self._aside()
            self.path.replace(aside)
            logger.warning("Cannot read %s, kept as %s", self.path, aside)
            logger.debug("Why %s was not read: %s", self.path, error)
            return {}
        if bad:
            aside = self._aside()
            shutil.copy2(self.path, aside)
            self._replace(views)
            logger.warning(
                "Dropped %d checkouts from %s, old file kept as %s",
                len(bad),
                self.path,
                aside,
            )
            logger.debug("Dropped: %s", "; ".join(bad))
        return views

    def _aside(self) -> Path:
        return self.path.with_name(f"{self.path.name}.damaged-{time.time_ns()}")

    def _stored(self) -> tuple[dict[str, CheckoutView], tuple[str, ...]]:
        """Return the checkouts that can be understood, and why others cannot."""
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}, ()
        document: object = json.loads(text)
        if not isinstance(document, dict):
            msg = "not a JSON object"
            raise ValueError(msg)
        fields = cast("dict[str, object]", document)
        checkouts = fields.get("checkouts")
        if fields.get("version") != _VERSION or not isinstance(checkouts, dict):
            msg = f"not version {_VERSION} of the saved state"
            raise ValueError(msg)
        views: dict[str, CheckoutView] = {}
        bad: list[str] = []
        for folder, entry in cast("dict[str, object]", checkouts).items():
            try:
                views[folder] = CheckoutView.from_json(entry)
            except (ValueError, RecursionError) as error:
                bad.append(f"{folder!r}: {error}")
        return views, tuple(bad)

    def _replace(self, views: dict[str, CheckoutView]) -> None:
        document = {
            "version": _VERSION,
            "checkouts": {
                folder: view.to_json()
                for folder, view in views.items()
                if view != CheckoutView()  # nothing to remember
            },
        }
        handle, name = tempfile.mkstemp(dir=self.path.parent, prefix=".files-")
        temporary = Path(name)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(document, stream, indent=1)
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self.path)
        finally:
            temporary.unlink(missing_ok=True)

    @contextmanager
    def _locked(self) -> Generator[None]:
        lock = self._home.prepare_root() / "files.lock"
        descriptor = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            deadline = time.monotonic() + _LOCK_WAIT
            while True:
                with suppress(BlockingIOError):
                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                if time.monotonic() > deadline:
                    msg = f"Another process has held {lock} for {_LOCK_WAIT:.0f} s"
                    raise TimeoutError(msg)
                time.sleep(0.01)
            yield
        finally:
            os.close(descriptor)
