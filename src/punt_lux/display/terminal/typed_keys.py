"""Hold each key stroke until the character it types is known.

An input method hands a character over frames after its key, so a key that types
cannot be sent when it goes down: the program would read it once as a key and
again as text. Strokes leave in the order they happened, so a later stroke waits
behind one whose character is still due. A busy input method hands them over one
at a time, so a stroke is given up only after a silence, however long the whole
queue takes.

Only a key still held repeats. Once its release is queued, its character again
is a new press, and a release that was never read is forgotten with the key.
"""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Callable, Container
from dataclasses import dataclass, replace
from typing import Self, final

from imgui_bundle import imgui

from punt_lux.display.keys.option_key import OptionKey
from punt_lux.display.terminal.keymap import ALT, CTRL, KEYMAP, SHIFT, SUPER
from punt_lux.display.terminal.unshifted_codepoint import UnshiftedCodepoint
from punt_lux.terminal.ffi import lib

__all__ = ["TypedKeys"]

# A dead key or a composing key never types a character of its own, and nothing
# says so when it goes down. This is the silence after which it stops holding
# later strokes back.
_CHARACTER_DUE_S = 0.5
_SPACE = KEYMAP[int(imgui.Key.space)]


@dataclass(frozen=True, slots=True)
class _Stroke:
    """One key event on its way to the program."""

    key: int
    mods: int
    action: int
    text: str = ""
    # When the key went down: strokes of one frame share it and have no order.
    struck: float = 0.0
    # OK to be None: a stroke that awaits no character has no time limit.
    due_by: float | None = None

    @property
    def is_due(self) -> bool:
        """Return whether this stroke's character is still to come."""
        return self.due_by is not None

    @property
    def is_typing(self) -> bool:
        """Return whether this stroke's key puts a character on the line."""
        return TypedKeys.types(self.key)

    @property
    def is_chord(self) -> bool:
        """Return whether this stroke means something without a character.

        Alt does. Option does not where it types: its key started an accent.
        """
        return bool(self.mods & ALT) and not OptionKey.shared().spent_typing(self.mods)

    def is_key_of(self, char: str) -> bool:
        """Return whether ``char``, accents aside, is what this key is labelled."""
        base = unicodedata.normalize("NFD", char)[0].lower()
        if self.key == _SPACE:
            return base == " "
        return ord(base[0]) == UnshiftedCodepoint.of(self.key, "")


@final
class TypedKeys:
    """One terminal's strokes not yet sent, and the keys the program holds down."""

    _queue: list[_Stroke]
    _down: dict[int, str]
    __slots__ = ("_down", "_queue")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._queue = []
        self._down = {}
        return self

    @staticmethod
    def types(key: int) -> bool:
        """Return whether ``key`` puts a character on the line."""
        return key == _SPACE or bool(UnshiftedCodepoint.of(key, ""))

    def forget_due(self) -> None:
        """Drop what is waiting: its characters can no longer be matched to it."""
        self._queue.clear()

    @property
    def has_unsent(self) -> bool:
        """Return whether some stroke has yet to leave."""
        return bool(self._queue)

    def flush(self, emit: Callable[[int, int, str | None, int], bool]) -> bool:
        """Send what awaits no character now and drop the rest.

        For when keys stop being read: a stroke kept for later, Enter above all,
        would act long after it was typed. True if bytes were sent.
        """
        self._queue = [s for s in self._queue if not s.is_due or s.mods & ALT]
        return self.send(math.inf, emit)

    def forget_lifted(self, held: Container[int]) -> None:
        """Forget each key not in held whose release will never be read."""
        releasing = self._releasing()
        self._down = {
            key: text
            for key, text in self._down.items()
            if key in held or key in releasing
        }

    def press(self, key: int, mods: int, now: float) -> None:
        """Queue a key going down, to wait for its character if it types one."""
        stroke = _Stroke(key, mods, lib.GHOSTTY_KEY_ACTION_PRESS, struck=now)
        if stroke.is_typing and not mods & (CTRL | SUPER):
            # Alt may or may not compose a character, and one it composes comes
            # with its key: it gets this frame's characters and no longer.
            wait = 0.0 if mods & ALT else _CHARACTER_DUE_S
            stroke = replace(stroke, due_by=now + wait)
        self._queue.append(stroke)

    def repeat(self, key: int, mods: int) -> None:
        """Queue ImGui's repeat of a held key, unless characters repeat for it.

        A key that typed repeats at the system's rate as more characters, so
        ImGui's own repeat of it would be a second copy.
        """
        stroke = _Stroke(key, mods, lib.GHOSTTY_KEY_ACTION_REPEAT)
        chord = mods & (CTRL | ALT | SUPER)
        if not stroke.is_typing or (chord and self._down.get(key) == ""):
            self._queue.append(stroke)

    def release(self, key: int, mods: int) -> None:
        """Queue a key coming up, behind its own press."""
        self._queue.append(_Stroke(key, mods, lib.GHOSTTY_KEY_ACTION_RELEASE))

    def claim(self, char: str, now: float) -> bool:
        """Give ``char`` to the key waiting for it. False if no key is waiting.

        A key labelled with the character wins over an older one, which is then
        a dead key, though not one struck with it: there the characters give the
        order. A held key's character is its repeat, not a waiting key's. Any
        character shows the input method is still at work, so every stroke still
        due starts its wait again.
        """
        self._wait_again(now)
        if (match := self._waiting_for(char)) is None:
            return False
        struck = self._queue[match].struck
        older = [s for s in self._queue[:match] if not s.is_due or s.struck == struck]
        mate = next((i for i, s in enumerate(older) if s.is_due), len(older))
        older.insert(mate, replace(self._queue[match], text=char, due_by=None))
        self._queue[: match + 1] = older
        return True

    def _wait_again(self, now: float) -> None:
        # Alt's wait is its own frame: a later character must not extend it.
        self._queue = [
            replace(s, due_by=now + _CHARACTER_DUE_S)
            if s.is_due and not s.mods & ALT
            else s
            for s in self._queue
        ]

    def _waiting_for(self, char: str) -> int | None:  # None: no key awaits it
        waiting = [i for i, stroke in enumerate(self._queue) if stroke.is_due]
        labelled = next((i for i in waiting if self._queue[i].is_key_of(char)), None)
        if labelled is not None or char in self._repeatable().values():
            return labelled
        return next(iter(waiting), None)

    def _releasing(self) -> set[int]:
        release = lib.GHOSTTY_KEY_ACTION_RELEASE
        return {s.key for s in self._queue if s.action == release}

    def _repeatable(self) -> dict[int, str]:
        releasing = self._releasing()
        return {k: text for k, text in self._down.items() if k not in releasing}

    def type(self, char: str, mods: int) -> None:
        """Queue a character no key was waiting for: a held key's, or text."""
        key = next(
            (key for key, typed in self._repeatable().items() if typed == char),
            lib.GHOSTTY_KEY_UNIDENTIFIED,
        )
        if key == lib.GHOSTTY_KEY_UNIDENTIFIED:
            action, mods = lib.GHOSTTY_KEY_ACTION_PRESS, mods & ~SHIFT
        else:
            action = lib.GHOSTTY_KEY_ACTION_REPEAT
        self._queue.append(_Stroke(key, mods, action, char))

    def send(
        self, now: float, emit: Callable[[int, int, str | None, int], bool]
    ) -> bool:
        """Send strokes in order up to one still due. True if bytes were sent."""
        sent = False
        while self._queue:
            stroke = self._queue[0]
            if stroke.due_by is not None:
                if now < stroke.due_by:
                    break
                if not stroke.is_chord:  # it typed nothing: nothing to send
                    del self._queue[0]
                    continue
            del self._queue[0]
            sent |= self._send_one(stroke, emit)
        return sent

    def _send_one(
        self, stroke: _Stroke, emit: Callable[[int, int, str | None, int], bool]
    ) -> bool:
        if stroke.action == lib.GHOSTTY_KEY_ACTION_RELEASE:
            # The program never saw this key go down, so it must not see it rise.
            if self._down.pop(stroke.key, None) is None and stroke.is_typing:
                return False
        elif stroke.key != lib.GHOSTTY_KEY_UNIDENTIFIED:
            self._down[stroke.key] = stroke.text
        return emit(stroke.key, stroke.mods, stroke.text or None, stroke.action)
