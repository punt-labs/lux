"""Every read stays below one root, and a refusal says why in the words shown."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from punt_lux.kernel.read_refusal import ReadRefusalError
from punt_lux.kernel.rooted_files import RootedFiles

LIMIT = 1_000


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    return path


@pytest.fixture
def root(tmp_path: Path, home: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    (repo / "docs" / "guide.md").write_text("guide", encoding="utf-8")
    (repo / "docs" / "my page.md").write_text("spaced", encoding="utf-8")
    (repo / "README.md").write_text("readme", encoding="utf-8")
    (repo / ".env").write_text("SECRET", encoding="utf-8")
    (repo / ".git").mkdir()
    (repo / ".git" / "config").write_text("config", encoding="utf-8")
    (tmp_path / "secret.md").write_text("outside", encoding="utf-8")
    return repo


def _words(files: RootedFiles, href: str) -> str:
    with pytest.raises(ReadRefusalError) as refused:
        files.linked(href).read(LIMIT)
    return str(refused.value)


@pytest.mark.parametrize(
    ("href", "name"),
    [
        ("../secret.md", "../secret.md"),
        ("docs/../../secret.md", "docs/../../secret.md"),
        ("%2e%2e/secret.md", "../secret.md"),
        ("..%2Fsecret.md", "../secret.md"),
        ("/etc/hostname", "/etc/hostname"),
        ("%2Fetc/hostname", "/etc/hostname"),
        ("file:///etc/hostname", "file:///etc/hostname"),
        ("FILE:README.md", "FILE:README.md"),
    ],
)
def test_a_request_that_leaves_the_root_is_refused(
    root: Path, href: str, name: str
) -> None:
    assert _words(RootedFiles(root), href) == (
        f"Not opened: {name} is outside this repository."
    )


def test_a_zero_byte_is_refused(root: Path) -> None:
    assert _words(RootedFiles(root), "README.md%00.png") == (
        "Not opened: the name holds a zero byte."
    )


def test_a_name_is_decoded_once(root: Path) -> None:
    assert _words(RootedFiles(root), "%252e%252e/secret.md") == (
        "Not opened: %2e%2e/secret.md does not exist."
    )


def test_a_link_loses_its_query_and_fragment(root: Path) -> None:
    files = RootedFiles(root)
    assert files.linked("docs/my%20page.md?plain=1#top").read(LIMIT) == b"spaced"


def test_a_dot_dot_that_stays_inside_is_read(root: Path) -> None:
    files = RootedFiles(root, base="docs")
    assert files.linked("../README.md").read(LIMIT) == b"readme"


@pytest.mark.parametrize("target", ["../secret.md", ".."])
def test_a_symlink_out_is_refused(root: Path, target: str) -> None:
    (root / "out").symlink_to(target)
    assert _words(RootedFiles(root), "out") == (
        "Not opened: out points outside this repository."
    )


def test_a_symlink_that_stays_inside_is_read(root: Path) -> None:
    (root / "guide").symlink_to("docs/guide.md")
    assert RootedFiles(root).linked("guide").read(LIMIT) == b"guide"


@pytest.mark.parametrize("href", [".env", ".git/config", "docs/../.env", "%2eenv"])
def test_a_hidden_segment_is_refused_when_hidden_files_are_off(
    root: Path, href: str
) -> None:
    assert _words(RootedFiles(root, hidden=False), href).endswith(" is hidden.")


def test_a_hidden_folder_is_reached_only_from_a_document_in_it(root: Path) -> None:
    assert _words(RootedFiles(root, hidden=False), ".git/config").endswith(" hidden.")
    assert RootedFiles(root, hidden=False, base=".git").named("config").path.is_file()


def test_a_link_to_a_hidden_file_is_refused(root: Path) -> None:
    (root / "settings").symlink_to(".env")
    assert _words(RootedFiles(root, hidden=False), "settings") == (
        "Not opened: settings is hidden."
    )


def test_hidden_files_are_read_by_default(root: Path) -> None:
    assert RootedFiles(root).linked(".env").read(LIMIT) == b"SECRET"


def test_a_missing_file_is_refused(root: Path) -> None:
    assert _words(RootedFiles(root), "docs/x.md") == (
        "Not opened: docs/x.md does not exist."
    )


def test_a_file_used_as_a_folder_does_not_exist(root: Path) -> None:
    assert _words(RootedFiles(root), "README.md/x") == (
        "Not opened: README.md/x does not exist."
    )


def test_a_file_without_read_permission_is_refused(root: Path) -> None:
    if os.geteuid() == 0:
        pytest.skip(reason="root reads any file, so no mode can deny it")
    (root / "README.md").chmod(0)
    assert _words(RootedFiles(root), "README.md") == "Not opened: permission denied."


def test_a_fifo_is_refused_without_hanging(root: Path) -> None:
    os.mkfifo(root / "pipe")
    assert _words(RootedFiles(root), "pipe") == "Not opened: pipe is not a file."


def test_a_folder_is_not_read_as_a_file(root: Path) -> None:
    assert _words(RootedFiles(root), "docs") == "Not opened: docs is not a file."


def test_a_folder_link_is_accepted(root: Path) -> None:
    RootedFiles(root).linked("docs/").require_folder()


def test_a_folder_link_to_a_file_is_refused(root: Path) -> None:
    with pytest.raises(ReadRefusalError, match=r"README\.md is not a folder"):
        RootedFiles(root).linked("README.md").require_folder()


def test_a_file_over_the_limit_is_refused_with_its_size(root: Path) -> None:
    (root / "big.md").write_bytes(b"0" * 3_200_000)
    assert _words(RootedFiles(root), "big.md") == "3.2 MB: too large to show."


def test_a_root_that_holds_the_home_directory_reads_nothing(
    tmp_path: Path, root: Path
) -> None:
    assert _words(RootedFiles(tmp_path), "secret.md") == (
        "Not opened: the folder holds the home directory."
    )


@pytest.mark.parametrize("swapped", ["docs", "docs/guide.md"])
def test_a_component_swapped_between_resolve_and_open_is_refused(
    root: Path, tmp_path: Path, swapped: str
) -> None:
    (tmp_path / "guide.md").write_text("outside", encoding="utf-8")
    found = RootedFiles(root).linked("docs/guide.md")
    target = root / swapped
    target.rename(tmp_path / "moved")
    target.symlink_to(tmp_path if target.name == "docs" else tmp_path / "guide.md")
    with pytest.raises(ReadRefusalError) as refused:
        found.read(LIMIT)
    assert str(refused.value) == (
        "Not opened: docs/guide.md points outside this repository."
    )


def test_a_host_path_below_the_root_is_found(root: Path) -> None:
    found = RootedFiles(root).at(root / "docs" / "guide.md")
    assert found.path == root / "docs" / "guide.md"


def test_a_host_path_outside_the_root_is_refused(root: Path, tmp_path: Path) -> None:
    with pytest.raises(ReadRefusalError) as refused:
        RootedFiles(root).at(tmp_path / "secret.md")
    assert refused.value.reason == "outside"


@pytest.fixture
def hidden_folder(root: Path) -> Path:
    for name in (".tmp/sub/chart.png", ".tmp/other.md", ".other/y.md", ".env"):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
    return root


@pytest.mark.parametrize("href", ["other.md", "sub/chart.png", "../.tmp/../.env"])
def test_a_link_is_judged_by_what_it_adds_to_a_hidden_folder(
    hidden_folder: Path, href: str
) -> None:
    files = RootedFiles(hidden_folder, hidden=False, base=".tmp")

    if href.endswith(".env"):
        assert _words(files, href).endswith(" is hidden.")
    else:
        assert files.linked(href).path == hidden_folder.resolve() / ".tmp" / href


@pytest.mark.parametrize("href", ["../.env", "../.other/y.md", ".config", "up"])
def test_a_hidden_name_outside_the_hidden_folder_is_refused(
    hidden_folder: Path, href: str
) -> None:
    (hidden_folder / ".tmp/.config").write_text("x")
    (hidden_folder / ".tmp/up").symlink_to("../.env")

    files = RootedFiles(hidden_folder, hidden=False, base=".tmp")

    assert _words(files, href) == f"Not opened: {href} is hidden."
