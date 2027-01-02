"""KeyCatalogue is the one source of each action's wording and group."""

from __future__ import annotations

from punt_lux.display.keys.key_listing import KeyCatalogue


def _listing() -> dict[str, list[str]]:
    rows = KeyCatalogue.listing(lambda action: action.value)
    return {g.title: [e.label for e in g.entries] for g in rows}


def test_the_keys_panel_groups_end_with_rooms_then_display() -> None:
    assert list(_listing()) == ["Frames", "Focus", "Layout", "Rooms", "Display"]


def test_the_frames_group_names_the_frame_actions() -> None:
    assert _listing()["Frames"] == [
        "New Terminal",
        "New Terminal On...",
        "Rename Terminal",
        "Close Frame",
        "Dock Frame",
        "Undock Frame",
        "Float / Tile Frame",
        "Full Screen",
    ]


def test_the_focus_and_layout_groups_keep_their_wording() -> None:
    listing = _listing()
    assert listing["Focus"] == ["Focus Left", "Focus Up", "Focus Right", "Focus Down"]
    assert listing["Layout"] == [
        "Swap Left",
        "Swap Right",
        "Swap Up",
        "Swap Down",
        "Toggle Split",
    ]


def test_the_display_group_holds_keys_and_frame_names() -> None:
    assert _listing()["Display"] == ["Keyboard shortcuts", "Frame Names"]
