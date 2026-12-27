"""A frame's name fitted to a width, its last part kept longest."""

from __future__ import annotations

import re
from contextlib import nullcontext
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.theme.elided_text import ElidedText

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractContextManager

__all__ = ["ElidedName"]


@final
class ElidedName:
    """A name as ``host :: owner :: last``, cut from the front to fit.

    The host and owner give way first, down to nothing. A last part that still
    does not fit is cut before its number, which stays.
    """

    _ELLIPSIS: ClassVar[str] = "\u2026"
    # What parts a name's host and owner from its last part.
    _PARTS: ClassVar[str] = " :: "
    _NUMBERED: ClassVar[re.Pattern[str]] = re.compile(r"(.*?)( \(\d+\))?", re.DOTALL)

    _lead: str
    _last: str
    __slots__ = ("_last", "_lead")

    def __new__(
        cls,
        imgui: Any,  # imgui_bundle ships no type stubs
        title: str,
        room: float,
        last_face: Callable[[], AbstractContextManager[object]] = nullcontext,
    ) -> Self:
        """Fit ``title`` to ``room`` pixels, the last part drawn in ``last_face``."""
        self = super().__new__(cls)
        head, parted, last = title.rpartition(cls._PARTS)
        with last_face():
            width = imgui.calc_text_size(last).x
        if width > room:
            self._lead, self._last = "", cls._numbered(imgui, last, room, last_face)
        else:
            self._lead = cls._cut(imgui, head + parted, room - width)
            self._last = last
        return self

    @classmethod
    def whole_width(cls, imgui: Any, title: str) -> float:
        """Return the room that shows all of ``title``, both parts in one face.

        ImGui rounds each measured text up to a whole pixel, so the parts can be
        wider than the title measured at once.
        """
        head, parted, last = title.rpartition(cls._PARTS)
        lead = imgui.calc_text_size(head + parted).x
        return float(lead + imgui.calc_text_size(last).x)

    @property
    def lead(self) -> str:
        """The host and owner as shown; empty once there is no room for them."""
        return self._lead

    @property
    def last(self) -> str:
        """The last part as shown."""
        return self._last

    @classmethod
    def _cut(cls, imgui: Any, lead: str, room: float) -> str:
        """Return the longest tail of ``lead`` that fits and still names something."""
        if imgui.calc_text_size(lead).x <= room:
            return lead
        for start in range(1, len(lead)):
            # A cut never starts inside a separator.
            rest = lead[start:].lstrip(" :")
            if not rest:
                break
            cut = cls._ELLIPSIS + rest
            if imgui.calc_text_size(cut).x <= room:
                return cut
        return ""

    @classmethod
    def _numbered(
        cls,
        imgui: Any,
        last: str,
        room: float,
        face: Callable[[], AbstractContextManager[object]],
    ) -> str:
        found = cls._NUMBERED.fullmatch(last)
        stem, number = (found[1], found[2] or "") if found else (last, "")
        with face():
            suffix = imgui.calc_text_size(number).x
            return ElidedText(imgui, stem, room - suffix).shown + number
