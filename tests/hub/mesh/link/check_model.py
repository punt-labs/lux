"""Run from the checkout root with Python and a ProB executable as argument."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path


def check_model(probcli: str) -> None:
    """Prove the pair invariant and require both damaged models to violate it."""
    source = Path("docs/specs/room_link.tex").read_text()
    goal = source.split("-goal '", 1)[1].split("'", 1)[0]
    for name, guard in (
        ("original", ""),
        ("late", r"a? \in pending"),
        ("duplicate", r"live = \emptyset"),
    ):
        text = source
        if guard:
            start, schema = source.split(r"\begin{schema}{Admit}")
            lines = schema.splitlines()
            lines.remove(" " + guard + r" \\")
            text = start + r"\begin{schema}{Admit}" + "\n".join(lines)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / (name + ".tex")
            path.write_text(text)
            result = subprocess.run(
                [
                    probcli,
                    str(path),
                    "-model_check",
                    "-goal",
                    goal,
                    "-p",
                    "MAXINT",
                    "4",
                ],
                capture_output=True,
                text=True,
                timeout=45,
                check=True,
            )
            expected = (
                "Found GOAL"
                if guard
                else "No counter example found. ALL states visited."
            )
            if expected not in result.stdout:
                raise RuntimeError(result.stdout + result.stderr)
            sys.stdout.write(result.stdout)


if __name__ == "__main__":
    check_model(sys.argv[1])
