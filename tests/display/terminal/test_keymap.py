"""Terminal modifier bits, read from the physical keys held."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from punt_lux.display.terminal import keymap


@pytest.mark.parametrize(
    ("mac", "held", "flag"),
    [
        (False, "shift", keymap.SHIFT),
        (False, "ctrl", keymap.CTRL),
        (False, "alt", keymap.ALT),
        (False, "super", keymap.SUPER),
        (True, "super", keymap.CTRL),
        (True, "ctrl", keymap.SUPER),
    ],
)
def test_a_held_modifier_reads_as_its_physical_key(
    monkeypatch: pytest.MonkeyPatch, mac: bool, held: str, flag: int
) -> None:
    io = SimpleNamespace(
        config_mac_osx_behaviors=mac,
        **{f"key_{name}": name == held for name in ("shift", "ctrl", "alt", "super")},
    )
    monkeypatch.setattr(keymap, "imgui", SimpleNamespace(get_io=lambda: io))

    assert keymap.terminal_mods() == flag
