"""The replicated menu tree, checked where it arrives.

The socket is a boundary: a Hub-sent payload is not a menu until it has
passed here, rejected whole and named if malformed, so nothing downstream
re-checks a field. Accepted shapes match the Hub's own: a menu of entries,
an action carrying the id a click routes to, and the ``"---"`` separator;
an id-less entry that isn't that separator is malformed.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, cast, final

from punt_lux.display.menus.hidden_id import MenuHiddenId
from punt_lux.display.menus.menu_click import ClickTarget
from punt_lux.display.menus.project_ref import NO_PROJECT, ProjectRef
from punt_lux.display.menus.wire_field import WireField

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping, Sequence

    from punt_lux.display.menus.project_ref import ProjectGroup
    from punt_lux.wire.model.identity import HubId

logger = logging.getLogger(__name__)

__all__ = [
    "SEPARATOR_LABEL",
    "WireAction",
    "WireEntry",
    "WireLine",
    "WireLineAt",
    "WireMenu",
    "WireSeparator",
]

# A line of a menu: something to read, and at most something to click.
type WireLine = WireAction | WireSeparator
# An entry under a menu: a nested menu, or one of its lines.
type WireEntry = WireMenu | WireLine
# The path to one line, outermost menu first, and the line itself.
type WireLineAt = tuple[tuple[str, ...], WireLine]

# The label that stands in for a separator in an untyped menu payload.
SEPARATOR_LABEL = "---"

# The key that makes an entry a nested menu rather than a line.
_ITEMS = "items"
_LABEL = "label"


@final
class WireSeparator:
    """The rule between groups of entries: a line with nothing to click."""

    __slots__ = ()

    @classmethod
    def of_payload(cls, entry: Mapping[str, object], *, field: WireField) -> Self:
        """Return the separator *entry* describes, or reject an id-less line."""
        field.at("label").literal(entry.get("label"), SEPARATOR_LABEL)
        return cls()

    @property
    def label(self) -> str:
        """Return the text this line reads."""
        return SEPARATOR_LABEL

    @property
    def item_id(self) -> str:
        """Return the id a click routes to — a separator routes nowhere."""
        return ""

    def owned_by(self, _hub: HubId) -> Self:
        """Return this rule; it has no Hub to route to."""
        return self

    def lines(self, path: tuple[str, ...]) -> Iterator[WireLineAt]:
        """Yield this line and the menus it sits under."""
        yield path, self


@final
class WireAction:
    """One clickable line: what it reads, what it clicks to, and how it shows."""

    _label: str
    _item_id: str
    _shortcut: str
    _enabled: bool
    _frame_id: str | None
    _hub: HubId | None
    __slots__ = ("_enabled", "_frame_id", "_hub", "_item_id", "_label", "_shortcut")

    def __new__(
        cls,
        label: str,
        item_id: str,
        *,
        shortcut: str = "",
        enabled: bool = True,
        frame_id: str | None = None,
        hub: HubId | None = None,
    ) -> Self:
        self = super().__new__(cls)
        self._label = label
        self._item_id = item_id
        self._shortcut = shortcut
        self._enabled = enabled
        self._frame_id = frame_id
        self._hub = hub
        return self

    @classmethod
    def of_payload(cls, entry: Mapping[str, object], *, field: WireField) -> Self:
        """Return the action *entry* describes, rejecting any malformed field."""
        return cls(
            field.at("label").text(entry.get("label")),
            field.at("id").text(entry.get("id")),
            shortcut=field.at("shortcut").optional_text(entry.get("shortcut"), ""),
            enabled=field.at("enabled").flag(entry.get("enabled"), default=True),
            frame_id=field.at("frame_id").optional_text_or_none(entry.get("frame_id")),
        )

    def counted(self, ordinal: int) -> Self:
        """Return this line numbered ``(n)`` after its label; ordinal 1 is as is."""
        if ordinal == 1:
            return self
        return type(self)(
            f"{self._label} ({ordinal})",
            self._item_id,
            shortcut=self._shortcut,
            enabled=self._enabled,
            frame_id=self._frame_id,
            hub=self._hub,
        )

    def led_by(self, machine: str) -> Self:
        """Return this line reading ``machine :: label``, so two machines differ."""
        return type(self)(
            f"{machine} :: {self._label}",
            self._item_id,
            shortcut=self._shortcut,
            enabled=self._enabled,
            frame_id=self._frame_id,
            hub=self._hub,
        )

    def owned_by(self, hub: HubId) -> Self:
        """Return this line routing its clicks to *hub*."""
        return type(self)(
            self._label,
            self._item_id,
            shortcut=self._shortcut,
            enabled=self._enabled,
            frame_id=self._frame_id,
            hub=hub,
        )

    @property
    def held_key(self) -> tuple[HubId | None, str]:
        """Return what tells this command from every other: its Hub and item id."""
        return (self._hub, self._item_id)

    @property
    def label(self) -> str:
        """Return the text this line reads."""
        return self._label

    @property
    def item_id(self) -> str:
        """Return the id a click on this line routes to."""
        return self._item_id

    @property
    def shortcut(self) -> str:
        """Return the accelerator shown beside the label, empty when there is none."""
        return self._shortcut

    @property
    def enabled(self) -> bool:
        """Return whether the user may activate this line."""
        return self._enabled

    @property
    def frame_id(self) -> str | None:
        """Return the frame this action owns, or ``None`` if it owns none."""
        return self._frame_id

    def imgui_label(self, hub_token: str) -> str:
        """Return the display's hidden ImGui id for this clickable line.

        The visible label is salted with ``(hub, item id)`` so two lines that
        read the same never collide; :class:`MenuHiddenId` guards every component
        so a ``#`` in the label, hub token, or id cannot forge the id syntax. This
        derivation reads the line's own label and id, so it belongs on the line.
        """
        return MenuHiddenId.compose(self._label, hub_token, self._item_id)

    def click_target(self, menu_label: str) -> ClickTarget:
        """Return what a click on this line reports, under the menu ``menu_label``.

        Bundles the line's own label, id, and frame with its parent menu's label
        — the click identity is the line's own data, so composing it belongs on
        the line rather than on the decoder that reaches into three fields for it.
        """
        return ClickTarget(
            menu_label, self._label, self._item_id, self._frame_id, self._hub
        )

    def lines(self, path: tuple[str, ...]) -> Iterator[WireLineAt]:
        """Yield this line and the menus it sits under."""
        yield path, self


def _text_or_empty(menu: Mapping[str, object], key: str) -> str:
    """Return the optional string field *key*; any other value reads as absent."""
    value = menu.get(key)
    return value if isinstance(value, str) else ""


@final
class WireMenu:
    """A replicated menu: its label, and the entries the Hub sent under it."""

    _label: str
    _owner: str
    _host: str
    _project: ProjectRef
    _entries: tuple[WireEntry, ...]
    _hub: HubId | None
    __slots__ = ("_entries", "_host", "_hub", "_label", "_owner", "_project")

    def __new__(
        cls,
        label: str,
        entries: Sequence[WireEntry],
        owner: str = "",
        host: str = "",
        project: ProjectRef = NO_PROJECT,
        hub: HubId | None = None,
    ) -> Self:
        self = super().__new__(cls)
        self._label = label
        self._owner = owner
        self._host = host
        self._project = project
        self._entries = tuple(entries)
        self._hub = hub
        return self

    @classmethod
    def accepted(
        cls,
        payloads: Sequence[object],
        *,
        origin: str,
        hub: HubId,
        bar: str = "menu",
        kind: str = "menus",
    ) -> tuple[Self, ...]:
        """Return the menus of *payloads* that are well-formed, logging the rest.

        Rejection is per top-level menu: one malformed payload costs its own
        menu, not the whole bar, and a fault in a nested field costs the whole
        top-level menu it sits in, its valid siblings included. *origin* names
        where the menus arrived and *hub* who sent them, so the logged rejection
        locates the menu as well as the field. *bar* is what the menu is called
        on screen and *kind* what its entries are; a dropped menu that names
        itself is logged by that name, so a bad Services menu is not reported as
        a Projects one. When payloads arrived and none was accepted, the log says
        that Hub's *kind* have left the bar.
        """
        menus: list[Self] = []
        for index, payload in enumerate(payloads):
            field = WireField(origin).at(index)
            try:
                menus.append(cls.of_payload(payload, field=field))
            except ValueError as exc:
                cls._report_dropped(hub, cls._called(payload, bar), origin, exc)
        cls._report_none_accepted(hub, bar, kind, payloads, menus)
        return tuple(menus)

    @staticmethod
    def _called(payload: object, bar: str) -> str:
        """Return *bar* followed by the menu's own label, when it declares one."""
        label = (
            cast("dict[str, object]", payload).get(_LABEL)
            if isinstance(payload, dict)
            else None
        )
        return f"{bar} {label[:64]!r}" if isinstance(label, str) else bar

    @staticmethod
    def _report_dropped(hub: HubId, bar: str, origin: str, exc: ValueError) -> None:
        """Log that one top-level menu *hub* sent was dropped whole, and why."""
        logger.error(
            "Hub %r sent a malformed %s (%s); the whole top-level menu,"
            " every submenu under it, was dropped: %s",
            hub,
            bar,
            origin,
            exc,
        )

    @staticmethod
    def _report_none_accepted(
        hub: HubId,
        bar: str,
        kind: str,
        payloads: Sequence[object],
        menus: Sequence[object],
    ) -> None:
        """Log that nothing *hub* sent for *bar* was accepted, if it sent anything."""
        if not payloads or menus:
            return
        logger.error(
            "Nothing Hub %r sent for the %s was accepted; its %s have left the bar",
            hub,
            bar,
            kind,
        )

    @classmethod
    def of_payload(cls, payload: object, *, field: WireField) -> Self:
        """Return the menu *payload* describes, or reject it by field name.

        A missing ``items`` key reads as no entries; a present one must be a
        list of nested menus, actions, or separators.
        """
        menu = field.mapping(payload)
        items = field.at(_ITEMS).sequence(menu.get(_ITEMS, ()))
        return cls(
            field.at("label").text(menu.get("label")),
            [
                cls._entry_of(item, field=field.at(_ITEMS).at(index))
                for index, item in enumerate(items)
            ],
            _text_or_empty(menu, "owner"),
            cls._declared(menu, field, "host").strip(),
            cls._project_of(menu, field),
        )

    @staticmethod
    def _declared(menu: Mapping[str, object], field: WireField, key: str) -> str:
        """Return the declared string *key* exactly as sent; absent reads as none.

        One that is present must be a string: ``null``, a number or a list is
        malformed, not an absent value.
        """
        value = menu.get(key, "")
        if value is None:
            msg = f"{field.at(key).loc}: expected a string, got None"
            raise ValueError(msg)
        return field.at(key).optional_text(value, "")

    @classmethod
    def _project_of(cls, menu: Mapping[str, object], field: WireField) -> ProjectRef:
        """Return the declared project; a project and base come together or not at all.

        The project is kept exactly as sent -- a trailing space or a
        non-breaking space makes another project -- and the base is read
        without its padding, as a name.
        """
        project = cls._declared(menu, field, "project")
        base = cls._declared(menu, field, "base").strip()
        if bool(project) != bool(base):
            missing, present = ("base", "project") if project else ("project", "base")
            at = field.at(missing).loc
            msg = f"{at}: a {present} is declared without its {missing}"
            raise ValueError(msg)
        return ProjectRef(project, base)

    @property
    def host(self) -> str:
        """Return the machine this submenu's clients declared, or ``""``."""
        return self._host

    @property
    def label(self) -> str:
        """Return the title this menu shows."""
        return self._label

    @property
    def base(self) -> str:
        """Return this menu's name before any number its Hub gave it."""
        return self._project.base_or(self._label)

    def project(self, hub: HubId) -> ProjectGroup:
        """Return the project this submenu is, as sent by *hub*."""
        return self._project.group(hub, self._host, self._label)

    @property
    def entries(self) -> tuple[WireEntry, ...]:
        """Return the entries under this menu, in the order the Hub sent them."""
        return self._entries

    def imgui_label(self, default_hub: HubId) -> str:
        """Return the display's hidden ImGui id for this menu heading.

        The visible label is salted with ``(hub, owner, label)`` so neither two
        Hubs' nor two sessions' same-named headings collide: the owner segment
        separates same-labelled menus from different agent sessions aggregated
        onto one Hub bar. The Hub is the one this menu is assigned to, else
        *default_hub*. :class:`MenuHiddenId` guards every component — label,
        hub token, AND owner — so a ``#`` in any of them cannot forge the id
        syntax. This derivation reads the menu's own label and owner, so it
        belongs on the menu, not its renderer.
        """
        hub = default_hub if self._hub is None else self._hub
        return MenuHiddenId.compose(
            self._label,
            hub.wire_token,
            self._owner,
            self._label,
            self._host,
        )

    def owned_project(self) -> ProjectGroup:
        """Return the project this submenu is, as the Hub it is assigned to sent it."""
        if self._hub is None:
            msg = f"menu {self._label!r} is not assigned to a Hub"
            raise ValueError(msg)
        return self.project(self._hub)

    def owned_by(self, hub: HubId) -> Self:
        """Return this menu and everything under it routing its clicks to *hub*."""
        return type(self)(
            self._label,
            [entry.owned_by(hub) for entry in self._entries],
            self._owner,
            self._host,
            self._project,
            hub,
        )

    def with_lines_led_by(self, machine: str) -> Self:
        """Return this menu with each direct command led by *machine*."""
        return self.joined_with(
            [
                entry.led_by(machine) if isinstance(entry, WireAction) else entry
                for entry in self._entries
            ]
        )

    def titled(self, title: Callable[[WireMenu], str]) -> Self:
        """Return this menu with each direct submenu shown under the title given."""
        return self.joined_with(
            [self._retitled(entry, title) for entry in self._entries]
        )

    @staticmethod
    def _retitled(entry: WireEntry, title: Callable[[WireMenu], str]) -> WireEntry:
        """Return *entry* under the title *title* gives it if it is a submenu."""
        if not isinstance(entry, WireMenu):
            return entry
        return WireMenu(
            title(entry),
            entry.entries,
            entry._owner,
            entry._host,
            entry._project,
            entry._hub,
        )

    def joined_with(self, entries: Sequence[WireEntry]) -> Self:
        """Return this menu, its attributes kept, holding *entries* instead."""
        return type(self)(
            self._label, entries, self._owner, self._host, self._project, self._hub
        )

    def lines(self, path: tuple[str, ...] = ()) -> Iterator[WireLineAt]:
        """Yield every line under this menu, each with the menus it sits under."""
        here = (*path, self._label)
        for entry in self._entries:
            yield from entry.lines(here)

    @classmethod
    def _entry_of(cls, item: object, *, field: WireField) -> WireEntry:
        """Return the entry *item* describes: a nested menu, an action, or a rule.

        An entry carrying its own ``items`` is a menu (how the Hub nests a
        client under ``Projects``); one carrying an id is an action; else it
        must be the separator.
        """
        entry = field.mapping(item)
        if _ITEMS in entry:
            return cls.of_payload(entry, field=field)
        if entry.get("id") is None:
            return WireSeparator.of_payload(entry, field=field)
        return WireAction.of_payload(entry, field=field)
