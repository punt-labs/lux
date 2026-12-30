"""Bounded bless dispatch matches the two coupling gate scopes."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MAKE = shutil.which("make") or "/usr/bin/make"


@pytest.fixture
def recorder(tmp_path: Path) -> tuple[dict[str, str], Path]:
    executable = tmp_path / "uv"
    executable.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        "with open(os.environ['CALLS'], 'a') as output:\n"
        "    output.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "sys.exit(7 if os.environ.get('FAIL_FILE') in sys.argv[1:] else 0)\n"
    )
    executable.chmod(0o755)
    calls = tmp_path / "calls.jsonl"
    return {
        **os.environ,
        "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        "CALLS": str(calls),
    }, calls


@pytest.mark.parametrize("makelevel", ["0", "1"])
def test_bless_dispatches_each_file_to_its_gate_scope(
    recorder: tuple[dict[str, str], Path], makelevel: str
) -> None:
    env, log = recorder
    env["MAKELEVEL"] = makelevel
    files = [
        "src/punt_lux/service/__init__.py",
        "packages/punt-lux-client/src/punt_lux/client/__init__.py",
        "packages/punt-service/src/punt_service/_backends.py",
        str(ROOT / "packages/punt-service/src/punt_service/_backends.py"),
    ]
    reason = "literal $(shell echo expanded) `echo expanded` $HOME"
    subprocess.run(
        [MAKE, "bless-coupling", f"FILES={','.join(files)}", f"REASON={reason}"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    gates = subprocess.run(
        # Compare source scopes, not the outer check's comparison-only base ref.
        [MAKE, "--no-print-directory", "-n", "check-coupling", "BASE_REF="],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    assert len(calls) == len(files)
    for call, file, scope in zip(calls, files, (0, 0, 1, 1), strict=True):
        gate = shlex.split(gates[scope])[1:]
        verb = gate.index("coupling") + 1
        assert gate[verb] == "check"
        gate[verb] = "rebaseline"
        assert call[:-4] == gate
        assert call[-4:] == ["--file", file, "--reason", reason]


def test_empty_bless_does_not_invoke_the_ratchet(
    recorder: tuple[dict[str, str], Path],
) -> None:
    env, log = recorder
    result = subprocess.run(
        [MAKE, "bless-coupling", "FILES=", "REASON=test"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert not log.exists()


@pytest.mark.parametrize("files", ["a.py,b.py", "b.py,a.py"])
def test_refused_file_does_not_skip_other_files(
    recorder: tuple[dict[str, str], Path], files: str
) -> None:
    env, log = recorder
    result = subprocess.run(
        [MAKE, "bless-coupling", f"FILES={files}", "REASON=test"],
        cwd=ROOT,
        env={**env, "FAIL_FILE": "a.py"},
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert [call[-3] for call in calls] == files.split(",")
