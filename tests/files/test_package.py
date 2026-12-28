"""The built wheel imports without the Hub, the Display or imgui."""

from __future__ import annotations

import ast
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

_PACKAGE = Path(__file__).resolve().parents[2] / "packages/punt-lux-files"
_CHECK = """
import sys
sys.path.insert(0, sys.argv[1])
import punt_lux_files
assert punt_lux_files.__file__.startswith(sys.argv[1]), punt_lux_files.__file__
barred = ("punt_lux.hub", "punt_lux.display", "punt_lux.service", "imgui_bundle")
print(sorted(name for name in sys.modules if name.startswith(barred)))
"""


def test_it_depends_on_the_client_and_service_only() -> None:
    project = tomllib.loads((_PACKAGE / "pyproject.toml").read_text())["project"]
    assert [pin.split("==")[0] for pin in project["dependencies"]] == [
        "punt-lux-client",
        "punt-service",
    ]


def test_no_module_imports_beyond_the_client_distributions() -> None:
    allowed = ("punt_lux.client", "punt_lux.kernel", "punt_lux.wire", "punt_service")
    for path in (_PACKAGE / "src/punt_lux_files").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level:
                names = [node.module or ""]
            for name in names:
                top = name.split(".")[0]
                assert top in sys.stdlib_module_names or name.startswith(allowed), (
                    path.name,
                    name,
                )


def test_the_built_wheel_imports_alone(tmp_path: Path) -> None:
    subprocess.run(
        [
            shutil.which("uv") or "uv",
            "build",
            "--wheel",
            "--out-dir",
            str(tmp_path),
            str(_PACKAGE),
        ],
        check=True,
        capture_output=True,
    )
    (wheel,) = tmp_path.glob("punt_lux_files-*.whl")
    found = subprocess.run(
        [sys.executable, "-I", "-c", _CHECK, str(wheel)],
        check=True,
        capture_output=True,
        text=True,
    )
    assert found.stdout.strip() == "[]"
