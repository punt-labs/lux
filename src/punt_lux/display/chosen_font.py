"""ChosenFont -- a face and size somebody chose, which one kind of text follows."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.display.font_atlas import FontRejectedError
from punt_lux.display.typeface import Typeface

if TYPE_CHECKING:
    from punt_lux.display.display_log import ErrorRecorder, ErrorSeverity
    from punt_lux.display.point_steps import PointSteps
    from punt_lux.display.settings import Choice

__all__ = ["ChosenFont"]

logger = logging.getLogger(__name__)


class ChosenFont[F: Typeface](ABC):
    """Hold the two choices, and have the atlas follow them between frames.

    A choice only changes what is asked for. ImGui may hold a face while a frame
    is being painted, so the atlas is changed before the next frame begins.
    """

    TEXT: ClassVar[str]  # what is drawn in it, as an error report names it

    _kind: type[F]
    _face: Choice[str]
    _size: PointSteps
    _asked: str  # the face last tried; empty until the atlas is filled
    _worn: str  # the title of the face drawn in; empty while there is none
    _record_error: ErrorRecorder
    __slots__ = ("_asked", "_face", "_kind", "_record_error", "_size", "_worn")

    def __new__(cls, kind: type[F], face: Choice[str], size: PointSteps) -> Self:
        """Choose among the faces ``kind`` offers."""
        self = super().__new__(cls)
        self._kind = kind
        self._face = face
        self._size = size
        self._asked = ""
        self._worn = ""
        self._record_error = lambda _severity, _message, _context: None
        return self

    @property
    def faces(self) -> tuple[F, ...]:
        """The faces on offer, the default first."""
        return self._kind.offered()

    @property
    def face(self) -> str:
        """The name of the face chosen."""
        return self._face.value

    @property
    def points(self) -> float:
        """The size chosen, in points."""
        return self._size.points

    @property
    def scale(self) -> float:
        """The size chosen as a multiple of the default size."""
        return self._size.scale

    @property
    def can_grow(self) -> bool:
        """Whether a size one step larger is allowed."""
        return self._size.can_grow

    @property
    def can_shrink(self) -> bool:
        """Whether a size one step smaller is allowed."""
        return self._size.can_shrink

    @property
    def is_default_size(self) -> bool:
        """Whether the size is the one in force when nobody has chosen."""
        return self._size.is_default

    def choose_face(self, name: str) -> None:
        """Take on the face called ``name``, one of those on offer."""
        self._face.choose(self._kind.named(name).name)

    def grow(self) -> None:
        """Take on a size one point larger, up to the largest."""
        self._size.grow()

    def shrink(self) -> None:
        """Take on a size one point smaller, down to the smallest."""
        self._size.shrink()

    def reset(self) -> None:
        """Take on the default size."""
        self._size.reset()

    def report_to(self, record_error: ErrorRecorder) -> None:
        """Have ``record_error`` hear of each face that cannot be drawn."""
        self._record_error = record_error

    def load(self) -> None:
        """Fill the window's empty atlas; call it once, before the first frame."""
        self._start()
        self._worn = ""
        self._asked = self._face.value
        others = [face for face in self.faces if face.name != self._asked]
        self._wear_first(self._kind.named(self._asked), *others)
        self._resize(self._size.points)

    def follow(self) -> None:
        """Make the choices true for the frame about to begin.

        A face that cannot be drawn is tried once for each time it is chosen.
        """
        if self._asked and self._asked != self._face.value:
            self._asked = self._face.value
            self._wear_first(self._kind.named(self._asked))
        self._resize(self._size.points)

    @abstractmethod
    def _start(self) -> None:
        """Forget the fonts of an earlier window, whose atlas went with it."""

    @abstractmethod
    def _wear(self, face: F) -> None:
        """Draw in ``face`` from here on.

        Raises:
            FileNotFoundError: this machine does not have ``face``.
            FontRejectedError: one of its files is not a font ImGui can read.
        """

    @abstractmethod
    def _resize(self, points: float) -> None:
        """Draw at ``points`` from here on."""

    def _wear_first(self, *faces: F) -> None:
        """Wear the first of ``faces`` that loads; report each one that does not."""
        refused: list[tuple[ErrorSeverity, str]] = []
        for face in faces:
            try:
                self._wear(face)
            except FileNotFoundError as exc:
                refused.append(("warning", str(exc)))
            except FontRejectedError as exc:
                refused.append(("error", str(exc)))
            else:
                self._worn = face.title
                break
        for severity, problem in refused:
            using = f"; using {self._worn}" if self._worn else ""
            self._report(severity, f"{problem}{using}")
        if not self._worn:
            self._report("error", f"no {self.TEXT} font found; reinstall Lux")

    def _report(self, severity: ErrorSeverity, message: str) -> None:
        logger.warning("%s", message)
        self._record_error(severity, message, f"{self.TEXT} font")
