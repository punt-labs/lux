"""Markdown reads a file or opens a connection only when its element says so."""

from __future__ import annotations

from pathlib import Path

import pytest

from punt_lux.display.image_downloads import ImageDownloads
from punt_lux.display.markdown_files import MarkdownFiles


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "chart.png").write_bytes(b"\x89PNG")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "deep.jpg").write_bytes(b"jpg")
    (tmp_path / "intro.md").write_text("# Intro\n", encoding="utf-8")
    (tmp_path / "notes.py").write_text("secret = 1\n", encoding="utf-8")
    return tmp_path


def test_an_image_below_the_root_is_found(root: Path) -> None:
    assert MarkdownFiles(str(root)).image("sub/deep.jpg") == root / "sub" / "deep.jpg"


def test_an_image_outside_the_root_is_refused(root: Path) -> None:
    assert MarkdownFiles(str(root / "sub")).image("../chart.png") is None


def test_an_absolute_path_is_refused(root: Path) -> None:
    assert MarkdownFiles(str(root / "sub")).image(str(root / "chart.png")) is None


def test_a_symlink_out_of_the_root_is_refused(
    root: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    outside = tmp_path_factory.mktemp("outside")
    (outside / "x.png").write_bytes(b"png")
    (root / "sub" / "link.png").symlink_to(outside / "x.png")
    assert MarkdownFiles(str(root)).image("sub/link.png") is None


def test_a_file_that_is_not_an_image_is_refused(root: Path) -> None:
    assert MarkdownFiles(str(root)).image("notes.py") is None


def test_a_missing_image_is_refused(root: Path) -> None:
    assert MarkdownFiles(str(root)).image("nope.png") is None


def test_an_oversized_image_is_refused(root: Path) -> None:
    (root / "big.png").write_bytes(b"0" * (MarkdownFiles.MAX_BYTES + 1))
    assert MarkdownFiles(str(root)).image("big.png") is None


def test_a_markdown_embed_below_the_root_is_read(root: Path) -> None:
    assert MarkdownFiles(str(root)).text(str(root / "intro.md")) == "# Intro\n"


def test_an_embed_of_another_file_type_is_refused(root: Path) -> None:
    assert MarkdownFiles(str(root)).text(str(root / "notes.py")) is None


def test_an_embed_outside_the_root_is_refused(root: Path) -> None:
    assert MarkdownFiles(str(root / "sub")).text(str(root / "intro.md")) is None


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/a.png",
        "http://127.0.0.1/a.png",
        "http://localhost/a.png",
        "http://[::1]/a.png",
        "http://10.0.0.5/a.png",
        "http://169.254.169.254/latest",
    ],
)
def test_a_download_of_a_non_public_or_non_web_url_fails_without_connecting(
    url: str,
) -> None:
    with pytest.raises(ValueError, match=r"only http|not a public"):
        ImageDownloads.fetch(url)


def test_a_refused_download_says_image_downloads_are_off() -> None:
    result = ImageDownloads().refuse()
    assert "off for this element" in result.error_message
