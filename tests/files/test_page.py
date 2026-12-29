"""A path becomes the element the design gives, or the words that refuse it."""

from __future__ import annotations

import base64
import os
from pathlib import Path

import pytest

from punt_lux.wire.model.elements.image import ImageElement
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.text import TextElement
from punt_lux_files import History, LinkTarget, OpenRefusedError, Page

from .conftest import Write

_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20


def test_markdown_reads_pictures_from_its_folder(repo: Path, write: Write) -> None:
    write("docs/guide.md", "# Guide")
    element = Page.read(repo, "docs/guide.md").element
    assert isinstance(element, MarkdownElement)
    sources = element.features.sources
    assert (element.content, sources.files_root, sources.hidden, sources.base) == (
        "# Guide",
        str(repo),
        False,
        "docs",
    )
    assert element.features.document is not None
    assert element.validate() == ()


def test_source_is_fenced_past_its_longest_backtick_run(
    repo: Path, write: Write
) -> None:
    write("a.py", 'x = "````"\n')
    element = Page.read(repo, "a.py").element
    assert isinstance(element, MarkdownElement)
    assert element.content == '`````python\nx = "````"\n`````'
    assert element.validate() == ()


def test_a_picture_is_sent_as_data(repo: Path, write: Write) -> None:
    write("a.png", _PNG)
    element = Page.read(repo, "a.png").element
    assert isinstance(element, ImageElement)
    assert (element.path, element.data) == (None, base64.b64encode(_PNG).decode())
    assert element.validate() == ()


@pytest.mark.parametrize(
    ("name", "content", "words"),
    [
        ("a.bin", b"a\x00b" + b"x" * 2_100_000, "Binary file, 2.1 MB."),
        ("latin.txt", b"caf\xe9", "Binary file, 4 bytes."),
        ("b.bin", b"\x00" * 12_000, "Binary file, 12 kB."),
        ("c.bin", b"\x00" * 999_900, "Binary file, 1.0 MB."),
        ("big.txt", b"x" * 1_200_000, "1.2 MB: too large to show."),
        ("big.md", b"x" * 3_200_000, "3.2 MB: too large to show."),
        ("big.png", _PNG + b"x" * 2_100_000, "2.1 MB: too large to show."),
    ],
    ids=[
        "binary",
        "not-utf8",
        "kilobytes",
        "nearly-a-megabyte",
        "big-text",
        "big-markdown",
        "big-picture",
    ],
)
def test_what_cannot_be_shown_is_named(
    repo: Path, write: Write, name: str, content: bytes, words: str
) -> None:
    write(name, content)
    element = Page.read(repo, name).element
    assert isinstance(element, TextElement)
    assert element.content == words
    assert element.validate() == ()


def test_element_id_follows_the_path(repo: Path, write: Write) -> None:
    write("a.md", "a")
    write("b.md", "b")
    first = Page.read(repo, "a.md").element.id
    assert first == Page.read(repo, "a.md").element.id
    assert first != Page.read(repo, "b.md").element.id


def test_a_link_resolves_from_the_document_folder(repo: Path, write: Write) -> None:
    write("docs/a.md", "a")
    write("docs/sub/b c.md", "b")
    target = LinkTarget.from_link(repo, "docs/a.md", "sub/b%20c.md#part")
    assert (target.path, target.is_folder) == ("docs/sub/b c.md", False)


def test_a_link_to_a_folder(repo: Path, write: Write) -> None:
    write("docs/a.md", "a")
    target = LinkTarget.from_link(repo, "docs/a.md", "../docs/")
    assert (target.path, target.is_folder) == ("docs", True)


@pytest.mark.parametrize(
    ("href", "words"),
    [
        ("../x", "Not opened: ../x is outside this repository."),
        ("out", "Not opened: out points outside this repository."),
        (".env", "Not opened: .env is hidden."),
        ("docs/x.md", "Not opened: docs/x.md does not exist."),
        ("x%0A%E2%80%AEy", "Not opened: xy does not exist."),
    ],
)
def test_a_refused_link_leaves_history_where_it_was(
    repo: Path, write: Write, tmp_path: Path, href: str, words: str
) -> None:
    write("README.md", "r")
    write(".env", "secret")
    (tmp_path / "secret").write_text("s")
    (repo / "out").symlink_to(tmp_path / "secret")
    history = History().visit("README.md")
    with pytest.raises(OpenRefusedError) as refused:
        target = LinkTarget.from_link(repo, history.current, href)
        history = history.visit(Page.read(repo, target.path).path)
    assert str(refused.value) == words
    assert history == History().visit("README.md")


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every folder")
def test_a_link_into_a_locked_folder_says_permission_denied(
    repo: Path, write: Write
) -> None:
    write("locked/x.md", "x")
    (repo / "locked").chmod(0)
    try:
        with pytest.raises(OpenRefusedError) as refused:
            target = LinkTarget.from_link(repo, "README.md", "locked/x.md")
            Page.read(repo, target.path)
    finally:
        (repo / "locked").chmod(0o700)
    assert str(refused.value) == "Not opened: permission denied."


@pytest.mark.parametrize(
    ("name", "shown"),
    [("a.md", "# Title"), ("a.py", "```python\n# Title\n```")],
)
def test_a_byte_order_mark_is_dropped(
    repo: Path, write: Write, name: str, shown: str
) -> None:
    write(name, b"\xef\xbb\xbf# Title")
    element = Page.read(repo, name).element
    assert isinstance(element, MarkdownElement)
    assert element.content == shown


def test_a_chosen_link_to_a_folder_opens_the_real_one(repo: Path, write: Write) -> None:
    write("docs/a.md", "a")
    (repo / "latest").symlink_to("docs")
    assert LinkTarget.from_path(repo, "latest") == LinkTarget("docs", is_folder=True)


def test_a_chosen_name_is_not_decoded(repo: Path, write: Write) -> None:
    write("a%20b.md", "a")
    assert LinkTarget.from_path(repo, "a%20b.md").path == "a%20b.md"


def test_a_chosen_link_to_an_outside_folder_is_refused(
    repo: Path, tmp_path: Path
) -> None:
    (tmp_path / "elsewhere").mkdir()
    (repo / "out").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(OpenRefusedError) as refused:
        LinkTarget.from_path(repo, "out")
    assert str(refused.value) == "Not opened: out points outside this repository."


@pytest.mark.parametrize(
    ("href", "words"),
    [
        ("../x", "Not opened: ../x is outside this folder."),
        ("out", "Not opened: out points outside this folder."),
    ],
)
def test_a_plain_folder_is_not_called_a_repository(
    tmp_path: Path, href: str, words: str
) -> None:
    folder = tmp_path / "notes"
    folder.mkdir()
    (tmp_path / "secret").write_text("s")
    (folder / "out").symlink_to(tmp_path / "secret")

    with pytest.raises(OpenRefusedError) as refused:
        LinkTarget.from_link(folder, "a.md", href)

    assert str(refused.value) == words
