"""InterfaceFont -- the face and size the person chose for the interface."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Protocol, Self, final

from punt_lux.display.fonts import FontLoader
from punt_lux.display.interface_face import InterfaceFace
from punt_lux.display.settings import INTERFACE_FACE, INTERFACE_SIZE

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.settings import Choice, SettingsStore

__all__ = ["InterfaceFont"]


class _Callbacks(Protocol):
    """The two moments HelloImGui gives an application to change its fonts."""

    load_additional_fonts: Callable[[], None]
    pre_new_frame: Callable[[], None]


class _Runner(Protocol):
    """The part of HelloImGui's runner parameters this sets."""

    @property
    def callbacks(self) -> _Callbacks: ...


@final
class InterfaceFont:
    """Hold the two choices, and have the atlas follow them between frames.

    A choice only changes what is asked for. ImGui may hold a face while a frame
    is being painted, so the atlas is changed before the next frame begins.
    """

    _face: Choice[str]
    _size: Choice[float]
    _loaded: str  # the face the atlas was asked for; empty until there is one
    __slots__ = ("_face", "_loaded", "_size")

    _STEP: ClassVar[float] = 1.0  # points

    def __new__(cls, face: Choice[str], size: Choice[float]) -> Self:
        self = super().__new__(cls)
        self._face = face
        self._size = size
        self._loaded = ""
        return self

    @classmethod
    def from_store(cls, store: SettingsStore) -> Self:
        """Take both choices from ``store``."""
        return cls(store.choice(INTERFACE_FACE), store.choice(INTERFACE_SIZE))

    @property
    def faces(self) -> tuple[InterfaceFace, ...]:
        """The faces on offer."""
        return InterfaceFace.offered()

    @property
    def face(self) -> str:
        """The name of the face chosen."""
        return self._face.value

    @property
    def points(self) -> float:
        """The size chosen, in points."""
        return self._size.value

    @property
    def scale(self) -> float:
        """The size chosen as a multiple of the default size."""
        return self._size.value / INTERFACE_SIZE.default

    @property
    def can_grow(self) -> bool:
        """Whether a size one step larger is allowed."""
        return self._size.value + self._STEP <= INTERFACE_SIZE.high

    @property
    def can_shrink(self) -> bool:
        """Whether a size one step smaller is allowed."""
        return self._size.value - self._STEP >= INTERFACE_SIZE.low

    @property
    def is_default_size(self) -> bool:
        """Whether the size is the one in force when nobody has chosen."""
        return self._size.value == INTERFACE_SIZE.default

    def choose_face(self, name: str) -> None:
        """Take on the face called ``name``."""
        self._face.choose(INTERFACE_FACE.accept(name))

    def grow(self) -> None:
        """Take on a size one point larger, up to the largest."""
        self._resize(self._size.value + self._STEP)

    def shrink(self) -> None:
        """Take on a size one point smaller, down to the smallest."""
        self._resize(self._size.value - self._STEP)

    def reset(self) -> None:
        """Take on the default size."""
        self._resize(INTERFACE_SIZE.default)

    def configure(self, params: _Runner) -> None:
        """Have the window load the chosen face, and follow later choices."""
        params.callbacks.load_additional_fonts = self.load
        params.callbacks.pre_new_frame = self.follow

    def load(self) -> None:
        """Fill the window's empty atlas; call it once, before the first frame."""
        FontLoader.load(InterfaceFace.nearest(self._face.value))
        self._loaded = self._face.value
        FontLoader.resize(self._size.value)

    def follow(self) -> None:
        """Make the choices true for the frame about to begin."""
        if self._loaded and self._loaded != self._face.value:
            FontLoader.wear(InterfaceFace.nearest(self._face.value))
            self._loaded = self._face.value
        FontLoader.resize(self._size.value)

    def _resize(self, points: float) -> None:
        self._size.choose(INTERFACE_SIZE.nearest(points))
