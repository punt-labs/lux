"""The daemon finds git with the ``PATH`` a login service is given."""

from __future__ import annotations

from pathlib import Path

import pytest

from punt_lux_files.git_listing import GitListing
from tests.files.conftest import Write


@pytest.mark.parametrize(
    "path",
    ["/usr/bin:/bin:/usr/sbin:/sbin", None],
    ids=["launchd-default", "no-path-at-all"],
)
def test_git_is_found(
    repo: Path, write: Write, monkeypatch: pytest.MonkeyPatch, path: str | None
) -> None:
    write("README.md", "# hi\n")
    if path is None:
        monkeypatch.delenv("PATH")
    else:
        monkeypatch.setenv("PATH", path)

    listing = GitListing.of(repo)

    assert listing.paths == ("README.md",)
    assert listing.problem == ""
