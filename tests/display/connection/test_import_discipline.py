"""The connection package never reaches for render-side code."""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

import punt_lux.display.connection as connection_package

_PACKAGE = Path(connection_package.__file__).parent
_FORBIDDEN = (
    "punt_lux.display.replica",
    "punt_lux.display.renderers",
    "punt_lux.display.render_loop",
    "imgui_bundle",
    "OpenGL",
)


def _imported_modules(path: Path) -> list[str]:
    tree = ast.parse(path.read_text())
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            names.append(node.module)
    return names


@pytest.mark.parametrize("path", sorted(_PACKAGE.glob("*.py")), ids=lambda p: p.name)
def test_no_module_imports_render_side_code(path: Path) -> None:
    bad = [
        name
        for name in _imported_modules(path)
        if any(name == f or name.startswith(f + ".") for f in _FORBIDDEN)
    ]
    assert bad == []


# ``punt_lux.display`` imports the render loop in its own ``__init__``, so the
# probe stands an empty package in its place: what it then loads is what the
# connection package alone pulls in.
_PROBE = """
import importlib.util
import sys
import types

spec = importlib.util.find_spec("punt_lux.display")
stub = types.ModuleType("punt_lux.display")
stub.__path__ = list(spec.submodule_search_locations)
sys.modules["punt_lux.display"] = stub

import punt_lux.display.connection

render_side = ("punt_lux.display.replica", "punt_lux.display.renderers")
bad = [
    m
    for m in sys.modules
    if m.split(".")[0] in {"imgui_bundle", "OpenGL"} or m.startswith(render_side)
]
print(bad)
"""


def test_the_connection_package_alone_loads_no_render_side_module() -> None:
    done = subprocess.run(
        [sys.executable, "-c", _PROBE],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    assert done.stdout.strip() == "[]"
