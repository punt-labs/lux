"""WindowHints — a frame's ImGui window-creation size, flags, and tab layout."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

NO_FLAGS: Mapping[str, bool] = MappingProxyType({})


@dataclass(frozen=True, slots=True)
class WindowHints:
    """The initial size, named ImGui flags, and layout mode a frame's window carries.

    A frame whose hints change takes a new ``WindowHints`` (``dataclasses.replace``).
    """

    initial_size: tuple[int, int] | None = None  # PY-TS-14 OK: no declared size
    flags: Mapping[str, bool] = NO_FLAGS
    layout: Literal["tab", "stack"] = "tab"
