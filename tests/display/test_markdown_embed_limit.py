"""A block may cause a bounded number of embed expansions, however small its files."""

from __future__ import annotations

import itertools
import time
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.markdown_reports import MarkdownReports
from punt_lux.display.markdown_texts import MarkdownTexts
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.markdown_features import MarkdownFeatures
from punt_lux.wire.model.elements.markdown_option_groups import MarkdownSources

if TYPE_CHECKING:
    from collections.abc import Mapping

_CHAIN = ("a", "b", "c", "d", "e", "f", "g")


def _element(root: Path, content: str) -> MarkdownElement:
    sources = MarkdownSources(files_root=str(root))
    return MarkdownElement(
        id="doc", content=content, features=MarkdownFeatures(sources=sources)
    )


def _painted(
    root: Path, content: str, files: Mapping[str, str]
) -> tuple[str, list[str]]:
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf-8")
    said: list[str] = []
    reports = MarkdownReports(lambda _severity, message, _context: said.append(message))
    texts = MarkdownTexts(reports)
    elem = _element(root, content)
    texts.of(elem)
    return texts.of(elem), said


def _fanned(fan: int) -> dict[str, str]:
    files = {
        f"{here}.md": f"![[{there}.md]]\n\n" * fan
        for here, there in itertools.pairwise(_CHAIN)
    }
    return files | {"g.md": "LEAF\n"}


def _sections(fan: int) -> str:
    """One file whose sections each embed the next one ``fan`` times."""
    parts = [f"# S{n}\n" + f"![[#S{n + 1}]]\n\n" * fan for n in range(6)]
    return "".join(parts) + "# S6\nLEAF\n"


def test_a_fanned_chain_of_embeds_is_left_unresolved(tmp_path: Path) -> None:
    text, said = _painted(tmp_path, "![[a.md]]\n\n" * 4, _fanned(4))
    expanded = "LEAF" in text
    assert not expanded
    assert said == ["markdown embeds not shown: too many or too large embedded files"]


def test_sections_of_one_file_that_fan_out_are_counted(tmp_path: Path) -> None:
    text, said = _painted(tmp_path, "![[s.md#S0]]", {"s.md": _sections(4)})
    expanded = "LEAF" in text
    assert not expanded
    assert said == ["markdown embeds not shown: too many or too large embedded files"]


def test_an_unresolved_embed_cannot_be_expanded_later(tmp_path: Path) -> None:
    text, _ = _painted(tmp_path, "![[a.md]]\n\n" * 4, _fanned(4))
    assert not any(line.lstrip().startswith("![[") for line in text.splitlines())


def test_256_embeds_are_resolved(tmp_path: Path) -> None:
    text, said = _painted(tmp_path, "![[g.md]]\n\n" * 256, {"g.md": "LEAF\n"})
    assert (text.count("LEAF"), said) == (256, [])


def test_257_embeds_are_not(tmp_path: Path) -> None:
    text, _ = _painted(tmp_path, "![[g.md]]\n\n" * 257, {"g.md": "LEAF\n"})
    expanded = "LEAF" in text
    assert not expanded


def test_nested_embeds_and_sections_resolve_as_before(tmp_path: Path) -> None:
    files = {"a.md": "A\n\n![[b.md#Two]]\n", "b.md": "# One\nno\n# Two\nLEAF\n"}
    text, said = _painted(tmp_path, "![[a.md]]", files)
    assert ("LEAF" in text, "no" in text.split(), said) == (True, False, [])


def test_a_cycle_is_finite(tmp_path: Path) -> None:
    files = {"a.md": "![[b.md]]\n", "b.md": "LEAF\n\n![[a.md]]\n"}
    text, said = _painted(tmp_path, "![[a.md]]", files)
    assert ("LEAF" in text, said) == (True, [])


_LARGE = {"big.md": "LEAF\n" + "x" * 1_900_000}


def test_a_large_file_embedded_often_is_left_unresolved(tmp_path: Path) -> None:
    text, said = _painted(tmp_path, "![[big.md]]\n\n" * 200, _LARGE)
    expanded = "LEAF" in text
    assert not expanded
    assert said == ["markdown embeds not shown: too many or too large embedded files"]


def test_many_sections_of_a_large_file_still_expand(tmp_path: Path) -> None:
    sections = "".join(f"# S{n}\nLEAF\n{'x' * 10_000}\n" for n in range(20))
    page = "".join(f"![[big.md#S{n}]]\n\n" for n in range(20))
    text, said = _painted(tmp_path, page, {"big.md": sections})
    assert (text.count("LEAF"), said) == (20, [])


def test_a_large_file_that_embeds_itself_is_shown_once(tmp_path: Path) -> None:
    files = {"big.md": "LEAF\n\n![[big.md]]\n" + "x" * 1_900_000}
    text, said = _painted(tmp_path, "![[big.md]]", files)
    shown = "LEAF" in text
    assert shown
    assert said == []


@pytest.mark.slow
def test_a_large_file_embedded_often_is_refused_within_a_second(
    tmp_path: Path,
) -> None:
    started = time.monotonic()
    _painted(tmp_path, "![[big.md]]\n\n" * 200, _LARGE)
    assert time.monotonic() - started < 1.0


@pytest.mark.slow
def test_forty_embeds_a_file_finishes_within_a_second(tmp_path: Path) -> None:
    started = time.monotonic()
    _painted(tmp_path, "![[a.md]]\n\n" * 40, _fanned(40))
    assert time.monotonic() - started < 1.0
