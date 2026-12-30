"""Materialize only verified, wheel-owned host bundles outside the checkout."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from hashlib import file_digest, sha256
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

__all__ = ["Bundle"]


@dataclass(frozen=True, slots=True)
class Bundle:
    """A versioned host package and its private installation directory."""

    host: str

    def owns(self, target: str) -> bool:
        """Accept only native identifiers and paths in the managed store."""
        if self.host == "claude":
            return target == "lux@punt-labs"
        path = Path(target)
        return path.parent == self.store and bool(
            re.fullmatch(r"[\w.+-]+-[a-f0-9]{64}", path.name)
        )

    def target(self) -> str:
        """Return the host manager's activation target."""
        if self.host == "claude":
            return "lux@punt-labs"
        return str(self.stage_release())

    @property
    def store(self) -> Path:
        """Return the per-host cache of immutable release directories."""
        return Path.home() / ".local/share/punt-labs" / f"lux-{self.host}"

    def link(self, target: str) -> Path:
        """Return the discovery path of one release.

        A running OpenCode server drops a plugin whose link changes target and
        does not load it again until it restarts. A new name loads at once.
        """
        return self._plugins / f"punt-lux-{Path(target).name}"

    def links(self) -> list[Path]:
        """Return every Lux discovery link, with the one name used up to 0.40.0."""
        names = re.compile(r"punt-lux(-[\w.+-]+-[a-f0-9]{64})?")
        if not self._plugins.is_dir():
            return []
        return [path for path in self._plugins.iterdir() if names.fullmatch(path.name)]

    def named(self, link: Path) -> bool:
        """Return whether a link is one this installer named for its target."""
        if not link.is_symlink():
            return False
        target = str(link.readlink())
        return self.owns(target) and link == self.link(target)

    @property
    def _plugins(self) -> Path:
        """Return the native OpenCode discovery directory."""
        base = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
        config = Path(os.getenv("OPENCODE_CONFIG_DIR") or base / "opencode")
        if not config.is_absolute() or (config / "plugins").is_symlink():
            raise RuntimeError("Unsafe OpenCode plugin directory")
        return config / "plugins"

    def _verified_archive(self) -> tuple[str, bytes]:
        root = Path(__file__).parent
        pin = root / "bundles.json"
        if not pin.is_file():
            raise RuntimeError(
                "No plugin bundles. Install a release wheel or run "
                "tools/opencode_release.py with the Lux version."
            )
        manifest = json.loads(pin.read_bytes())
        release = version("punt-lux")
        data = (root / f"{self.host}.zip").read_bytes()
        digest = sha256(data).hexdigest()
        if manifest["version"] != release or manifest[self.host] != digest:
            raise RuntimeError("Lux plugin release integrity check failed")
        return f"{release}-{digest}", data

    def installed_directory(self, target: str) -> Path:
        """Check a managed package without creating it or following redirects."""
        if not self.owns(target) or self.store.is_symlink():
            raise RuntimeError("Unsafe Lux package store")
        # The receipt selects an existing entry; it never supplies a path to open.
        for entry in self.store.iterdir():
            if str(entry) == target:
                self._require_directory(entry)
                return entry
        raise RuntimeError("Absent package directory")

    def verify_installed(self, target: Path) -> None:
        """Verify a registered package against the wheel without staging any files."""
        name, data = self._verified_archive()
        if self.store.is_symlink() or target != self.store / name:
            raise RuntimeError("Lux package does not match this release")
        with ZipFile(BytesIO(data)) as archive:
            self._verify(archive, target)

    def stage_release(self) -> Path:
        """Check the release digest and every extracted file before activation."""
        name, data = self._verified_archive()
        if self.store.is_symlink():
            raise RuntimeError("Unsafe Lux package store")
        self.store.mkdir(parents=True, mode=0o700, exist_ok=True)
        target = self.store / name
        with ZipFile(BytesIO(data)) as archive:
            if not target.exists():
                with TemporaryDirectory(dir=self.store) as temp:
                    archive.extractall(temp)
                    Path(temp).rename(target)
            self._verify(archive, target)
        return target

    @staticmethod
    def _require_directory(target: Path) -> None:
        if target.is_symlink() or not target.is_dir():
            raise RuntimeError("Unsafe Lux plugin target")

    @staticmethod
    def _verify(archive: ZipFile, target: Path) -> None:
        Bundle._require_directory(target)
        names = set(archive.namelist())
        for path in target.rglob("*"):
            if path.is_symlink():
                raise RuntimeError("Unexpected link in Lux plugin")
            if path.is_dir():
                continue
            name = path.relative_to(target).as_posix()
            if name not in names or not path.is_file():
                raise RuntimeError("Unexpected file in Lux plugin")
            Bundle._compare(path, archive.read(name))
            names.remove(name)
        if names:
            raise RuntimeError("Incomplete Lux plugin installation")

    @staticmethod
    def _compare(path: Path, content: bytes) -> None:
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").digest() != sha256(content).digest():
                raise RuntimeError("Modified Lux plugin file")
