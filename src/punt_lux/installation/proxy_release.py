"""The pinned mcp-proxy release Lux downloads when Homebrew is absent."""

from __future__ import annotations

import platform
import time
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from subprocess import TimeoutExpired
from tempfile import TemporaryDirectory
from typing import ClassVar, final
from urllib.error import HTTPError, URLError
from urllib.request import (
    HTTPDefaultErrorHandler,
    HTTPErrorProcessor,
    HTTPRedirectHandler,
    HTTPSHandler,
    OpenerDirector,
    ProxyHandler,
    UnknownHandler,
)

from punt_lux.installation.proxy_version import ProxyVersion
from punt_lux.installation.wake_off import WakeOffError

__all__ = ["ProxyRelease"]

# From the release's checksums.txt. Pinned here so a download is judged by
# something the download cannot change.
DIGESTS = {
    ("darwin", "amd64"): (
        "97a378de08b4c1d4982359bd4f407a1deee3e0d63f40970c44e27f5a508193bf"
    ),
    ("darwin", "arm64"): (
        "aa0778a77c2afa5a50f9c4ed13edcd4e5b5d63f9a7e461162c319d8fc9dbae3a"
    ),
    ("linux", "amd64"): (
        "f32f1fb992efab342290e9337c637a1abd5800f1633927ab567b7d6c62569971"
    ),
    ("linux", "arm64"): (
        "09fc38785c1b0ae016c751e18ca0642e5530fc3203342cb56b77cff21103e43d"
    ),
}
MAX_BYTES = 64 * 1024 * 1024
_SECONDS = 120.0
# A first run can be slow while the system inspects a new program.
_FIRST_RUN_SECONDS = 60
_ARCHITECTURES = {
    "x86_64": "amd64",
    "amd64": "amd64",
    "aarch64": "arm64",
    "arm64": "arm64",
}


@final
class ProxyRelease:
    """The one mcp-proxy release for this machine."""

    _base: ClassVar[str] = "https://github.com/punt-labs/mcp-proxy/releases/download"
    _retry: ClassVar[str] = "Run `lux install` to try again."
    __slots__ = ()

    def publish(self, target: Path) -> None:
        """Put the verified release at *target*, replacing nothing.

        The bytes are checked against the pin before they reach the disk, so a
        bad download is never made executable and never runs.

        Raises:
            WakeOffError: The release could not be fetched, checked or written.
        """
        key = self._platform()
        content = self._fetch(f"mcp-proxy-{key[0]}-{key[1]}")
        if sha256(content).hexdigest() != DIGESTS[key]:
            why = "the mcp-proxy download failed its checksum"
            raise WakeOffError(why, self._retry)
        self._write(content, target)

    @staticmethod
    def _platform() -> tuple[str, str]:
        key = (
            platform.system().lower(),
            _ARCHITECTURES.get(platform.machine().lower(), ""),
        )
        if key not in DIGESTS:
            raise WakeOffError(
                "there is no mcp-proxy download for this machine",
                f"Install mcp-proxy {ProxyVersion.number} or later yourself, "
                "or install Homebrew and run `lux install`.",
            )
        return key

    def _fetch(self, asset: str) -> bytes:
        """Return the asset's bytes, naming only the step when that fails."""
        failed = "mcp-proxy could not be downloaded"
        slow = "the mcp-proxy download took too long"
        try:
            return self._read(f"{self._base}/v{ProxyVersion.number}/{asset}")
        except HTTPError as error:
            why = f"{failed} (HTTP status {error.code})"
        except URLError as error:
            reason: object = error.reason
            words = WakeOffError.system_words(reason)
            why = slow if isinstance(reason, TimeoutError) else failed + words
        except TimeoutError:
            why = slow
        except OSError as error:
            why = failed + WakeOffError.system_words(error)
        except (ValueError, HTTPException):
            why = failed
        raise WakeOffError(why, self._retry)

    def _read(self, url: str) -> bytes:
        deadline = time.monotonic() + _SECONDS
        content = bytearray()
        with self._https().open(url, timeout=30) as response:
            while chunk := response.read1(65536):
                content += chunk
                if len(content) > MAX_BYTES:
                    why = "the mcp-proxy download is too large"
                    raise WakeOffError(why, self._retry)
                if time.monotonic() > deadline:
                    raise TimeoutError
        return bytes(content)

    @staticmethod
    def _https() -> OpenerDirector:
        """Return an opener with no plain HTTP, so no redirect can leave TLS."""
        opener = OpenerDirector()
        for handler in (
            ProxyHandler(),
            HTTPSHandler(),
            HTTPRedirectHandler(),
            HTTPDefaultErrorHandler(),
            HTTPErrorProcessor(),
            UnknownHandler(),
        ):
            opener.add_handler(handler)
        return opener

    def _write(self, content: bytes, target: Path) -> None:
        """Check the program in a private folder, then link it into place."""
        folder = target.parent
        try:
            folder.mkdir(mode=0o755, parents=True, exist_ok=True)
            with TemporaryDirectory(dir=folder) as private:
                staged = Path(private) / target.name
                staged.write_bytes(content)
                staged.chmod(0o755)
                self._check(staged)
                target.hardlink_to(staged)
        except PermissionError:
            raise WakeOffError(
                f"Lux may not write to {folder}",
                f"Make {folder} writable, then run `lux install`.",
            ) from None
        except OSError as error:
            words = WakeOffError.system_words(error)
            raise WakeOffError(
                f"mcp-proxy could not be written to {folder}{words}",
                f"Check {folder}, then run `lux install`.",
            ) from None

    def _check(self, staged: Path) -> None:
        """Run the staged program once and require the pinned release."""
        wrong = f"is not version {ProxyVersion.number}"
        try:
            release = ProxyVersion.of(staged, _FIRST_RUN_SECONDS).release
        except TimeoutExpired:
            why = f"did not answer a version check within {_FIRST_RUN_SECONDS} seconds"
        except OSError as error:
            why = f"could not be run{WakeOffError.system_words(error)}"
        except ValueError:
            why = wrong
        else:
            if release == ProxyVersion.number:
                return
            why = wrong
        raise WakeOffError(f"the downloaded mcp-proxy {why}", self._retry)
