"""KeyNames -- the keys a chord can name, and the ImGui key each one is."""

from __future__ import annotations

from string import ascii_uppercase, digits
from typing import ClassVar, Self, final

__all__ = ["KeyNames"]


@final
class KeyNames:
    """Own the table from a chord's key name to ImGui's name for that key.

    A letter or digit names itself (``K``, ``7``). A punctuation key is written
    as its character (``=``, ``;``) and ImGui calls it by a word. Every other key
    is a word a chord spells (``Return``, ``PageUp``, ``F5``).
    """

    _WORDS: ClassVar[dict[str, str]] = {
        "Return": "enter",
        "Left": "left_arrow",
        "Right": "right_arrow",
        "Up": "up_arrow",
        "Down": "down_arrow",
        "Home": "home",
        "End": "end",
        "PageUp": "page_up",
        "PageDown": "page_down",
        "Tab": "tab",
        "Space": "space",
        "Escape": "escape",
        "Backspace": "backspace",
        "Delete": "delete",
        "Insert": "insert",
        **{f"F{n}": f"f{n}" for n in range(1, 13)},
    }
    _PUNCTUATION: ClassVar[dict[str, str]] = {
        "/": "slash",
        ",": "comma",
        "-": "minus",
        ".": "period",
        "=": "equal",
        ";": "semicolon",
        "'": "apostrophe",
        "[": "left_bracket",
        "]": "right_bracket",
        "\\": "backslash",
        "`": "grave_accent",
    }
    _ALL: ClassVar[dict[str, str]] = {
        **{c: c.lower() for c in ascii_uppercase},
        **{d: f"_{d}" for d in digits},
        **_PUNCTUATION,
        **_WORDS,
    }
    _BY_LOWER: ClassVar[dict[str, str]] = {name.lower(): name for name in _ALL}

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @classmethod
    def named(cls, text: str) -> str:
        """Return the key ``text`` spells as a chord names it, or ``text`` as is.

        ``k`` is ``K`` and ``pageup`` is ``PageUp``; a name no key has comes back
        unchanged, for :meth:`is_key` to refuse.
        """
        return cls._BY_LOWER.get(text.lower(), text)

    @classmethod
    def is_key(cls, name: str) -> bool:
        """Return whether ``name`` is a key the Display reads."""
        return name in cls._ALL

    @classmethod
    def imgui_member(cls, name: str) -> str:
        """Return the member name ImGui's ``Key`` has for ``name``.

        Raises:
            ValueError: ``name`` is no key the Display reads.
        """
        try:
            return cls._ALL[name]
        except KeyError:
            msg = f"unknown key {name!r}"
            raise ValueError(msg) from None
