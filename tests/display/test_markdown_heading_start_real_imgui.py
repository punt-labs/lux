"""A document told to start at a heading opens there once, and then scrolls freely."""

from __future__ import annotations

from itertools import count
from typing import Self

import imgui_bundle
import pytest
from imgui_bundle import imgui

from punt_lux.display.setup import DisplaySetup
from tests.display.real_imgui_popups import RealImguiPopups

_IDS = count()
_PART = "## Part {i}\n\n" + "words on a line\n\n" * 6
_DOC = "# Top\n\n" + "".join(_PART.format(i=i) for i in range(12))


class _Document:
    """One real document, with where its headings were drawn and how far it is."""

    _ident: str
    _ui: RealImguiPopups
    _tops: dict[str, float]

    def __new__(cls, monkeypatch: pytest.MonkeyPatch, start_at: str = "") -> Self:
        self = super().__new__(cls)
        # rich_md keeps a document's scroll under its id, across contexts.
        self._ident = f"start{next(_IDS)}"
        self._ui = RealImguiPopups(monkeypatch)
        host = self._ui._server._imgui_renderer_factory._markdown
        options = DisplaySetup.routing(host).addons().with_markdown_options
        assert options is not None
        imgui_bundle.rich_md.initialize_markdown(options)
        imgui_bundle.rich_md.get_font_loader_function()()
        self._tops = {}
        real = imgui_bundle.rich_md.render_raw

        def spy(text: str) -> None:
            real(text)
            for heading in imgui_bundle.rich_md.last_render_headings():
                self._tops[heading.slug] = heading.y

        monkeypatch.setattr(imgui_bundle.rich_md, "render_raw", spy)
        self.show(start_at=start_at)
        return self

    def show(
        self,
        content: str = _DOC,
        dialect: dict[str, object] | None = None,
        *,
        start_at: str = "",
        worth_a_look: bool = False,
    ) -> None:
        spec = {
            "kind": "markdown",
            "id": self._ident,
            "content": content,
            "document": {"start_at": start_at},
            "dialect": dialect or {},
        }
        self._ui.show_wire("f", spec, size=(900, 500), worth_a_look=worth_a_look)
        self._ui.frames(8)

    def top(self, slug: str) -> float:
        return float(self._tops[slug])

    @property
    def scroll(self) -> float:
        return float(self._window().scroll.y)

    def wheel(self, notches: int) -> None:
        window = self._window()
        io = imgui.get_io()
        io.add_mouse_pos_event(window.pos.x + 100, window.pos.y + 100)
        self._ui.frames(2)
        io.add_mouse_wheel_event(0, -notches)
        self._ui.frames(30)

    def _window(self) -> imgui.internal.Window:
        found: imgui.internal.Window = next(
            w
            for w in self._ui.windows_back_to_front()
            if w.was_active
            and self._ident in w.name
            and w.scroll_max.y > 0
            and "##toc" not in w.name
        )
        return found


def test_the_document_opens_at_the_heading(monkeypatch: pytest.MonkeyPatch) -> None:
    doc = _Document(monkeypatch, start_at="part-5")
    assert doc.scroll == pytest.approx(doc.top("part-5"), abs=2)
    assert doc.scroll > 0


def test_the_person_then_scrolls_freely(monkeypatch: pytest.MonkeyPatch) -> None:
    doc = _Document(monkeypatch, start_at="part-5")
    doc.wheel(3)
    moved = doc.scroll
    assert moved > doc.top("part-5") + 20
    doc.show(start_at="part-5")
    assert doc.scroll == pytest.approx(moved, abs=2)


@pytest.mark.parametrize("change", ["start", "content"])
def test_a_later_show_that_changes_the_start_or_the_content_returns(
    monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    doc = _Document(monkeypatch, start_at="part-5")
    doc.wheel(3)
    start = "part-8" if change == "start" else "part-5"
    content = _DOC if change == "start" else _DOC + "one more line\n"
    doc.show(content, start_at=start)
    assert doc.scroll == pytest.approx(doc.top(start), abs=2)


def test_a_heading_that_does_not_exist_leaves_the_document_at_the_top(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _Document(monkeypatch, start_at="nowhere").scroll == 0


def test_a_folded_heading_that_is_asked_for_is_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    content = "# Top\n\n## Outer\n\n" + "### Inner\n\ntext\n\n" + _DOC[6:]
    doc = _Document(monkeypatch)
    doc.show(content, dialect={"headings": "folded"}, start_at="inner")
    assert doc.scroll == pytest.approx(doc.top("inner"), abs=2)


def test_asking_for_a_look_returns_to_the_heading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    doc = _Document(monkeypatch, start_at="part-5")
    doc.wheel(3)
    doc.show(start_at="part-5", worth_a_look=True)
    assert doc.scroll == pytest.approx(doc.top("part-5"), abs=2)
