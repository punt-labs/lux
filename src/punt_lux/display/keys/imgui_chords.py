"""ImGuiChords -- the one place that reads ImGui key state as chords."""

from __future__ import annotations

from typing import TYPE_CHECKING, final

from imgui_bundle import imgui

from punt_lux.display.keys.chord import Chord, Modifier
from punt_lux.display.keys.key_names import KeyNames

if TYPE_CHECKING:
    from collections.abc import Iterable

__all__ = ["ImGuiChords"]


@final
class ImGuiChords:
    """Read which chords the user pressed this frame.

    The Lux modifier is Ctrl+Shift held together, or Cmd on macOS, where ImGui
    swaps Cmd and Ctrl so ``key_ctrl`` is Cmd. This is the only place that
    decides it; the terminal's clipboard chords ask here too.
    """

    __slots__ = ()

    @staticmethod
    def lux_held() -> bool:
        """Return whether the Lux modifier is down."""
        io = imgui.get_io()
        if io.config_mac_osx_behaviors:
            return bool(io.key_ctrl)
        return bool(io.key_ctrl and io.key_shift)

    def modifiers(self) -> frozenset[Modifier]:
        """Return the logical modifiers held now."""
        io = imgui.get_io()
        held: set[Modifier] = set()
        if self.lux_held():
            held.add(Modifier.LUX)
        elif io.key_ctrl:
            held.add(Modifier.CTRL)
        if io.key_alt:
            held.add(Modifier.ALT)
        # Shift alone, or with Cmd on macOS; with Ctrl on other systems it is Lux.
        if io.key_shift and (io.config_mac_osx_behaviors or not self.lux_held()):
            held.add(Modifier.SHIFT)
        return frozenset(held)

    def pressed(
        self, names: Iterable[str], *, in_name_field: bool = False
    ) -> tuple[Chord, ...]:
        """Return a chord for each named key pressed this frame.

        A text field keeps them all, but a name field, which a chord cancels.
        """
        if imgui.get_io().want_text_input and not in_name_field:
            # Ctrl+Shift+arrows and the like are the text field's to edit with.
            return ()
        keys = [(name, self._imgui_key(name)) for name in sorted(names)]
        # Once per press: a held key's repeats are not new chords.
        down = [
            name
            for name, key in keys
            if key and imgui.is_key_pressed(key, repeat=False)
        ]
        modifiers = self.modifiers()
        return tuple(Chord(name, modifiers) for name in down)

    @staticmethod
    def _imgui_key(name: str) -> imgui.Key | None:  # PY-TS-14 OK: unknown name
        """Return ImGui's key for a chord's key name, none for a name it lacks."""
        if not KeyNames.is_key(name):
            return None
        return imgui.Key.__members__.get(KeyNames.imgui_member(name))
