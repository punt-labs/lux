"""The client distribution never installs setproctitle into other environments."""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLIENT = ROOT / "packages" / "punt-lux-client"


def test_client_distribution_does_not_depend_on_setproctitle() -> None:
    # On macOS an imported setproctitle checks its process into LaunchServices and
    # every rename broadcasts to every AppKit app, including the Display. Tools
    # that depend on the client (vox, quarry) would inherit that through
    # pytest-xdist, which renames its workers whenever setproctitle is installed.
    project = tomllib.loads((CLIENT / "pyproject.toml").read_text())["project"]
    names = {dep.split(">")[0].split("=")[0].strip() for dep in project["dependencies"]}
    assert "setproctitle" not in names


def test_no_client_module_imports_setproctitle() -> None:
    importers = [
        str(path.relative_to(ROOT))
        for path in (CLIENT / "src").rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.ImportFrom | ast.Import)
        and "setproctitle"
        in (
            [node.module or ""]
            if isinstance(node, ast.ImportFrom)
            else [alias.name for alias in node.names]
        )
    ]
    assert importers == []
