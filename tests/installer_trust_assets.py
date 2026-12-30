"""Serve fixture assets only for the installer's Lux GitHub Release URLs."""

from __future__ import annotations

import hashlib
from pathlib import Path


class InstallerTrustAssets:
    """Keep installer tests independent of a not-yet-published Lux release."""

    def __init__(
        self, installer: Path, fixture_dir: Path, *, version: str | None = None
    ) -> None:
        self.directory = fixture_dir
        self.directory.mkdir()
        self.version = version or next(
            line.split('"')[1]
            for line in installer.read_text(encoding="utf-8").splitlines()
            if line.startswith('VERSION="')
        )
        curl = self.directory / "curl"
        curl.write_text(
            "#!/bin/sh\n"
            'if [ "$5" = -fsSL ] && [ "$7" = -o ]; then\n'
            '  case "$6" in\n'
            f"    https://github.com/punt-labs/lux/releases/download/v{self.version}/*)\n"
            '      exec cp "${0%/*}/${6##*/}" "$8" ;;\n'
            "  esac\n"
            "fi\n"
            'exec /usr/bin/curl "$@"\n',
            encoding="utf-8",
        )
        curl.chmod(0o755)

    def stage(self, *names: str, local_exit: int = 0) -> None:
        """Prepare a fixture executable and its checksum for each release asset."""
        data = (
            "#!/bin/sh\n"
            'case "${1-}" in\n'
            '  version) [ "$#" = 1 ] || exit 2\n'
            f"    printf '%s\\n' 'lux-trust {self.version}' ;;\n"
            f'  local) printf "ran: trust %s\\n" "$*"; exit {local_exit} ;;\n'
            "  *) exit 2 ;;\n"
            "esac\n"
        ).encode()
        digest = hashlib.sha256(data).hexdigest()
        for name in names:
            (self.directory / name).write_bytes(data)
        self.manifest.write_text(
            "".join(f"{digest}  {name}\n" for name in names), encoding="utf-8"
        )

    @property
    def manifest(self) -> Path:
        """Find the checksum manifest in the fixture release."""
        return self.directory / "checksums.txt"
