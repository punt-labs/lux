"""WindowHints — what a frame's window is opened with, as its sender asked."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from punt_lux.wire.model.terminal_origin import TerminalOrigin

NO_FLAGS: Mapping[str, bool] = MappingProxyType({})
_NO_ORIGIN = TerminalOrigin.none()


@dataclass(frozen=True, slots=True)
class WindowHints:
    """The initial size, ImGui flags, tab layout and origin of a frame's window.

    A frame whose hints change takes a new ``WindowHints`` (``dataclasses.replace``).
    """

    initial_size: tuple[int, int] | None = None  # PY-TS-14 OK: no declared size
    flags: Mapping[str, bool] = NO_FLAGS
    layout: Literal["tab", "stack"] = "tab"
    origin: TerminalOrigin = _NO_ORIGIN  # the terminal it was first sent from
