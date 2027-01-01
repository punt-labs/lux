"""Which module or script is read from the arguments after ``python``."""

from __future__ import annotations

import pytest

from punt_lux.pty.python_arguments import PythonArguments


@pytest.mark.parametrize(
    ("arguments", "program"),
    [
        (("src/app.py", "-m", "other"), "app"),
        (("-Bm", "http.server"), "http.server"),
        (("-mpytest", "tests"), "pytest"),
        (("-W", "error", "app.py"), "app"),
        (("--check-hash-based-pycs", "always", "app.py"), "app"),
        (("--", "-odd.py"), "-odd"),
        (("-c", "print(1)"), ""),
        (("-",), ""),
        (("-m",), ""),
        ((), ""),
    ],
)
def test_the_program_python_runs(arguments: tuple[str, ...], program: str) -> None:
    assert PythonArguments(arguments).program == program
