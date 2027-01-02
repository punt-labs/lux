"""Credential files for a mutually authenticated Display TLS context."""

from __future__ import annotations

import shlex
import ssl
from typing import TYPE_CHECKING, Self, final

from punt_lux.trust.trust_anchor import TrustAnchor

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["DisplayTlsCredentials"]


@final
class DisplayTlsCredentials:
    """The three PEM files a device proves itself with, and verifies peers by."""

    __slots__ = ("_ca", "_cert", "_key")
    _ca: Path
    _cert: Path
    _key: Path

    def __new__(cls, ca: Path, cert: Path, key: Path) -> Self:
        self = super().__new__(cls)
        self._ca = ca
        self._cert = cert
        self._key = key
        return self

    def context(self, purpose: ssl.Purpose) -> ssl.SSLContext:
        """Build the TLS context these files describe.

        Raises:
            ValueError: If users other than the owner have access to the key, or
                a file cannot be read or does not load. The message names the
                flag and the path, never the contents.
        """
        self._require_private_key()
        context = self._verifying(purpose)
        self._present(context)
        return context

    @property
    def paths(self) -> tuple[Path, Path, Path]:
        """Return the CA, certificate and key paths for independent TLS contexts."""
        return self._ca, self._cert, self._key

    def _require_private_key(self) -> None:
        self._read("key", self._key)
        if self._key.stat().st_mode & 0o077:
            raise ValueError(
                f"private key {self._key} is open to other users; "
                f"run: chmod 600 {shlex.quote(str(self._key))}"
            )

    def _verifying(self, purpose: ssl.Purpose) -> ssl.SSLContext:
        anchor = self._read("ca", self._ca)
        try:
            return TrustAnchor((anchor,)).build_ssl_context(purpose)
        except (ssl.SSLError, ValueError) as exc:
            raise ValueError(
                f"--display-tls-ca {self._ca} is not a certificate bundle: {exc}"
            ) from exc

    def _present(self, context: ssl.SSLContext) -> None:
        self._read("cert", self._cert)
        try:
            context.load_cert_chain(self._cert, self._key)
        except (ssl.SSLError, ValueError) as exc:
            raise ValueError(
                f"cannot load --display-tls-cert {self._cert} "
                f"with --display-tls-key {self._key}: {exc}"
            ) from exc

    @staticmethod
    def _read(name: str, path: Path) -> bytes:
        try:
            return path.read_bytes()
        except OSError as exc:
            raise ValueError(
                f"cannot read --display-tls-{name} {path}: {exc.strerror}"
            ) from exc
