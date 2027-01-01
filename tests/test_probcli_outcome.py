"""Classify logs with ``scripts/models/probcli_outcome.sh`` without running ProB."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

_SCRIPT = (
    Path(__file__).resolve().parent.parent / "scripts" / "models" / "probcli_outcome.sh"
)
_BASH = shutil.which("bash") or "/bin/bash"
# macOS keeps both only under /usr/bin, so neither path can be written down.
_TRUE = shutil.which("true") or "/usr/bin/true"
_FALSE = shutil.which("false") or "/usr/bin/false"

_GOAL_FOUND = """\
% Runtime to FINALISE SETUP_CONSTANTS: 0 ms (walltime: 0 ms)
Found GOAL in state id 4

Model checking time: 131 ms (143 ms walltime)
States analysed: 5
Transitions fired: 25
*** COUNTER EXAMPLE FOUND ***

goal_found
*** TRACE (length=3):
 1: SETUP_CONSTANTS(cap=2)


! *** error occurred ***
! goal_found
! Total Errors: 1, Warnings:0
"""

_NO_GOAL = """\
% Runtime to FINALISE SETUP_CONSTANTS: 0 ms (walltime: 0 ms)

ALL OPERATIONS COVERED
% Model checking finished, all open states visited
Model checking time: 1534 ms (1552 ms walltime)
States analysed: 4313
Transitions fired: 19570
No counter example found. ALL states visited.
"""

_NO_GOAL_WITH_WARNING = (
    _NO_GOAL + "! *** warning: something the model checker complained about ***\n"
    "! Total Errors: 0, Warnings: 1\n"
)

_GOAL_FOUND_WITH_ANOTHER_ERROR = (
    _GOAL_FOUND + "! *** error occurred ***\n! type error in the goal\n"
)

_PARTIAL_SEARCH = """\
Model checking time: 10 ms
States analysed: 5
Timeout occurred
"""


def _classify(log: str, tmp_path: Path) -> str:
    path = tmp_path / "probcli.log"
    path.write_text(log)
    result = subprocess.run(
        [_BASH, "-c", 'source "$1"; prob_outcome "$2"', "_", str(_SCRIPT), str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


@pytest.mark.parametrize(
    ("log", "expected"),
    [
        pytest.param(_GOAL_FOUND, "goal-found", id="goal-found"),
        pytest.param(_NO_GOAL, "no-goal", id="no-goal"),
        pytest.param(_NO_GOAL_WITH_WARNING, "invalid", id="no-goal-with-a-warning"),
        pytest.param(
            _GOAL_FOUND_WITH_ANOTHER_ERROR, "invalid", id="goal-found-plus-an-error"
        ),
        pytest.param(_PARTIAL_SEARCH, "invalid", id="partial-search"),
        pytest.param("", "invalid", id="empty-log"),
        pytest.param("garbage \x00 not a probcli log\n", "invalid", id="malformed"),
    ],
)
def test_a_probcli_log_is_classified(log: str, expected: str, tmp_path: Path) -> None:
    assert _classify(log, tmp_path) == expected


_VERIFIER = _SCRIPT.parent / "verify_topic_recv_wait_model.sh"


def _run_verifier(fuzz: str, scratch: Path) -> subprocess.CompletedProcess[str]:
    # PROBCLI is any executable: the run stops at the fuzz step, before ProB runs.
    return subprocess.run(
        [_BASH, str(_VERIFIER)],
        capture_output=True,
        text=True,
        check=False,
        env={
            "PATH": "/usr/bin:/bin",
            "PROBCLI": _TRUE,
            "FUZZ": fuzz,
            "MODEL_LOG_ROOT": str(scratch),
        },
    )


def test_the_verifier_says_so_when_fuzz_is_missing(tmp_path: Path) -> None:
    result = _run_verifier("/nonexistent/fuzz", tmp_path)

    assert result.returncode == 1
    assert "fuzz not found" in result.stderr


def test_the_verifier_prints_the_fuzz_log_when_a_model_does_not_type_check(
    tmp_path: Path,
) -> None:
    result = _run_verifier(_FALSE, tmp_path)

    assert result.returncode == 1
    assert "FAIL: fuzz rejected docs/specs/topic_recv_wait.tex" in result.stderr


def test_the_verifier_keeps_its_logs_under_the_scratch_root(tmp_path: Path) -> None:
    _run_verifier(_FALSE, tmp_path)

    assert list(tmp_path.glob("topic-recv-wait-model.*/fuzz-*.log"))


def test_prob_expect_fails_with_the_log_on_a_mismatch(tmp_path: Path) -> None:
    path = tmp_path / "probcli.log"
    path.write_text(_NO_GOAL)

    result = subprocess.run(
        [
            _BASH,
            "-c",
            'source "$1"; prob_expect "$2" goal-found "the label"',
            "_",
            str(_SCRIPT),
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert "FAIL: the label: expected goal-found, found no-goal" in result.stderr
    assert "ALL states visited" in result.stderr
