"""Terminal modifier bits, read from held and just-released physical keys."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from imgui_bundle import imgui

from punt_lux.display.terminal import keymap


class _Keyboard:
    """Stand in for ImGui's modifier state, with or without the macOS swap."""

    def __init__(
        self,
        *,
        held: tuple[str, ...] = (),
        released: tuple[imgui.Key, ...] = (),
        mac: bool = False,
    ) -> None:
        self.Key = imgui.Key
        self._released = released
        self._io = SimpleNamespace(
            config_mac_osx_behaviors=mac,
            **{f"key_{name}": name in held for name in ("shift", "ctrl", "alt")},
            key_super="super" in held,
        )

    def get_io(self) -> SimpleNamespace:
        return self._io

    def is_key_released(self, key: imgui.Key) -> bool:
        return key in self._released


@pytest.mark.parametrize(
    ("mac", "key", "flag"),
    [
        (False, imgui.Key.mod_shift, keymap.SHIFT),
        (False, imgui.Key.mod_ctrl, keymap.CTRL),
        (False, imgui.Key.mod_alt, keymap.ALT),
        (False, imgui.Key.mod_super, keymap.SUPER),
        (True, imgui.Key.mod_super, keymap.CTRL),
        (True, imgui.Key.mod_ctrl, keymap.SUPER),
    ],
)
def test_a_released_modifier_reads_as_its_physical_key(
    monkeypatch: pytest.MonkeyPatch, mac: bool, key: imgui.Key, flag: int
) -> None:
    monkeypatch.setattr(keymap, "imgui", _Keyboard(released=(key,), mac=mac))

    assert keymap.released_mods() == flag
    assert keymap.terminal_mods() == 0


@pytest.mark.parametrize(
    ("mac", "held", "flag"),
    [(False, "ctrl", keymap.CTRL), (True, "super", keymap.CTRL)],
)
def test_held_physical_ctrl_reads_as_ctrl(
    monkeypatch: pytest.MonkeyPatch, mac: bool, held: str, flag: int
) -> None:
    monkeypatch.setattr(keymap, "imgui", _Keyboard(held=(held,), mac=mac))

    assert keymap.terminal_mods() == flag
    assert keymap.released_mods() == 0
