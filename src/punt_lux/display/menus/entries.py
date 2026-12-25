"""The leaf entries a Lux menu is built from: items and separators.

Every entry renders itself, so a menu is a list of objects rather than a block of
render code. Two surfaces that hold the same entry objects therefore show the
same menu and route a click the same way — the entry carries its own action.

``imgui`` is typed ``Any`` throughout: imgui_bundle ships no type stubs, and the
entries only ever call into it, never construct its types.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, Self, final, runtime_checkable

from punt_lux.display.keys.chord import Platform
from punt_lux.display.keys.key_map import MenuBinding, MenuShortcut
from punt_lux.display.keys.shortcut import Shortcut
from punt_lux.display.theme.scale import Scale

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from punt_lux.display.keys.hub_item_chords import HubItemChords

__all__ = ["MenuEntry", "MenuItem", "MenuSeparator"]


@runtime_checkable
class MenuEntry(Protocol):
    """Something that draws itself inside an open menu."""

    def render(self, imgui: Any) -> bool:
        """Render this entry and return whether the user activated it."""
        ...

    def bindings(self) -> Iterator[MenuBinding]:
        """Yield each shortcut at or under this entry, with the action it fires."""
        ...

    def rekeyed(self, chords: HubItemChords, /) -> MenuEntry:
        """Return this entry showing and binding the chords ``chords`` gives."""
        ...

    def items(self) -> Iterator[MenuItem]:
        """Yield each clickable line at or under this entry."""
        ...


@final
class MenuItem:
    """One line in a menu: a label, the state it shows, and what a click does."""

    _label: str
    _shortcut: str
    _item_id: str
    _checked: bool
    _enabled: bool
    _activate: Callable[[], None]
    __slots__ = (
        "_activate",
        "_checked",
        "_enabled",
        "_item_id",
        "_label",
        "_shortcut",
    )

    def __new__(
        cls,
        label: str,
        activate: Callable[[], None],
        *,
        shortcut: str = "",
        item_id: str = "",
        checked: bool = False,
        enabled: bool = True,
    ) -> Self:
        self = super().__new__(cls)
        self._label = label
        self._shortcut = shortcut
        self._item_id = item_id
        self._checked = checked
        self._enabled = enabled
        self._activate = activate
        return self

    @classmethod
    def toggle(cls, label: str, activate: Callable[[], None], *, checked: bool) -> Self:
        """Return an item that carries a check mark while *checked* holds."""
        return cls(label, activate, checked=checked)

    @classmethod
    def inert(cls, label: str, *, shortcut: str = "", enabled: bool = True) -> Self:
        """Return an item whose click does nothing.

        A replicated item without a routable id lands here: it still reads as
        part of the menu, but the display never invents an id to send back.
        """
        return cls(label, cls._nothing, shortcut=shortcut, enabled=enabled)

    @classmethod
    def caption(cls, label: str) -> Self:
        """Return a greyed line the user can read but not click."""
        return cls.inert(label, enabled=False)

    def counted(self, ordinal: int) -> Self:
        """Return this item numbered ``(n)`` after its label, keeping its id salt.

        Ordinal 1 is the item as it is.
        """
        if ordinal == 1:
            return self
        head, salt, tail = self._label.partition("##")
        return type(self)(
            f"{head} ({ordinal}){salt}{tail}",
            self._activate,
            shortcut=self._shortcut,
            item_id=self._item_id,
            checked=self._checked,
            enabled=self._enabled,
        )

    def rekeyed(self, chords: HubItemChords) -> Self:
        """Return this item with the shortcut ``chords`` gives it, as it is if none."""
        return type(self)(
            self._label,
            self._activate,
            shortcut=chords.shortcut_for(self._item_id, self._shortcut),
            item_id=self._item_id,
            checked=self._checked,
            enabled=self._enabled,
        )

    @property
    def key(self) -> str:
        """Return what tells this item from every other: its salted label."""
        return self._label

    def activate(self) -> None:
        """Do what a click on this item does."""
        self._activate()

    def items(self) -> Iterator[MenuItem]:
        """Yield this item."""
        yield self

    def bindings(self) -> Iterator[MenuBinding]:
        """Yield this item's shortcut with its action, when it is enabled.

        A disabled item yields nothing, so its key chord cannot fire it. The key
        is the label with its ``##`` salt, unique to one Hub's item.
        """
        if self._is_bindable:
            yield MenuBinding(MenuShortcut(self._label, self._shortcut), self._activate)

    @property
    def _is_bindable(self) -> bool:
        """Return whether a key chord may fire this item: enabled, with a shortcut."""
        return self._enabled and bool(self._shortcut)

    @property
    def label(self) -> str:
        """Return the visible text: before any ``##`` salt, ZWSP guards removed."""
        return self._label.split("##", 1)[0].replace(chr(0x200B), "")

    def render(self, imgui: Any) -> bool:
        """Render the item, running its action when the user clicks it."""
        clicked, _ = imgui.menu_item(
            self._label,
            Shortcut.shown(self._shortcut, Platform.current()),
            self._checked,
            self._enabled,
        )
        if clicked:
            self._activate()
        return bool(clicked)

    @staticmethod
    def _nothing() -> None:
        """Do nothing — the action of an item that has none."""


@final
class MenuSeparator:
    """A rule between groups of items."""

    __slots__ = ()

    def items(self) -> Iterator[MenuItem]:
        """Yield nothing: a rule is not clickable."""
        return iter(())

    def bindings(self) -> Iterator[MenuBinding]:
        """Yield nothing: a rule has no shortcut."""
        return iter(())

    def rekeyed(self, _chords: HubItemChords, /) -> Self:
        """Return this rule; it has no shortcut to change."""
        return self

    def render(self, imgui: Any) -> bool:
        """Draw the rule. A separator can never be activated."""
        # 4 px above the line and below it, between items 28 px apart.
        x = imgui.get_style().item_spacing.x
        imgui.push_style_var(imgui.StyleVar_.item_spacing.value, (x, Scale.px(11.0)))
        imgui.set_cursor_pos_y(imgui.get_cursor_pos_y() - Scale.px(3.0))
        self._rule(imgui)
        imgui.pop_style_var()
        return False

    @staticmethod
    def _rule(imgui: Any) -> None:
        """Draw the line across the menu, 4 px in from inside each border.

        ImGui's own separator stops at the items' text inset.
        """
        origin = imgui.get_window_pos()
        inset = Scale.px(5.0)  # the 1 px border and 4 px of room
        y = imgui.get_cursor_screen_pos().y
        height = Scale.px(1.0)
        draw = imgui.get_window_draw_list()
        draw.push_clip_rect_full_screen()
        draw.add_rect_filled(
            (origin.x + inset, y),
            (origin.x + imgui.get_window_width() - inset, y + height),
            imgui.get_color_u32(imgui.Col_.separator.value),
        )
        draw.pop_clip_rect()
        imgui.dummy(imgui.ImVec2(0.0, height))
