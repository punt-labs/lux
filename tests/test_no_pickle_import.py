"""No shipped module imports pickle (DES-111).

A pickle runs code when it is loaded, so nothing under ``src/`` or
``packages/`` may import a pickle module (or ``marshal`` or ``multiprocessing``),
by statement or by name, or call a library loader that unpickles. The test
suite runs in ``make check`` and in CI, so a new import fails the build. Tests
themselves may import pickle: the hostile-scene tests build crafted pickles to
prove the Display refuses them.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_SOURCE_TREES = (_ROOT / "src", _ROOT / "packages")
# Modules that unpickle or load code objects: pickle itself, its C core, the
# libraries built on it, marshal, and multiprocessing (its connections unpickle).
_PICKLE_MODULES = frozenset(
    {
        "pickle",
        "_pickle",
        "cPickle",
        "shelve",
        "dill",
        "cloudpickle",
        "jsonpickle",
        "marshal",
        "multiprocessing",
    }
)
# Library calls that unpickle without importing pickle by name.
_PICKLE_CALLS = frozenset({"read_pickle"})
# Calls that import a module named by a string.
_IMPORT_CALLS = frozenset({"__import__", "import_module"})


class PickleImportFinder(ast.NodeVisitor):
    """Collect each line that imports a pickle module in one parsed source."""

    def __init__(self) -> None:
        self.hits: list[int] = []

    def visit_Import(self, node: ast.Import) -> None:
        if any(self._is_pickle(alias.name) for alias in node.names):
            self.hits.append(node.lineno)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module is not None and self._is_pickle(node.module):
            self.hits.append(node.lineno)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name in _PICKLE_CALLS or any(
            kw.arg == "allow_pickle"
            and not (isinstance(kw.value, ast.Constant) and kw.value.value is False)
            for kw in node.keywords
        ):
            self.hits.append(node.lineno)
        if name in _IMPORT_CALLS and node.args:
            first = node.args[0]
            if (
                isinstance(first, ast.Constant)
                and isinstance(first.value, str)
                and self._is_pickle(first.value)
            ):
                self.hits.append(node.lineno)
        self.generic_visit(node)

    @staticmethod
    def _is_pickle(module: str) -> bool:
        return module.split(".")[0] in _PICKLE_MODULES


def _pickle_lines(source: str) -> list[int]:
    finder = PickleImportFinder()
    finder.visit(ast.parse(source))
    return finder.hits


def _shipped_sources() -> list[Path]:
    return sorted(
        path
        for tree in _SOURCE_TREES
        for path in tree.rglob("*.py")
        if ".venv" not in path.parts and "tests" not in path.parts
    )


def test_no_shipped_module_imports_pickle() -> None:
    offenders = [
        f"{path.relative_to(_ROOT)}:{line}"
        for path in _shipped_sources()
        for line in _pickle_lines(path.read_text(encoding="utf-8"))
    ]
    assert offenders == [], f"pickle imported under src/ or packages/: {offenders}"


def test_the_scan_covers_the_wire_package() -> None:
    """A scan that found no files would pass vacuously."""
    names = {path.name for path in _shipped_sources()}
    assert {"scene_codec.py", "scene_element_codec.py", "render_loop.py"} <= names


@pytest.mark.parametrize(
    "source",
    [
        "import pickle",
        "import pickle as p",
        "import os, pickle",
        "from pickle import loads",
        "from _pickle import Unpickler",
        "import shelve",
        "import cloudpickle",
        "m = __import__('pickle')",
        "import importlib\nm = importlib.import_module('pickle')",
        "import marshal",
        "from multiprocessing.connection import Client",
        "frame = pandas.read_pickle(path)",
        "arr = numpy.load(path, allow_pickle=True)",
    ],
)
def test_the_scan_finds_each_way_to_import_pickle(source: str) -> None:
    assert _pickle_lines(source)


@pytest.mark.parametrize(
    "source",
    [
        "import json",
        "from punt_lux import pickled_name",
        "x = 'pickle'",
        "arr = numpy.load(path, allow_pickle=False)",
    ],
)
def test_the_scan_leaves_other_imports_alone(source: str) -> None:
    assert _pickle_lines(source) == []
