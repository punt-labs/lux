"""A markdown fault reaches error_ls once, never once per painted frame."""

from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path
from typing import TYPE_CHECKING

import imgui_bundle
import pytest
from imgui_bundle import imgui

from punt_lux.display.fenced_rows import FencedRows
from punt_lux.display.fenced_tables import FencedTable
from punt_lux.display.heading_folds import HeadingFolds
from punt_lux.display.image_downloads import ImageDownloads
from punt_lux.display.markdown_images import MarkdownImages
from punt_lux.display.markdown_links import MarkdownLinks
from punt_lux.display.markdown_reports import MarkdownReports
from punt_lux.display.markdown_texts import MarkdownTexts
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.markdown_features import MarkdownFeatures
from punt_lux.wire.model.elements.markdown_option_groups import (
    MarkdownDialect,
    MarkdownSources,
)
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from collections.abc import Iterator
    from contextlib import AbstractContextManager


class _Sink:
    def __init__(self) -> None:
        self.entries: list[tuple[str, str, str]] = []

    def __call__(self, severity: str, message: str, context: str) -> None:
        self.entries.append((severity, message, context))


_SCENE = HubScopedKey(HubId.stub(), "s")


def _reports() -> tuple[MarkdownReports, _Sink]:
    sink = _Sink()
    return MarkdownReports(sink), sink


def test_a_fault_is_recorded_the_first_time_only() -> None:
    reports, sink = _reports()
    for _ in range(5):
        reports.warn_once("a.png", "image 'a.png' not shown", "doc")
    assert sink.entries == [("warning", "image 'a.png' not shown", "markdown:doc")]


def test_the_same_fault_for_another_element_is_recorded_again() -> None:
    reports, sink = _reports()
    reports.warn_once("a.png", "m", "one")
    reports.warn_once("a.png", "m", "two")
    assert [e[2] for e in sink.entries] == ["markdown:one", "markdown:two"]


def test_the_faults_remembered_are_bounded() -> None:
    reports, _ = _reports()
    for number in range(MarkdownReports.LIMIT + 50):
        reports.warn_once(str(number), "m", "doc")
    assert len(reports._seen) <= MarkdownReports.LIMIT


def test_an_error_from_a_callback_is_recorded_not_raised() -> None:
    reports, sink = _reports()

    def broken() -> str:
        raise OSError

    assert reports.attempt("doc", "loading an image", broken, "fallback") == "fallback"
    assert sink.entries == [
        ("warning", "loading an image failed: OSError", "markdown:doc")
    ]


def test_a_programming_error_in_a_callback_stays_loud() -> None:
    reports, _ = _reports()

    def broken() -> str:
        raise TypeError

    with pytest.raises(TypeError):
        reports.attempt("doc", "x", broken, "")


def test_guarding_swallows_a_fault_once_recorded() -> None:
    reports, sink = _reports()
    for _ in range(3):
        with reports.guarding("doc", "delivering a click"):
            raise ValueError
    assert len(sink.entries) == 1


# -- images -----------------------------------------------------------------


def _images(sink: _Sink) -> tuple[MarkdownImages, MarkdownLinks]:
    reports = MarkdownReports(sink)
    links = MarkdownLinks.over_desktop(sink, reports)
    return MarkdownImages(links, ImageDownloads(), reports), links


def _painting(
    links: MarkdownLinks, elem: MarkdownElement
) -> AbstractContextManager[None]:
    return links.painting(elem, _SCENE)


def test_an_image_without_a_files_root_is_recorded_once_with_the_reason() -> None:
    sink = _Sink()
    images, links = _images(sink)
    elem = MarkdownElement(id="doc", content="![x](a.png)")
    with _painting(links, elem):
        for _ in range(4):
            assert images.load("a.png") is None
    assert [e[1] for e in sink.entries] == [
        "image 'a.png' not shown: the element has no sources.files_root"
    ]


def test_an_image_url_without_the_option_is_recorded_once() -> None:
    sink = _Sink()
    images, links = _images(sink)
    elem = MarkdownElement(id="doc", content="x")
    with _painting(links, elem):
        images.load("https://example.com/a.png")
        images.load("https://example.com/a.png")
    assert [e[1] for e in sink.entries] == [
        "image URL not shown: sources.image_urls is off"
    ]


def test_which_file_an_image_names_is_worked_out_once(tmp_path: Path) -> None:
    sink = _Sink()
    images, links = _images(sink)
    elem = MarkdownElement(
        id="doc",
        content="x",
        features=MarkdownFeatures(sources=MarkdownSources(files_root=str(tmp_path))),
    )
    with _painting(links, elem):
        images.load("missing.png")
        images.load("missing.png")
    assert [e[1] for e in sink.entries] == ["markdown file 'missing.png' was not found"]


def test_an_image_written_after_it_was_missing_is_found_when_the_scene_returns(
    tmp_path: Path,
) -> None:
    images, links = _images(_Sink())
    elem = MarkdownElement(
        id="doc",
        content="x",
        features=MarkdownFeatures(sources=MarkdownSources(files_root=str(tmp_path))),
    )
    with _painting(links, elem):
        assert images._file(elem, "late.png") is None
        (tmp_path / "late.png").write_bytes(b"\x89PNG")
        found = images._file(elem, "late.png")
    assert found == tmp_path / "late.png"


def test_a_refusal_by_policy_is_kept_until_the_scene_returns(tmp_path: Path) -> None:
    images, links = _images(_Sink())
    elem = MarkdownElement(
        id="doc",
        content="x",
        features=MarkdownFeatures(sources=MarkdownSources(files_root=str(tmp_path))),
    )
    with _painting(links, elem):
        assert images._file(elem, "../x.png") is None
        assert images._file(elem, "notes.txt") is None
    assert len(images._found) == 2
    images.forget(frozenset({"doc"}))
    assert len(images._found) == 0


def test_an_embed_written_after_it_was_missing_is_read_when_the_scene_returns(
    tmp_path: Path,
) -> None:
    reports, sink = _reports()
    texts = MarkdownTexts(reports)
    target = tmp_path / "late.md"
    elem = MarkdownElement(
        id="doc",
        content=f"![[{target}]]",
        features=MarkdownFeatures(sources=MarkdownSources(files_root=str(tmp_path))),
    )
    assert "late.md" in texts.of(elem)
    target.write_text("# Arrived\n", encoding="utf-8")
    assert "Arrived" not in texts.of(elem)
    texts.forget(frozenset({"doc"}))
    reports.forget(frozenset({"doc"}))
    assert "Arrived" in texts.of(elem)
    assert len([e for e in sink.entries if "late.md" in e[1]]) == 1


def test_a_returning_scene_lets_a_fault_be_recorded_again() -> None:
    reports, sink = _reports()
    reports.warn_once("a.png", "m", "doc")
    reports.warn_once("a.png", "m", "other")
    reports.forget(frozenset({"doc"}))
    reports.warn_once("a.png", "m", "doc")
    reports.warn_once("a.png", "m", "other")
    assert [e[2] for e in sink.entries] == [
        "markdown:doc",
        "markdown:other",
        "markdown:doc",
    ]


# -- embeds and fenced blocks -------------------------------------------------


def test_embeds_are_read_once_per_content(tmp_path: Path) -> None:
    (tmp_path / "part.md").write_text("# Part\n", encoding="utf-8")
    reports, sink = _reports()
    texts = MarkdownTexts(reports)
    elem = MarkdownElement(
        id="doc",
        content=f"![[{tmp_path / 'part.md'}]]\n\n![[{tmp_path / 'gone.md'}]]",
        features=MarkdownFeatures(sources=MarkdownSources(files_root=str(tmp_path))),
    )
    first = texts.of(elem)
    (tmp_path / "part.md").write_text("# Changed\n", encoding="utf-8")
    assert texts.of(elem) == first
    assert "# Part" in first
    assert len([e for e in sink.entries if "gone.md" in e[1]]) == 1


def test_a_changed_source_resolves_again() -> None:
    reports, _ = _reports()
    texts = MarkdownTexts(reports)
    old = MarkdownElement(id="doc", content="  a")
    new = MarkdownElement(id="doc", content="  b")
    assert (texts.of(old), texts.of(new)) == ("a", "b")


def test_the_text_table_is_bounded() -> None:
    reports, _ = _reports()
    texts = MarkdownTexts(reports)
    for number in range(MarkdownTexts.LIMIT + 10):
        texts.of(MarkdownElement(id=f"e{number}", content="x"))
    assert len(texts._made) <= MarkdownTexts.LIMIT


@pytest.fixture
def imgui_frame() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(800.0, 600.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    imgui.new_frame()
    imgui.begin("t")
    yield
    imgui.end()
    imgui.end_frame()
    imgui.destroy_context()


class _Support:
    """A fenced table's host, recording what it is told."""

    def __init__(self, broken: list[tuple[str, str]]) -> None:
        self._broken = broken

    def broken(self, kind: str, block_id: str) -> None:
        self._broken.append((kind, block_id))

    def guarding(self) -> AbstractContextManager[None]:
        return nullcontext()

    def bold_face(self) -> imgui_bundle.rich_md.SizedFont:
        # rich_md's faces exist only once its renderer is initialised; the
        # frame's own face stands in for the bold one.
        face = imgui_bundle.rich_md.SizedFont()
        face.font = imgui.get_font()
        face.size = imgui.get_font_size()
        return face


_TOO_BIG = "a," + "x" * 200_000 + "\n"


def test_a_csv_that_does_not_parse_is_reported_once_and_parsed_once(
    imgui_frame: None,
) -> None:
    broken: list[tuple[str, str]] = []
    draw = FencedTable.drawing("csv", _Support(broken))
    for _ in range(4):
        draw(_TOO_BIG)
    assert [kind for kind, _ in broken] == ["csv"]


def test_a_source_that_does_not_parse_is_marked_broken() -> None:
    assert FencedRows(_TOO_BIG, "csv").is_broken


def test_the_parsed_tables_are_bounded(imgui_frame: None) -> None:
    broken: list[tuple[str, str]] = []
    draw = FencedTable.drawing("csv", _Support(broken))
    for number in range(FencedTable.KEPT + 10):
        draw(f"a\n{number}\n")
    assert broken == []


def test_a_row_longer_than_the_header_is_cut_to_the_header() -> None:
    rows = FencedRows("name,age\nSmith, John,41\nAda,36,\n", "csv")
    assert rows.body() == [["Smith", "John"], ["Ada", "36"]]


def test_a_row_longer_than_the_header_draws_and_raises_nothing(
    imgui_frame: None,
) -> None:
    broken: list[tuple[str, str]] = []
    draw = FencedTable.drawing("csv", _Support(broken))
    draw("name,age\nSmith, John,41\nAda,36,\n")
    assert broken == []


def test_a_numeric_column_is_known_and_weighted_by_its_widest_cell() -> None:
    rows = FencedRows("name,age\nAda,36\nGrace Hopper,85\n", "csv")
    assert [rows.is_numeric(0), rows.is_numeric(1)] == [False, True]
    assert (rows.weight(0), rows.weight(1)) == (len("Grace Hopper"), len("age"))


def test_a_source_that_parses_is_not_reported() -> None:
    table = FencedRows("a,b\n1,2\n", "csv")
    assert (table.is_broken, table.columns) == (False, 2)


def test_headings_fold_once_per_block() -> None:
    folds = HeadingFolds()
    folded = MarkdownElement(
        id="doc",
        content="# a",
        features=MarkdownFeatures(dialect=MarkdownDialect(headings="folded")),
    )
    plain = MarkdownElement(id="p", content="# a")
    assert [folds.is_due(folded), folds.is_due(folded), folds.is_due(plain)] == [
        True,
        False,
        False,
    ]


def test_an_embed_without_a_files_root_stays_literal_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "secret.md").write_text("TOP SECRET\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    reports, _ = _reports()
    text = "![[secret.md]]\n\n- ![[secret.md]]"
    assert MarkdownTexts(reports).of(MarkdownElement(id="d", content=text)) == text


def test_a_row_shorter_than_the_header_is_padded() -> None:
    assert FencedRows("a,b,c\n1\n", "csv").body() == [["1", "", ""]]


def test_csv_cells_are_trimmed_of_surrounding_whitespace() -> None:
    rows = FencedRows("name, age\nAda, 41\n", "csv")
    assert rows.is_numeric(1)
