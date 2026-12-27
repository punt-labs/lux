"""Build the locked host packages before building the Lux wheel."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tomllib
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def _stage_pi(root: Path, folder: Path, native: Path, npm: str) -> None:
    """Stage Pi with just the shared transport and its locked runtime dependencies."""
    source = root / "plugins/pi"
    for name in ("package.json", "package-lock.json"):
        shutil.copy(source / name, folder / name)
    subprocess.run(
        [
            npm,
            "ci",
            "--ignore-scripts",
            "--omit=dev",
            "--omit=optional",
            "--no-bin-links",
            "--no-audit",
            "--no-fund",
        ],
        cwd=folder,
        check=True,
    )
    (folder / "package-lock.json").unlink()
    (folder / "pi").mkdir()
    for name in (
        "index",
        "capture",
        "session",
        "preference",
        "connection",
        "scenes",
        "topics",
        "wake",
    ):
        shutil.copy(source / f"{name}.ts", folder / "pi", follow_symlinks=False)
    shared = folder / "opencode/src"
    shared.mkdir(parents=True)
    for name in (
        "checkout",
        "hub",
        "listener",
        "notices",
        "origin",
        "payload",
        "preview",
        "scene-index",
        "sessions",
        "version",
    ):
        shutil.copy(native / "src" / f"{name}.ts", shared, follow_symlinks=False)
    shutil.copy(native / "package.json", shared.parent)


def build(root: Path, version: str | None = None) -> None:
    """Package the native plugin and CLI skills with the matching release."""
    source = root / "plugins/opencode"
    skills = root / "plugins/shared/skills"
    target = root / "src/punt_lux/installation"
    for relative in (
        "LICENSE",
        "plugins",
        "plugins/shared",
        "plugins/shared/skills",
        "plugins/pi",
        "plugins/pi/package.json",
        "plugins/pi/package-lock.json",
        "plugins/devin",
        "plugins/devin/plugin.json",
        "plugins/devin/mcp.json",
        "plugins/opencode",
        "plugins/opencode/src",
        "plugins/opencode/package.json",
        "plugins/opencode/package-lock.json",
    ):
        if (root / relative).is_symlink():
            raise SystemExit(f"Unexpected symlink: {relative}")
    for tree in (source / "src", skills):
        if any(file.is_symlink() for file in tree.rglob("*")):
            raise SystemExit(f"Unexpected symlink under {tree}")
    package = json.loads((source / "package.json").read_text())
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    if version is not None and project["version"] != version:
        raise SystemExit("Lux package version mismatch")
    version = project["version"]
    if package["name"] != "@punt-labs/lux-opencode":
        raise SystemExit("Unexpected OpenCode package")
    manifest = {"version": version}
    with TemporaryDirectory() as temp:
        work = Path(temp)
        native = work / "opencode"
        shutil.copytree(source / "src", native / "src", symlinks=True)
        # The release tag and Python distribution are authoritative for the
        # staged artifact. Leave the developer's npm manifests untouched.
        package["version"] = version
        lock = json.loads((source / "package-lock.json").read_text())
        lock["version"] = lock["packages"][""]["version"] = version
        (native / "package.json").write_text(json.dumps(package) + "\n")
        (native / "package-lock.json").write_text(json.dumps(lock) + "\n")
        npm = shutil.which("npm")
        if not npm:
            raise SystemExit("npm is required to build the OpenCode bundle")
        subprocess.run(
            [
                npm,
                "ci",
                "--ignore-scripts",
                "--omit=dev",
                # npm retains devOptional peers with --omit=dev alone. OpenCode
                # supplies the renderer; this wheel must not install another.
                "--omit=optional",
                "--no-bin-links",
                "--no-fund",
            ],
            cwd=native,
            check=True,
        )
        for host in ("pi", "devin"):
            folder = work / host
            shutil.copytree(skills, folder / "skills", symlinks=True)
            if host == "pi":
                path = folder / "package.json"
                _stage_pi(root, folder, native, npm)
            else:
                path = folder / ".devin-plugin/plugin.json"
                path.parent.mkdir()
                shutil.copy(root / "plugins/devin/mcp.json", folder / ".mcp.json")
            meta = json.loads((root / "plugins" / host / path.name).read_text())
            expected = "@punt-labs/lux-pi" if host == "pi" else "lux"
            if meta.get("name") != expected or "version" in meta:
                raise SystemExit(f"Unexpected {host} manifest name or version")
            if host == "pi":
                meta = {key: meta[key] for key in ("name", "type", "pi")}
                meta["pi"]["extensions"] = ["./pi/index.ts"]
            path.write_text(json.dumps({**meta, "version": version}) + "\n")
        for host in ("opencode", "pi", "devin"):
            folder = work / host
            shutil.copy(root / "LICENSE", folder)
            bundle = target / f"{host}.zip"
            with ZipFile(bundle, "w") as archive:
                for file in sorted(folder.rglob("*")):
                    if file.is_symlink():
                        raise SystemExit(f"Unexpected symlink: {file}")
                    if file.is_file() and file.name != ".package-lock.json":
                        name = file.relative_to(folder).as_posix()
                        archive.writestr(ZipInfo(name), file.read_bytes(), ZIP_DEFLATED)
            manifest[host] = sha256(bundle.read_bytes()).hexdigest()
    (target / "bundles.json").write_text(json.dumps(manifest, sort_keys=True) + "\n")


if __name__ == "__main__":
    build(Path(__file__).resolve().parents[1], *sys.argv[1:])
