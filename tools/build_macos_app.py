"""Build and sign Lux.app from macos/, and put its Contents into the package.

Run on a Mac with Apple's command line tools, after changing launcher.c,
Info.plist, Lux.icns or this file, and commit the result:

    uv run python -m tools.build_macos_app

With --app it writes a complete Lux.app at that path and leaves the package alone.
The packaged folder has no .app suffix, so Spotlight finds only the installed Lux.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import ClassVar, Self, final


@final
class AppBuild:
    """The app's sources in one checkout, and the steps that turn them into the app."""

    # AppKit can choose window behaviour by the SDK recorded in the program, so
    # record 15.0, the one uv's Python builds record, whatever SDK compiles it.
    VERSIONS: ClassVar[str] = "-Wl,-platform_version,macos,14.0,15.0"
    ARCHITECTURES: ClassVar[tuple[str, ...]] = ("arm64", "x86_64")

    _root: Path
    _sources: Path

    def __new__(cls, root: Path) -> Self:
        self = super().__new__(cls)
        self._root = root
        self._sources = root / "macos"
        return self

    @property
    def packaged(self) -> Path:
        """The folder the wheel carries."""
        return self._root / "src/punt_lux/macos_app/Contents"

    @property
    def stamp(self) -> str:
        """The text the launcher carries to show which sources it was built from."""
        script = self._root / "tools/build_macos_app.py"
        hashes = (
            f"{path.name}={hashlib.sha256(path.read_bytes()).hexdigest()}"
            for path in (self._sources / "launcher.c", script)
        )
        return f"lux-app-sources {' '.join(hashes)}"

    def build(self, app: Path) -> None:
        """Compile, assemble and sign a new app at ``app``, which must not exist."""
        contents = app / "Contents"
        (contents / "MacOS").mkdir(parents=True)
        (contents / "Resources").mkdir()
        shutil.copyfile(self._sources / "Info.plist", contents / "Info.plist")
        shutil.copyfile(self._sources / "Lux.icns", contents / "Resources/Lux.icns")
        self._compile(contents / "MacOS/Lux")
        for step in (("--force", "--sign", "-"), ("--verify", "--strict")):
            subprocess.run(["codesign", *step, app], check=True)

    def publish(self) -> None:
        """Replace the packaged folder with a new build."""
        with tempfile.TemporaryDirectory() as scratch:
            app = Path(scratch) / "Lux.app"
            self.build(app)
            if self.packaged.exists():
                shutil.rmtree(self.packaged)
            shutil.copytree(app / "Contents", self.packaged)

    def _compile(self, launcher: Path) -> None:
        architectures = [part for a in self.ARCHITECTURES for part in ("-arch", a)]
        subprocess.run(
            [
                "clang",
                *architectures,
                "-mmacosx-version-min=14.0",
                self.VERSIONS,
                "-Os",
                "-Wall",
                "-Wextra",
                "-Werror",
                f'-DLUX_SOURCE_STAMP="{self.stamp}"',
                "-framework",
                "CoreFoundation",
                "-o",
                launcher,
                self._sources / "launcher.c",
            ],
            check=True,
        )
        launcher.chmod(0o755)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, help="write a complete app here instead")
    app: Path | None = parser.parse_args().app  # None: the option was not given
    # read as a str so mypy checks both branches on every host
    running_on: str = sys.platform
    if running_on != "darwin":
        print("build_macos_app: needs macOS and Apple's tools", file=sys.stderr)
        return 1
    build = AppBuild(Path(__file__).resolve().parents[1])
    if app is None:
        build.publish()
    else:
        build.build(app)
    print(f"built {app or build.packaged}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
