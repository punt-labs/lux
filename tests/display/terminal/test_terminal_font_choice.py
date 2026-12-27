"""A terminal face or size reaches real ImGui on the next frame, on an exact grid."""

from __future__ import annotations

import functools
import os
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.font_atlas import FontRejectedError
from punt_lux.display.settings import TERMINAL_FACE
from punt_lux.display.terminal.cell_text import CellText
from punt_lux.display.terminal.face_metrics import FaceMetrics
from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.terminal.model import Run
from punt_lux.display.terminal.painter import CellGrid
from punt_lux.display.terminal.system_monospace import SystemMonospace
from punt_lux.display.terminal.terminal_face import TerminalFace
from punt_lux.display.terminal.terminal_text import TerminalText
from punt_lux.display.terminal.view import TerminalView
from punt_lux.display.typeface import FaceFiles, FontFile
from tests.display.terminal.live_font import kept_font, text

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.display_log import ErrorSeverity

__all__ = ["kept_font", "text"]

_FACES = ("jetbrains_mono", "inconsolata", "system")
_STYLES = ((False, False), (True, False), (False, True), (True, True))
_PACKAGED = TerminalFace.named("jetbrains_mono").files

type _Report = tuple[ErrorSeverity, str]


@pytest.fixture
def reports(text: TerminalText) -> list[_Report]:
    """What the font has reported so far."""
    heard: list[_Report] = []
    text.report_to(lambda severity, said, _context: heard.append((severity, said)))
    return heard


def _cell(*, bold: bool = False, italic: bool = False) -> tuple[float, float]:
    """Return the cell of one style, as the terminal would measure it."""
    imgui.new_frame()
    with (
        TerminalFont.worn(),
        TerminalFont.styled(bold=bold, italic=italic),
    ):
        grid = CellGrid.for_current_font(imgui.ImVec2(0, 0))
    imgui.end_frame()
    return grid.cell_w, grid.cell_h


def _frame(text: TerminalText, view: TerminalView) -> None:
    """Run one frame the way the window does, with ``view`` in a fixed frame."""
    text.follow()
    imgui.get_io().delta_time = 1 / 60
    imgui.new_frame()
    imgui.set_next_window_pos(imgui.ImVec2(0, 0))
    imgui.set_next_window_size(imgui.ImVec2(900, 600))
    imgui.begin("terminal")
    with TerminalFont.worn():
        view.render_in_child("shell")
    imgui.end()
    imgui.render()


def test_the_setting_names_the_faces_offered() -> None:
    assert tuple(face.name for face in TerminalFace.offered()) == TERMINAL_FACE.names
    assert TERMINAL_FACE.default == TERMINAL_FACE.names[0]


@pytest.mark.parametrize(
    ("name", "line", "capital"),
    [("jetbrains_mono", 1.32, 0.73), ("inconsolata", 1.049, 0.623)],
)
def test_the_heights_of_a_face_come_from_its_file(
    name: str, line: float, capital: float
) -> None:
    metrics = FaceMetrics.of(TerminalFace.named(name).files.regular)

    assert (metrics.line, metrics.capital) == pytest.approx((line, capital), abs=1e-3)


@pytest.mark.parametrize("name", _FACES)
def test_the_same_points_draw_capitals_of_the_same_size(
    text: TerminalText, name: str
) -> None:
    if not TerminalFace.named(name).is_installed:
        pytest.skip("not installed here")
    text.choose_face(name)
    text.load()
    big = 20.0 * TerminalFont.size  # large, so whole pixels hide nothing
    assert TerminalFont.font is not None

    glyph = TerminalFont.font.get_font_baked(big).find_glyph(ord("H"))

    em = 20.0 * TerminalFont._em
    assert (glyph.y1 - glyph.y0) / em == pytest.approx(0.73, abs=0.02)


@pytest.mark.parametrize("density", [1.0, 2.0])
@pytest.mark.parametrize("name", _FACES)
def test_every_style_has_the_cell_of_the_regular_one_at_every_size(
    text: TerminalText, name: str, density: float
) -> None:
    if not TerminalFace.named(name).is_installed:
        pytest.skip("not installed here")
    imgui.get_io().display_framebuffer_scale = imgui.ImVec2(density, density)
    text.choose_face(name)
    text.load()
    for points in range(6, 37):
        TerminalFont.resize(points)
        cells = {_cell(bold=bold, italic=italic) for bold, italic in _STYLES}
        assert len(cells) == 1, points


def _drawn(*, bold: bool, italic: bool) -> set[tuple[float, float]]:
    """Return where the corners of a drawn "H" are, as one style draws it."""
    imgui.new_frame()
    imgui.set_next_window_pos(imgui.ImVec2(0, 0))
    imgui.set_next_window_size(imgui.ImVec2(900, 600))
    imgui.begin("terminal")
    with TerminalFont.worn():
        dl = imgui.get_window_draw_list()
        first = len(dl.vtx_buffer)
        run = Run(0, "H", 1, (255, 0, 0), bold=bold, italic=italic)
        CellText().draw(dl, 8.0, imgui.ImVec2(50, 50), 0xFF0000FF, run)
        made = dl.vtx_buffer
        corners = {
            (round(made[i].pos.x, 3), made[i].pos.y) for i in range(first, len(made))
        }
    imgui.end()
    imgui.end_frame()
    return corners


@pytest.mark.parametrize("density", [1.0, 1.25, 2.0])
@pytest.mark.parametrize("points", [6, 8, 13, 22, 36])
def test_inconsolata_makes_each_style_it_lacks(
    text: TerminalText, points: float, density: float
) -> None:
    imgui.get_io().display_framebuffer_scale = imgui.ImVec2(density, density)
    text.choose_face("inconsolata")
    text.load()
    TerminalFont.resize(points)

    plain, bold, italic, both = (
        _drawn(bold=bold, italic=italic) for bold, italic in _STYLES
    )

    # Bold is the letter again, some whole device pixels along, a 24th of an em
    # or so; italic is one letter of another shape.
    pixels = max(1, round(TerminalFont._em * density / 24))
    for once, twice in ((plain, bold), (italic, both)):
        again = {(round(x + pixels / density, 3), y) for x, y in once}
        assert twice == once | again
    assert plain != italic


def test_a_new_font_gives_a_running_view_another_grid_in_the_same_frame(
    text: TerminalText,
) -> None:
    text.load()
    view = TerminalView()
    told: list[tuple[int, int]] = []

    def tell(cols: int, rows: int) -> None:
        told.append((cols, rows))

    view.on_resize = tell
    view.feed(b"still here")
    _frame(text, view)
    first = view.size

    for _step in range(6):
        text.grow()
    _frame(text, view)
    larger = view.size
    text._size.choose(13.0)
    text.choose_face("inconsolata")
    _frame(text, view)

    assert larger[0] < first[0]
    assert larger[1] < first[1]
    assert view.size[1] > first[1]  # its lines are closer together
    assert told == [first, larger, view.size]
    assert "still here" in view.term.text()


def test_going_back_and_forth_adds_each_face_once(text: TerminalText) -> None:
    text.load()
    fonts = imgui.get_io().fonts.fonts
    before = len(fonts)

    for name in ("inconsolata", "jetbrains_mono") * 3:
        text.choose_face(name)
        text.follow()

    assert len(fonts) == before + 2  # upright and slanted; bold is made of them


def _system_is(monkeypatch: pytest.MonkeyPatch, *families: FaceFiles) -> None:
    system = SystemMonospace(families)
    monkeypatch.setattr(SystemMonospace, "found", staticmethod(lambda: system))


@pytest.fixture(params=["corrupt", "truncated", "empty", "unreadable"])
def broken(request: pytest.FixtureRequest, tmp_path: Path) -> FontFile:
    """A font file that is there and cannot be loaded."""
    path = tmp_path / f"{request.param}.ttf"
    good = _PACKAGED.regular.path.read_bytes()
    content = {"corrupt": b"not a font" * 500, "truncated": good[:4000], "empty": b""}
    path.write_bytes(content.get(request.param, good))
    if request.param == "unreadable":
        path.chmod(0)
        if os.access(path, os.R_OK):
            pytest.skip("this user can read every file")
    return FontFile(path)


def test_a_file_that_is_no_font_has_no_heights(broken: FontFile) -> None:
    with pytest.raises(FontRejectedError, match=broken.path.name):
        FaceMetrics.of(broken)


@pytest.mark.parametrize("style", range(4))
def test_a_broken_file_changes_nothing_and_is_reported_once(
    text: TerminalText,
    reports: list[_Report],
    monkeypatch: pytest.MonkeyPatch,
    broken: FontFile,
    style: int,
) -> None:
    text.load()
    worn, size = TerminalFont.font, TerminalFont.size
    count = len(imgui.get_io().fonts.fonts)
    files = [_PACKAGED.regular] * 4
    files[style] = broken
    _system_is(monkeypatch, FaceFiles(*files))

    text.choose_face("system")
    for _frame_number in range(3):
        text.follow()

    [(severity, said)] = reports
    assert severity == "error"
    assert said.endswith(f"{broken.path}; using JetBrains Mono")
    assert (TerminalFont.font, TerminalFont.size) == (worn, size)
    assert len(imgui.get_io().fonts.fonts) == count
    assert text.face == "system"  # the choice is the person's, and stays


def test_a_saved_face_this_machine_lacks_starts_in_the_default(
    text: TerminalText, reports: list[_Report], monkeypatch: pytest.MonkeyPatch
) -> None:
    _system_is(monkeypatch)
    text.choose_face("system")

    text.load()
    text.follow()

    assert TerminalFont.font is not None
    assert reports == [
        (
            "warning",
            "System monospace is not installed on this machine; using JetBrains Mono",
        )
    ]
    assert text.face == "system"


def _fc_match_is(
    monkeypatch: pytest.MonkeyPatch, *command: str, timeout: float = 5.0
) -> None:
    """Be a Linux machine whose fc-match is ``command``, run for real."""
    module = "punt_lux.display.terminal.system_monospace"
    run = functools.partial(
        subprocess.run, command, capture_output=True, text=True, check=True
    )

    def fc_match(*_asked: object, **_options: object) -> object:
        return run(timeout=timeout)

    monkeypatch.setattr(f"{module}.platform.system", lambda: "Linux")
    monkeypatch.setattr(f"{module}.subprocess.run", fc_match)


@pytest.fixture
def asked_again() -> Iterator[None]:
    """Forget what this machine's face is, before the test and after it."""
    SystemMonospace.found.cache_clear()
    yield
    SystemMonospace.found.cache_clear()


@pytest.mark.usefixtures("asked_again")
@pytest.mark.parametrize(
    ("command", "timeout", "reason"),
    [
        (
            ("/nonexistent/fc-match",),
            5.0,
            (
                "/usr/bin/fc-match is missing; install fontconfig, then run"
                " `lux display restart`"
            ),
        ),
        (
            (sys.executable, "-c", "raise SystemExit(3)"),
            5.0,
            "fc-match failed with exit status 3; `lux display restart` tries again",
        ),
        (
            (sys.executable, "-c", "import time; time.sleep(30)"),
            0.1,
            "fc-match did not answer in 5 s; `lux display restart` tries again",
        ),
        (
            (sys.executable, "-c", ""),
            5.0,
            "fc-match named no font Lux can use",
        ),
    ],
    ids=["absent", "failing", "timing-out", "naming-none"],
)
def test_a_lookup_that_fails_is_reported_as_what_went_wrong(
    text: TerminalText,
    reports: list[_Report],
    monkeypatch: pytest.MonkeyPatch,
    command: tuple[str, ...],
    timeout: float,
    reason: str,
) -> None:
    with monkeypatch.context() as linux:
        _fc_match_is(linux, *command, timeout=timeout)
        system = TerminalFace.named("system")
    text.choose_face("system")

    text.load()
    text.follow()

    assert not system.is_installed
    said = f"System monospace could not be found: {reason}; using JetBrains Mono"
    assert reports == [("warning", said)]


def _listed(*styles: tuple[str, int, int]) -> str:
    """Return fontconfig's list: a family "Mono" of ``styles``, then another."""
    lines = [f"Mono\t{weight}\t{slant}\t0\t/f/{name}" for name, weight, slant in styles]
    return "\n".join([*lines, "Other\t200\t100\t3\t/f/other.ttc"]) + "\n"


@pytest.mark.parametrize(
    ("styles", "expected"),
    [
        (
            [
                ("r", 80, 0),
                ("i", 80, 100),
                ("x", 210, 0),
                ("b", 200, 0),
                ("z", 200, 110),
            ],
            ["r", "b", "i", "z"],
        ),
        ([("r", 80, 0)], ["r", "r", "r", "r"]),
        ([("r", 80, 0), ("b", 200, 0)], ["r", "b", "r", "b"]),
        ([("r", 80, 0), ("i", 80, 100)], ["r", "r", "i", "i"]),
    ],
    ids=["whole", "regular-only", "no-italic", "no-bold"],
)
def test_the_styles_come_from_the_family_fontconfig_puts_first(
    styles: list[tuple[str, int, int]], expected: list[str]
) -> None:
    files = SystemMonospace.first_of(_listed(*styles))

    found = (files.regular, files.bold, files.italic, files.bold_italic)
    assert [file.path.name for file in found] == expected


@pytest.mark.parametrize("lines", ["", "no tabs here\n"])
def test_a_list_that_names_no_font_is_refused(lines: str) -> None:
    with pytest.raises(ValueError):
        SystemMonospace.first_of(lines)
