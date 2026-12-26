"""The current chip's number and name stay on their pixels when the field opens."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

import pytest
from imgui_bundle import ImVec2, imgui

from punt_lux.display.room_chips import Chip, RoomChips
from punt_lux.display.room_strip import RoomStrip
from punt_lux.display.theme.name_field import NameField
from punt_lux.display.theme.scale import Scale
from punt_lux.display.tiling.room import RoomEntry

if TYPE_CHECKING:
    from collections.abc import Iterator

_LEFT = 10.0


@final
class _Spy:
    """Real ImGui, noting where the edit field puts its first letter."""

    cursor_x: float
    letter_x: float

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.cursor_x = self.letter_x = -1.0
        return self

    def __getattr__(self, name: str) -> object:
        return getattr(imgui, name)

    def set_cursor_screen_pos(self, at: tuple[float, float]) -> None:
        self.cursor_x = at[0]
        imgui.set_cursor_screen_pos(at)

    def push_style_var(self, var: int, value: tuple[float, float]) -> None:
        self.letter_x = self.cursor_x + value[0]  # ImGui draws text at the padding
        imgui.push_style_var(var, value)


@final
class _Draw:
    """Keep each string painted and its x."""

    texts: list[tuple[float, str]]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.texts = []
        return self

    def add_rect_filled(self, *_args: object) -> None:
        pass

    def add_rect(self, *_args: object) -> None:
        pass

    def add_text(self, at: ImVec2, _colour: int, text: str) -> None:
        self.texts.append((at.x, text))


@dataclass(frozen=True, slots=True)
class _Style:
    font_scale_dpi: float
    font_scale_main: float = 1.0


@pytest.fixture(params=[1.0, 1.5])
def scale(request: pytest.FixtureRequest) -> Iterator[float]:
    factor = float(request.param)
    created = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename("")
    io.display_size = ImVec2(1000, 700)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    imgui.get_style().font_scale_dpi = factor
    Scale.follow(_Style(factor))
    yield factor
    Scale.follow(_Style(1.0))
    imgui.destroy_context(created)


def paint(name: str, number: int, *, naming: bool) -> tuple[float, float]:
    """Paint Room ``number`` as current; return the x of number and name.

    With the field open the name's x is where its first letter is typed; closed,
    it is where the name is written, or -1 for a bare Room.
    """
    spy, draw = _Spy(), _Draw()
    imgui.get_io().delta_time = 1 / 60
    imgui.new_frame()
    imgui.begin("bar")
    rooms = (RoomEntry(number, True, False, name),)
    chips = RoomChips(spy, rooms, (_LEFT, 900.0), is_naming=naming)
    field = NameField(name, 24) if naming else None
    RoomStrip(spy, chips, ImVec2(_LEFT, 40.0), field).paint(draw)
    imgui.end()
    imgui.render()
    number_x = draw.texts[0][0]
    if naming:
        return number_x, spy.letter_x
    return number_x, draw.texts[1][0] if name else -1.0


@pytest.mark.parametrize("number", [1, 10])
def test_opening_the_field_moves_neither_number_nor_name(
    scale: float, number: int
) -> None:
    closed = paint("Deploys", number, naming=False)

    assert paint("Deploys", number, naming=True) == closed


@pytest.mark.parametrize("number", [1, 10])
def test_a_bare_number_stays_where_the_square_chip_had_it(
    scale: float, number: int
) -> None:
    closed, _ = paint("", number, naming=False)

    assert paint("", number, naming=True)[0] == closed


@pytest.mark.parametrize("number", [1, 10])
def test_a_first_name_is_written_where_it_was_typed(scale: float, number: int) -> None:
    typed = paint("", number, naming=True)

    assert paint("Deploys", number, naming=False) == typed


def lay(number: int, state: str) -> tuple[Chip, Chip]:
    """Lay Room ``number`` in ``state`` and the Room after it."""
    imgui.new_frame()
    name = "Deploys" if state == "named" else ""
    rooms = (
        RoomEntry(number, state == "naming", False, name),
        RoomEntry(2, False, False),
    )
    first, second = RoomChips(imgui, rooms, (_LEFT, 900.0), is_naming=True)
    imgui.end_frame()
    return first, second


def padding(chip: Chip) -> float:
    return chip.number_x - chip.left


@pytest.mark.parametrize("state", ["bare", "named", "naming"])
def test_two_digits_get_the_padding_of_one(scale: float, state: str) -> None:
    one, _ = lay(1, state)
    ten, _ = lay(10, state)

    assert abs(padding(ten) - padding(one)) <= 1


@pytest.mark.parametrize("state", ["bare", "named", "naming"])
def test_the_chip_after_two_digits_does_not_overlap(scale: float, state: str) -> None:
    ten, after = lay(10, state)
    imgui.new_frame()
    digits = imgui.calc_text_size("10").x
    imgui.end_frame()

    assert ten.number_x + digits <= ten.right <= after.left


@pytest.mark.parametrize("number", range(1, 10))
def test_one_digit_keeps_its_square_and_its_place(scale: float, number: int) -> None:
    chip, _ = lay(number, "bare")
    imgui.new_frame()
    digits = imgui.calc_text_size(str(number)).x
    imgui.end_frame()
    side = Scale.px(RoomChips.SIDE)

    assert (chip.width, padding(chip)) == (side, int((side - digits) * 0.5))
