"""The commit-on-idle model gate: the corrected model passes, each variant fails."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT = _ROOT / "scripts" / "models" / "verify_commit_on_idle_model.sh"
_VARIANTS = _ROOT / "docs" / "specs" / "commit_on_idle_variants"
_MODEL = _ROOT / "docs" / "specs" / "commit_on_idle_reconciliation.tex"
_SAFE = (
    "printf 'No counter-example found. ALL states visited.\\n'\n"
    "printf '! Total Errors: 0, Warnings: 0\\n'\n"
)
_WITNESS = (
    "printf 'Found GOAL in state id 3\\n'\n"
    "printf '! Total Errors: 1, Warnings: 0\\n! goal_found\\n'\n"
)
_CTL_VARIANTS = (
    "no_drain",
    "idle_needs_last",
    "idle_no_increment",
    "idle_keeps_display",
)


def _probcli(*, safe: str, witness: str, ctl_variant: str, ctl_model: str) -> str:
    """Return a stub probcli: a goal is found only where the model should find it."""
    ctl_names = "|".join(f"./{name}.tex" for name in _CTL_VARIANTS)
    return (
        "#!/bin/sh\n"
        "printf 'States analysed: 3\\n'\n"
        'case " $* " in *" -ctlformula "*)\n'
        f'  case "$1" in {ctl_names}) '
        f"{ctl_variant};; *) {ctl_model};; esac\n"
        "  exit 0;;\n"
        "esac\n"
        'case " $* " in *" -goal "*) ;; *) '
        f"{safe}; exit 0;; esac\n"
        'case "$1" in ./commit_on_idle_reconciliation.tex)\n'
        '  case " $* " in *" hq=[] & q/=[] "*) '
        f"{witness};; *) {safe};; esac;;\n"
        f"*) {witness};;\n"
        "esac\n"
    )


def _run(
    tmp_path: Path,
    *,
    safe: str = _SAFE,
    witness: str = _WITNESS,
    ctl_variant: str = "echo 'Formula FALSE.'",
    ctl_model: str = "echo 'CTL Formula TRUE.'",
    fuzz_exists: bool = True,
) -> subprocess.CompletedProcess[str]:
    fuzz = tmp_path / "fuzz"
    prob = tmp_path / "probcli"
    if fuzz_exists:
        fuzz.write_text("#!/bin/sh\nexit 0\n")
        fuzz.chmod(0o755)
    prob.write_text(
        _probcli(
            safe=safe.replace("\n", "; ").rstrip("; "),
            witness=witness.replace("\n", "; ").rstrip("; "),
            ctl_variant=ctl_variant,
            ctl_model=ctl_model,
        )
    )
    prob.chmod(0o755)
    return subprocess.run(
        [shutil.which("bash") or "/bin/bash", str(_SCRIPT)],
        cwd=_ROOT,
        env={
            **os.environ,
            "FUZZ": str(fuzz),
            "PROBCLI": str(prob),
            "MODEL_OUTPUT_DIR": str(tmp_path / "model-logs"),
        },
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_corrected_model_and_every_variant_pass(tmp_path: Path) -> None:
    result = _run(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("-fidelity ") == 11
    assert "PASS: all commit-on-idle model checks" in result.stdout


def test_every_variant_patch_applies_and_is_checked_by_the_script(
    tmp_path: Path,
) -> None:
    script = _SCRIPT.read_text(encoding="utf-8")
    patches = sorted(_VARIANTS.glob("*.patch"))
    assert len(patches) == 11
    for patch in patches:
        out = tmp_path / f"{patch.stem}.tex"
        with patch.open("rb") as handle:
            subprocess.run(
                [
                    shutil.which("patch") or "/usr/bin/patch",
                    "-s",
                    "-o",
                    str(out),
                    str(_MODEL),
                ],
                stdin=handle,
                check=True,
                timeout=15,
            )
        assert out.read_text(encoding="utf-8") != _MODEL.read_text(encoding="utf-8")
        assert f"/{patch.stem}.tex" in script


def test_a_variant_without_a_witness_fails(tmp_path: Path) -> None:
    result = _run(tmp_path, witness=_SAFE)
    assert result.returncode != 0
    assert "model-stuck-2 expected defect witness" in result.stderr


@pytest.mark.parametrize(
    "report",
    [
        "! Total Errors: 2, Warnings: 0\n",
        "! Total Errors: 0, Warnings: 0\n! Total Errors: 2, Warnings: 0\n",
        "Finished model_check (errors=2, warnings=0, expected_errors=0)\n",
        "",
    ],
    ids=["total", "total-after-zero", "finished", "no-count"],
)
def test_a_safe_model_whose_run_reports_errors_fails(
    tmp_path: Path, report: str
) -> None:
    safe = "printf 'No counter-example found. ALL states visited.\\n'\n" + "".join(
        f"printf '{line}\\n'\n" for line in report.splitlines()
    )
    result = _run(tmp_path, safe=safe)
    assert result.returncode != 0
    assert "incomplete or unsafe" in result.stderr


def test_a_witness_run_reporting_extra_errors_fails(tmp_path: Path) -> None:
    witness = (
        "printf 'Found GOAL in state id 3\\n'\n"
        "printf '! Total Errors: 2, Warnings: 0\\n! goal_found\\n'\n"
    )
    result = _run(tmp_path, witness=witness)
    assert result.returncode != 0
    assert "expected defect witness" in result.stderr


def test_a_drain_variant_whose_formula_holds_fails(tmp_path: Path) -> None:
    result = _run(tmp_path, ctl_variant="echo 'CTL Formula TRUE.'")
    assert result.returncode != 0
    assert "no-drain-fidelity expected formula false" in result.stderr


def test_a_corrected_model_whose_formula_fails_is_an_error(tmp_path: Path) -> None:
    result = _run(tmp_path, ctl_model="echo 'Formula FALSE.'")
    assert result.returncode != 0
    assert "model-drain-2 expected formula true" in result.stderr


@pytest.mark.parametrize("fuzz_exists", [False])
def test_missing_tool_is_an_error(tmp_path: Path, *, fuzz_exists: bool) -> None:
    result = _run(tmp_path, fuzz_exists=fuzz_exists)
    assert result.returncode != 0
    assert "required verification binary not found" in result.stderr
