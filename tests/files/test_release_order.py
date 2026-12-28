"""The release publishes Files after the client it pins and before Lux."""

from __future__ import annotations

import re
from pathlib import Path

_WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/release.yml"


def _before(job: str) -> set[str]:
    """Return every job that must succeed before ``job`` starts."""
    # A job is a key two spaces in; its body runs to the next one.
    text = _WORKFLOW.read_text().split("\njobs:\n", 1)[1]
    parts = re.split(r"^  ([\w-]+):\n", text, flags=re.MULTILINE)
    jobs = dict(zip(parts[1::2], parts[2::2], strict=True))
    needs = re.search(r"^    needs: (.+)$", jobs[job], flags=re.MULTILINE)
    direct = re.findall(r"[\w-]+", needs[1]) if needs else []
    return set(direct).union(*(_before(one) for one in direct))


def test_testpypi_takes_files_between_the_client_and_lux() -> None:
    assert "publish-client-testpypi" in _before("publish-files-testpypi")
    assert "publish-files-testpypi" in _before("testpypi")


def test_pypi_takes_files_between_the_client_and_lux() -> None:
    assert {"publish-client", "test-install-files"} <= _before("publish-files")
    assert "publish-files" in _before("pypi")


def test_the_built_files_distribution_is_uploaded() -> None:
    assert "path: dist/punt_lux_files-*" in _WORKFLOW.read_text()
