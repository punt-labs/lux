"""PictureViewer -- the four buttons and the zoomable, draggable picture."""

from __future__ import annotations

from typing import ClassVar, Literal, Self, final

from imgui_bundle import ImVec2, imgui

from punt_lux.display.images.extent import Extent
from punt_lux.display.images.own_filter import OwnFilter
from punt_lux.display.images.picture_view import PictureView
from punt_lux.display.live_context import LiveContext

__all__ = ["PictureRoom", "PictureViewer"]

# What a picture may take: its whole window, what its neighbours leave of the
# window, or only its own size beside them.
type PictureRoom = Literal["window", "left", "own"]


@final
class PictureViewer:
    """Paint one picture with its zoom buttons; the view's state is its own.

    A viewer given the *window* takes all the room left in it. One given what is
    *left* opens at its own size, then takes what the rest of the window does not
    use. One given its *own* room takes the picture's width, or less, and a
    height of the same shape, so it lays out beside its neighbours.
    """

    _WHEEL_STEP: ClassVar[float] = 1.15
    _BUTTON_STEP: ClassVar[float] = 1.5
    _LABELS: ClassVar[tuple[str, ...]] = ("\N{MINUS SIGN}", "+", "100%", "Fit")
    # The widest and tallest a viewer beside others opens, in text lines.
    _WIDE_EMS: ClassVar[float] = 28.0
    _TALL_EMS: ClassVar[float] = 18.0
    # Less room than this is not worth filling: a picture stacked under another.
    _LEAST_FILL_EMS: ClassVar[float] = 8.0

    _view: PictureView
    __slots__ = ("_view",)

    def __new__(cls, view: PictureView) -> Self:
        self = super().__new__(cls)
        self._view = view
        return self

    @classmethod
    def toolbar(cls) -> Extent:
        """Return the room the button row takes, with the gap below it."""
        style = imgui.get_style()
        width = sum(
            imgui.calc_text_size(label).x + 2 * style.frame_padding.x
            for label in cls._LABELS
        )
        return Extent(
            width + (len(cls._LABELS) - 1) * style.item_spacing.x,
            imgui.get_frame_height() + style.item_spacing.y,
        )

    def paint(
        self, texture: int, source: str, picture: Extent, *, room: PictureRoom
    ) -> None:
        """Paint the buttons, then the picture under them."""
        bar = self.toolbar()
        canvas = self._canvas(picture, bar, room)
        self._view.show(source, picture, canvas)
        self._paint_buttons()
        corner = imgui.get_cursor_screen_pos()
        imgui.invisible_button("##canvas", ImVec2(canvas.width, canvas.height))
        self._follow_pointer(corner)
        self._paint_picture(texture, corner, canvas)

    def _canvas(self, picture: Extent, bar: Extent, room: PictureRoom) -> Extent:
        avail = imgui.get_content_region_avail()
        em = imgui.get_font_size()
        left = avail.y - bar.height
        if room == "window" and left >= self._LEAST_FILL_EMS * em:
            return Extent(max(avail.x, bar.width), left)
        if room == "left" and (last := self._view.room):
            natural = self._scaled_into(picture, self._WIDE_EMS * em).height
            height = self._view.share.height(
                last.height, natural=natural, least=self._LEAST_FILL_EMS * em
            )
            return Extent(max(avail.x, bar.width), float(int(height)))
        # A window fitting itself has no width yet to take a share of.
        is_fitting = LiveContext().is_fitting_content
        widest = self._WIDE_EMS * em if is_fitting else avail.x
        shown = self._scaled_into(picture, widest)
        # A picture alone centres in the whole width, however little height.
        width = avail.x if room == "window" else shown.width
        return Extent(max(width, bar.width), max(shown.height, 1.0))

    def _scaled_into(self, picture: Extent, wide: float) -> Extent:
        """Return ``picture`` no wider than ``wide``, nor taller than the most."""
        tall = self._TALL_EMS * imgui.get_font_size()
        return picture.scaled(picture.fit_scale(Extent(max(wide, 1.0), tall)))

    def _paint_buttons(self) -> None:
        out, into, actual, fit = self._LABELS
        if imgui.button(out):
            self._view.zoom_about_middle(1.0 / self._BUTTON_STEP)
        imgui.same_line()
        if imgui.button(into):
            self._view.zoom_about_middle(self._BUTTON_STEP)
        imgui.same_line()
        if imgui.button(actual):
            self._view.actual_size()
        imgui.same_line()
        if imgui.button(fit):
            self._view.fit()

    def _follow_pointer(self, corner: ImVec2) -> None:
        """Zoom on the wheel and pan on a drag over the canvas just made."""
        io = imgui.get_io()
        if imgui.is_item_hovered() and not self._can_scroll():
            # Owning the wheel keeps it from scrolling the window underneath.
            imgui.set_item_key_owner(imgui.Key.mouse_wheel_y)
            if io.mouse_wheel:
                at = (io.mouse_pos.x - corner.x, io.mouse_pos.y - corner.y)
                self._view.zoom_by(self._WHEEL_STEP**io.mouse_wheel, at)
        if imgui.is_item_active():
            self._view.pan(io.mouse_delta.x, io.mouse_delta.y)

    @staticmethod
    def _can_scroll() -> bool:
        """Return whether the wheel would scroll a window around the canvas."""
        window = imgui.internal.get_current_window()
        while True:
            flags = window.flags
            is_deaf = flags & imgui.WindowFlags_.no_scroll_with_mouse.value
            if window.scroll_max.y > 0 and not is_deaf:
                return True
            if not flags & imgui.WindowFlags_.child_window.value:
                return False
            window = window.parent_window

    def _paint_picture(self, texture: int, corner: ImVec2, room: Extent) -> None:
        left, top = self._view.origin()
        shown = self._view.shown()
        x, y = corner.x + left, corner.y + top
        draw = imgui.get_window_draw_list()
        draw.push_clip_rect(
            corner,
            ImVec2(corner.x + room.width, corner.y + room.height),
            intersect_with_current_clip_rect=True,
        )
        with OwnFilter(draw):
            draw.add_image(
                imgui.ImTextureRef(texture),
                ImVec2(x, y),
                ImVec2(x + shown.width, y + shown.height),
            )
        draw.pop_clip_rect()
