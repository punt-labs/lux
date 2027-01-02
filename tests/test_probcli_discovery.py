"""The Makefile resolves the ProB CLI: explicit overrides win, then a working
~/Applications/ProB/probcli default, then probcli on PATH, then empty.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

MAKEFILE = Path(__file__).resolve().parents[1] / "Makefile"


def _make() -> str:
    make = shutil.which("make")
    assert make is not None, "make must be on PATH to run this test"
    return make


def _executable(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nexit 0\n")
    path.chmod(0o755)


@pytest.mark.parametrize(
    ("home", "on_path", "override", "env_override"),
    [
        pytest.param(
            "executable",
            True,
            "/opt/custom/probcli",
            None,
            id="command-line-override-wins",
        ),
        pytest.param(
            "executable",
            True,
            None,
            "/env/custom/probcli",
            id="environment-override-wins",
        ),
        pytest.param("executable", True, None, None, id="working-default-beats-path"),
        pytest.param(
            "missing", True, None, None, id="path-fallback-when-default-missing"
        ),
        pytest.param("missing", False, None, None, id="empty-when-nothing-available"),
        pytest.param(
            "nonexecutable",
            True,
            None,
            None,
            id="nonexecutable-default-falls-back-to-path",
        ),
    ],
)
def test_probcli_discovery(
    tmp_path: Path,
    home: str,
    on_path: bool,
    override: str | None,
    env_override: str | None,
) -> None:
    home_dir = tmp_path / "home"
    default = home_dir / "Applications" / "ProB" / "probcli"
    if home == "executable":
        _executable(default)
    elif home == "nonexecutable":
        default.parent.mkdir(parents=True, exist_ok=True)
        default.write_text("#!/bin/sh\nexit 0\n")
        default.chmod(0o644)
    bin_dir = tmp_path / "bin"
    path_cli = bin_dir / "probcli"
    if on_path:
        _executable(path_cli)
    env = {"HOME": str(home_dir), "PATH": f"{bin_dir}:/bin:/usr/bin"}
    if env_override is not None:
        env["PROBCLI"] = env_override
    command = [_make(), "-s", "-f", str(MAKEFILE), "print-probcli"]
    if override is not None:
        command.append(f"PROBCLI={override}")
    result = subprocess.run(
        command, cwd=tmp_path, env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    if override is not None:
        expected = override
    elif env_override is not None:
        expected = env_override
    elif home == "executable" and on_path:
        expected = str(default)
    elif on_path:
        expected = str(path_cli)
    else:
        expected = ""
    assert result.stdout.strip() == expected


def test_missing_prob_stops_before_running_spec(tmp_path: Path) -> None:
    spec = tmp_path / "sample.tex"
    spec.write_text("#!/bin/sh\ntouch executed\n")
    spec.chmod(0o755)
    result = subprocess.run(
        [_make(), "-s", "-f", str(MAKEFILE), "prob", "PROBCLI=", f"SPEC={spec}"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert not (tmp_path / "executed").exists()
    assert result.returncode != 0
    assert "Install ProB" in result.stderr and "PROBCLI" in result.stderr


def test_prob_uses_executable_path_with_spaces(tmp_path: Path) -> None:
    exe = tmp_path / "ProB tools" / "probcli"
    _executable(exe)
    exe.write_text('#!/bin/sh\necho "$2" >> calls\necho "COVERED ASSERTION states"\n')
    result = subprocess.run(
        [_make(), "-s", "-f", str(MAKEFILE), "prob", f"PROBCLI={exe}", "SPEC=test.tex"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "calls").read_text().splitlines() == [
        "-init",
        "-animate",
        "-cbc_assertions",
        "-model_check",
    ]
