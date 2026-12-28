"""``sources.hidden`` and ``sources.base`` decide what images and embeds reach."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.display.image_downloads import ImageDownloads
from punt_lux.display.markdown_images import MarkdownImages
from punt_lux.display.markdown_links import MarkdownLinks
from punt_lux.display.markdown_reports import MarkdownReports
from punt_lux.display.markdown_texts import MarkdownTexts
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.markdown_features import MarkdownFeatures
from punt_lux.wire.model.elements.markdown_option_groups import MarkdownSources

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    (repo / ".tmp").mkdir()
    (repo / "docs" / "picture.png").write_bytes(b"png")
    (repo / "docs" / "part.md").write_text("PART", encoding="utf-8")
    (repo / "top.md").write_text("TOP", encoding="utf-8")
    (repo / ".tmp" / "shot.png").write_bytes(b"png")
    (repo / ".tmp" / "notes.md").write_text("NOTES", encoding="utf-8")
    return repo


def _ignore(_severity: str, _message: str, _context: str) -> None:
    return None


def _reports() -> MarkdownReports:
    return MarkdownReports(_ignore)


def _element(
    root: Path, content: str = "", *, hidden: bool = True, base: str = ""
) -> MarkdownElement:
    sources = MarkdownSources(files_root=str(root), hidden=hidden, base=base)
    return MarkdownElement(
        id="doc", content=content, features=MarkdownFeatures(sources=sources)
    )


def _image(elem: MarkdownElement, name: str) -> Path | None:
    reports = _reports()
    links = MarkdownLinks.over_desktop(_ignore, reports)
    images = MarkdownImages(links, ImageDownloads(), reports)
    return images._file(elem, name)


def test_a_hidden_image_is_allowed_by_default(root: Path) -> None:
    assert _image(_element(root), ".tmp/shot.png") == root / ".tmp" / "shot.png"


def test_a_hidden_image_is_refused_when_hidden_is_off(root: Path) -> None:
    assert _image(_element(root, hidden=False), ".tmp/shot.png") is None


def test_a_hidden_embed_is_allowed_by_default(root: Path) -> None:
    elem = _element(root, "![[.tmp/notes.md]]")
    assert "NOTES" in MarkdownTexts(_reports()).of(elem)


def test_a_hidden_embed_is_refused_when_hidden_is_off(root: Path) -> None:
    elem = _element(root, "![[.tmp/notes.md]]", hidden=False)
    assert "NOTES" not in MarkdownTexts(_reports()).of(elem)


def test_an_image_resolves_from_the_base(root: Path) -> None:
    found = _image(_element(root, base="docs"), "picture.png")
    assert found == root / "docs" / "picture.png"


def test_an_embed_resolves_from_the_base(root: Path) -> None:
    elem = _element(root, "![[part.md]]", base="docs")
    assert "PART" in MarkdownTexts(_reports()).of(elem)


def test_an_embed_may_climb_from_the_base_within_the_root(root: Path) -> None:
    elem = _element(root, "![[../top.md]]", base="docs")
    assert "TOP" in MarkdownTexts(_reports()).of(elem)


def test_a_changed_base_reads_again(root: Path) -> None:
    texts = MarkdownTexts(_reports())
    texts.of(_element(root, "![[part.md]]"))
    assert "PART" in texts.of(_element(root, "![[part.md]]", base="docs"))


def test_the_two_options_cross_the_wire(root: Path) -> None:
    elem = _element(root, hidden=False, base="docs")
    assert MarkdownElement.from_dict(elem.to_dict()).features == elem.features


@pytest.mark.parametrize("base", ["/docs", "..", "docs/../..", "a\x00b"])
def test_a_base_that_is_not_below_the_root_is_refused(base: str) -> None:
    with pytest.raises(ValueError, match=r"sources\.base"):
        MarkdownSources(base=base)


def test_hidden_must_be_a_boolean() -> None:
    with pytest.raises(ValueError, match=r"sources\.hidden"):
        MarkdownSources.from_wire({"hidden": "no"})
