"""The replicated menu tree, checked where it arrives.

The socket is a boundary: a Hub-sent payload is not a menu until it has
passed here, rejected whole and named if malformed, so nothing downstream
re-checks a field. Accepted shapes match the Hub's own: a menu of entries,
an action carrying the id a click routes to, and the ``"---"`` separator;
an id-less entry that isn't that separator is malformed.
"""

from __future__ import annotations

import logging
from functools import partial
from itertools import chain
from operator import attrgetter
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.distinct_text import DistinctText
from punt_lux.display.menus.hidden_id import MenuHiddenId
from punt_lux.display.menus.menu_click import ClickTarget
from punt_lux.display.menus.project_ref import NO_PROJECT, ProjectRef
from punt_lux.display.menus.wire_field import WireField

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping, Sequence

    from punt_lux.display.menus.project_ref import ProjectGroup
    from punt_lux.display.replica.settled_titles import SettledTitles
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
    __slots__ = ("_enabled", "_frame_id", "_item_id", "_label", "_shortcut")

    def __new__(
        cls,
        label: str,
        item_id: str,
        *,
        shortcut: str = "",
        enabled: bool = True,
        frame_id: str | None = None,
    ) -> Self:
        self = super().__new__(cls)
        self._label = label
        self._item_id = item_id
        self._shortcut = shortcut
        self._enabled = enabled
        self._frame_id = frame_id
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
        )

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
        return ClickTarget(menu_label, self._label, self._item_id, self._frame_id)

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
    __slots__ = ("_entries", "_host", "_label", "_owner", "_project")

    def __new__(
        cls,
        label: str,
        entries: Sequence[WireEntry],
        owner: str = "",
        host: str = "",
        project: ProjectRef = NO_PROJECT,
    ) -> Self:
        self = super().__new__(cls)
        self._label = label
        self._owner = owner
        self._host = host
        self._project = project
        self._entries = tuple(entries)
        return self

    @classmethod
    def accepted(cls, payloads: Sequence[object], *, origin: str) -> tuple[Self, ...]:
        """Return the menus of *payloads* that are well-formed, logging the rest.

        Rejection is per top-level menu: one malformed payload costs its own
        menu, not the whole bar, and a fault in a nested field costs the whole
        top-level menu it sits in, its valid siblings included. *origin* names
        where the menus arrived, so the logged rejection locates the menu as
        well as the field.
        """
        menus: list[Self] = []
        for index, payload in enumerate(payloads):
            field = WireField(origin).at(index)
            try:
                menus.append(cls.of_payload(payload, field=field))
            except ValueError as exc:
                logger.error("Rejected a replicated menu: %s", exc)
        return tuple(menus)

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
            cls._declared(menu, field, "host"),
            cls._project_of(menu, field),
        )

    @staticmethod
    def _declared(menu: Mapping[str, object], field: WireField, key: str) -> str:
        """Return the declared string *key*; absent, empty or blank reads as none.

        One that is present must be a string: ``null``, a number or a list is
        malformed, not an absent value.
        """
        value = menu.get(key, "")
        if value is None:
            msg = f"{field.at(key).loc}: expected a string, got None"
            raise ValueError(msg)
        return field.at(key).optional_text(value, "").strip()

    @classmethod
    def _project_of(cls, menu: Mapping[str, object], field: WireField) -> ProjectRef:
        """Return the declared project; one without its base name is malformed."""
        project = cls._declared(menu, field, "project")
        base = cls._declared(menu, field, "base")
        if project and not base:
            msg = f"{field.at('base').loc}: a project is declared without its base"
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

    def imgui_label(self, hub_token: str) -> str:
        """Return the display's hidden ImGui id for this menu heading.

        The visible label is salted with ``(hub, owner, label)`` so neither two
        Hubs' nor two sessions' same-named headings collide: the owner segment
        separates same-labelled menus from different agent sessions aggregated
        onto one Hub bar. :class:`MenuHiddenId` guards every component — label,
        hub token, AND owner — so a ``#`` in any of them cannot forge the id
        syntax. This derivation reads the menu's own label and owner, so it
        belongs on the menu, not its renderer.
        """
        return MenuHiddenId.compose(
            self._label,
            hub_token,
            self._owner,
            self._label,
            self._host,
        )

    def retitled(self, titles: Iterator[str]) -> Self:
        """Return this menu with nested menus labelled from *titles*, in order.

        There must be exactly one title per nested menu; any other count is an
        error, not a shorter menu.
        """
        entries = [self._retitling(entry, titles) for entry in self._entries]
        if next(titles, None) is not None:
            msg = f"more titles than submenus under {self._label!r}"
            raise ValueError(msg)
        return type(self)(self._label, entries, self._owner, self._host, self._project)

    @staticmethod
    def _retitling(entry: WireEntry, titles: Iterator[str]) -> WireEntry:
        """Return *entry* under its next title if it is a nested menu."""
        if not isinstance(entry, WireMenu):
            return entry
        title = next(titles, None)
        if title is None:
            msg = f"fewer titles than submenus, at {entry.label!r}"
            raise ValueError(msg)
        return WireMenu(title, entry.entries, entry._owner, entry._host, entry._project)

    @classmethod
    def composed(
        cls, pairs: Iterable[tuple[HubId, WireMenu]], titles: SettledTitles
    ) -> list[WireMenu]:
        """Return every Hub's menus as one tree, the one the bar draws.

        Menus of one label join. Within one, the submenus of one project, from
        whichever Hub sent them, become one submenu under its settled title, and
        its commands that read the same are numbered.
        """
        by_label: dict[str, list[tuple[HubId, WireMenu]]] = {}
        for hub, top in pairs:
            by_label.setdefault(top.label, []).append((hub, top))
        return [cls._composed(tops, titles) for tops in by_label.values()]

    @classmethod
    def _composed(
        cls, tops: list[tuple[HubId, WireMenu]], titles: SettledTitles
    ) -> WireMenu:
        """Return *tops*, which share a label, as one menu."""
        slots: dict[object, list[WireEntry]] = {}
        for hub, top in tops:
            cls._slotted(slots, hub, top, titles)
        first = tops[0][1]
        entries = list(map(cls._joined, slots.values()))
        return cls(first._label, entries, first._owner, first._host, first._project)

    @classmethod
    def _slotted(
        cls,
        slots: dict[object, list[WireEntry]],
        hub: HubId,
        top: WireMenu,
        titles: SettledTitles,
    ) -> None:
        """File each entry of *top* under what it is merged by, its title settled."""
        settled = iter(titles.of(hub, top))
        for index, entry in enumerate(top.entries):
            slot = cls._slot_of(hub, index, entry)
            slots.setdefault(slot, []).append(cls._retitling(entry, settled))

    @staticmethod
    def _slot_of(hub: HubId, index: int, entry: WireEntry) -> object:
        """Return what *entry* is merged by: its project if a submenu, else itself."""
        if isinstance(entry, WireMenu):
            return entry.project(hub)
        return (hub, index)

    @classmethod
    def _joined(cls, slot: list[WireEntry]) -> WireEntry:
        """Return the one entry a slot stands for: its submenus merged, or the leaf."""
        first = slot[0]
        if not isinstance(first, WireMenu) or len(slot) == 1:
            return first
        entries = chain.from_iterable(map(cls._entries_of, slot))
        return cls(
            first._label,
            cls._counted(list(entries)),
            first._owner,
            first._host,
            first._project,
        )

    @staticmethod
    def _entries_of(entry: WireEntry) -> tuple[WireEntry, ...]:
        """Return what a submenu holds; a line holds nothing."""
        return entry.entries if isinstance(entry, WireMenu) else ()

    @classmethod
    def _counted(cls, entries: list[WireEntry]) -> list[WireEntry]:
        """Return *entries* with commands that read the same numbered, oldest first."""
        actions = cls._actions(entries)
        labels = DistinctText.ordinals(map(attrgetter("label"), actions))
        ordinals = dict(zip(map(id, actions), labels, strict=True))
        return list(map(partial(cls._numbered, ordinals), entries))

    @staticmethod
    def _actions(entries: list[WireEntry]) -> list[WireAction]:
        """Return the commands among *entries*, in order."""
        return [entry for entry in entries if isinstance(entry, WireAction)]

    @staticmethod
    def _numbered(ordinals: dict[int, int], entry: WireEntry) -> WireEntry:
        """Return *entry* at its ordinal if it is a command; anything else stays."""
        if isinstance(entry, WireAction):
            return entry.counted(ordinals[id(entry)])
        return entry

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
