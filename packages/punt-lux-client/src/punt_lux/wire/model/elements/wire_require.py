"""``WireRequire`` — shared wire-boundary isinstance-or-raise checks (PY-EH-1).

A small, reusable pair of type checks for decoding untyped wire values (JSON
``list``/``dict``): return the value narrowed to the expected type, or raise
naming ``where`` and the offending value's actual type. Extracted out of
``tree_node.py`` so a recursive decoder's own module keeps a low, unavoidable
function count — any element with a recursive wire-decoded value family can
reuse it rather than duplicating the two checks.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import ClassVar, cast, final

from punt_lux.wire.model.patch_value_error import PatchValueError

__all__ = ["WireRequire"]


@final
class WireRequire:
    """Stateless isinstance-or-raise checks naming ``where`` on failure."""

    # ``int(x, 16)`` accepts signs and whitespace, so the shape is checked first.
    _HEX_COLOR: ClassVar[re.Pattern[str]] = re.compile(
        r"#(?:[0-9A-Fa-f]{2}){3,4}", re.ASCII
    )

    __slots__ = ()

    @staticmethod
    def list_(raw: object, loc: str) -> list[object]:
        """Return ``raw`` as a ``list``, or raise naming ``loc``."""
        if not isinstance(raw, list):
            raise PatchValueError(
                f"{loc} must be a list of nodes; got {type(raw).__name__}"
            )
        return cast("list[object]", raw)

    @staticmethod
    def mapping(raw: object, where: str) -> Mapping[str, object]:
        """Return ``raw`` as a ``Mapping``, or raise naming ``where``."""
        if not isinstance(raw, Mapping):
            raise PatchValueError(
                f"{where} must be a mapping; got {type(raw).__name__}"
            )
        return cast("Mapping[str, object]", raw)

    @staticmethod
    def string(raw: object, message: str) -> str:
        """Return ``raw`` as a ``str``, or raise ``message`` naming its actual value."""
        if not isinstance(raw, str):
            raise PatchValueError(f"{message}; got {raw!r}")
        return raw

    @staticmethod
    def boolean(raw: object, message: str) -> bool:
        """Return ``raw`` as a ``bool``, or raise ``message`` naming its value."""
        if not isinstance(raw, bool):
            raise ValueError(f"{message}; got {raw!r}")
        return raw

    @staticmethod
    def color(raw: object, where: str) -> str:
        """Return ``raw`` as a hex colour or ``""`` (the default), else raise.

        A malformed colour is refused at the boundary, naming ``where``, so the
        renderer never meets one and never has to complain on every frame.
        """
        text = WireRequire.string(raw, f"{where} must be a string")
        return WireRequire._checked_hex(text, where) if text else text

    @staticmethod
    def _checked_hex(text: str, where: str) -> str:
        """Return ``text`` if it is ``#`` and 6 or 8 ASCII hex digits, else raise."""
        if not WireRequire._HEX_COLOR.fullmatch(text):
            msg = f"{where} must be '#RRGGBB' or '#RRGGBBAA'; got {text!r}"
            raise ValueError(msg)
        return text
