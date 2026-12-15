"""The Projects menu is one tree: composed on arrival, held titles, bar == inventory."""

from __future__ import annotations

import logging
import random
import time
from collections import Counter
from typing import TYPE_CHECKING, Any

import pytest

from punt_lux.display.menus import Submenu
from punt_lux.display.menus.menu_merge import MenuMerge
from punt_lux.display.menus.wire import WireMenu
from punt_lux.wire.model.identity import HubId
from tests.menu_doubles import FakeImGui, make_menu_replica, wire_menu

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.menus.menu_click import MenuHandlers
    from punt_lux.display.replica.menu_replica import MenuReplica
    from punt_lux.wire.model import RemoteEventHandlerInvocation

_ZWSP = chr(0x200B)


def _item(label: str, ident: str | None = None) -> dict[str, Any]:
    return {"label": label, "id": ident or f"id\x1f{label}"}


def _checkout(path: str, host: str = "mac") -> str:
    return f"checkout\x1f{host}\x1f{path}"


def _send(manager: MenuReplica, hub: HubId, *submenus: dict[str, Any]) -> None:
    manager.replace_callback_menus([wire_menu("Projects", submenus)], hub=hub)


def _project(
    title: str,
    items: list[dict[str, Any]],
    *,
    path: str | None = None,
    base: str | None = None,
    host: str = "mac",
) -> dict[str, Any]:
    identity = _checkout(path, host) if path else None
    return wire_menu(
        title, items, host=host, project=identity, base=base or title if path else None
    )


def _bar(manager: MenuReplica, *clicks: str) -> FakeImGui:
    imgui = FakeImGui(clicks)
    manager.render_bar(imgui)
    return imgui


def _rows(manager: MenuReplica) -> list[tuple[tuple[str, ...], str]]:
    return [
        (tuple(row["path"]), row["label"])
        for row in manager.inventory_report()["menu_items"]
        if row["source"] == "session"
    ]


def _bar_leaves(imgui: FakeImGui) -> list[tuple[tuple[str, ...], str]]:
    """Return the lines under Projects that open nothing: the bar's own leaves."""
    lines = [line for line in imgui.lines if line.path[:1] == ("Projects",)]
    parents = {line.path for line in lines}
    return [
        (line.path, line.label)
        for line in lines
        if (*line.path, line.label) not in parents
    ]


class TestNumberingByWhatReadsOnScreen:
    def test_a_later_literal_label_is_reserved_before_a_repeat_is_numbered(
        self,
    ) -> None:
        manager = make_menu_replica()
        _send(
            manager,
            HubId("h", 1),
            _project(
                "lux",
                [_item("Beads", "a"), _item("Beads", "b"), _item("Beads (2)", "c")],
                path="/w/lux",
            ),
        )

        assert _bar(manager).labels_under("Projects", "lux") == (
            "Beads",
            "Beads (3)",
            "Beads (2)",
        )

    def test_items_that_differ_only_by_a_zero_width_space_are_numbered_apart(
        self,
    ) -> None:
        manager = make_menu_replica()
        _send(
            manager,
            HubId("h", 1),
            _project(
                "lux",
                [_item("Beads", "a"), _item(f"Be{_ZWSP}ads", "b")],
                path="/w/lux",
            ),
        )

        shown = _bar(manager).labels_under("Projects", "lux")

        assert len({text.replace(_ZWSP, "") for text in shown}) == 2

    def test_numbering_a_long_run_of_repeats_is_linear(self) -> None:
        count = 4000
        started = time.perf_counter()
        MenuMerge.by_project().joined(
            [
                WireMenu.of_payload(
                    wire_menu("p", [_item("Beads", str(n)) for n in range(count)]),
                    field=__import__(
                        "punt_lux.display.menus.wire_field", fromlist=["WireField"]
                    ).WireField("t"),
                )
            ]
        )

        assert time.perf_counter() - started < 2.0

    def test_titles_that_differ_only_by_a_zero_width_space_are_numbered_apart(
        self,
    ) -> None:
        manager = make_menu_replica()
        _send(manager, HubId("h", 1), _project("lux", [_item("A", "a")], path="/a/lux"))
        _send(
            manager,
            HubId("h", 2),
            _project(f"lu{_ZWSP}x", [_item("B", "b")], path="/b/lux"),
        )

        titles = _bar(manager).labels_under("Projects")

        assert len({t.replace(_ZWSP, "") for t in titles}) == 2


class TestOneTreeForBarAndInventory:
    def test_commands_directly_under_projects_are_numbered_alike_on_both(self) -> None:
        manager = make_menu_replica()
        manager.replace_callback_menus(
            [wire_menu("Projects", [_item("Open", "a"), _item("Open", "b")])],
            hub=HubId("h", 1),
        )

        assert (
            _bar(manager).labels_under("Projects"),
            [label for _, label in _rows(manager)],
        ) == (("Open", "Open (2)"), ["Open", "Open (2)"])

    def test_one_hub_sending_one_project_twice_is_one_submenu_on_both(self) -> None:
        manager = make_menu_replica()
        _send(
            manager,
            HubId("h", 1),
            _project("lux", [_item("A", "a")], path="/w/lux"),
            _project("lux", [_item("B", "b")], path="/w/lux"),
        )

        assert (
            _bar(manager).labels_under("Projects"),
            _bar(manager).labels_under("Projects", "lux"),
            _rows(manager),
        ) == (
            ("lux",),
            ("A", "B"),
            [(("Projects", "lux"), "A"), (("Projects", "lux"), "B")],
        )

    def test_submenus_of_one_label_merge_at_every_depth(self) -> None:
        manager = make_menu_replica()
        nested_one = wire_menu("Deep", [_item("A", "a")])
        nested_two = wire_menu("Deep", [_item("B", "b")])
        _send(
            manager,
            HubId("h", 1),
            _project("lux", [nested_one], path="/w/lux"),
        )
        _send(
            manager,
            HubId("h", 2),
            _project("lux", [nested_two], path="/w/lux"),
        )

        assert (
            _bar(manager).labels_under("Projects", "lux"),
            _bar(manager).labels_under("Projects", "lux", "Deep"),
            [path for path, _ in _rows(manager)],
        ) == (("Deep",), ("A", "B"), [("Projects", "lux", "Deep")] * 2)

    def test_the_inventory_drops_no_entry_of_two_same_named_menus(self) -> None:
        manager = make_menu_replica()
        manager.replace_callback_menus(
            [
                wire_menu("Projects", [_project("lux", [_item("A", "a")])]),
                wire_menu("Projects", [_project("lux", [_item("B", "b")])]),
            ],
            hub=HubId("h", 1),
        )

        assert (
            sorted(label for _, label in _rows(manager)),
            sorted(label for _, label in _bar_leaves(_bar(manager))),
        ) == (["A", "B"], ["A", "B"])


class TestHeldTitles:
    def test_a_shared_checkout_keeps_its_title_while_a_relay_of_it_leaves(self) -> None:
        manager = make_menu_replica()
        _send(manager, HubId("h", 1), _project("lux", [_item("A", "a")], path="/w/lux"))
        _send(manager, HubId("h", 2), _project("lux", [_item("B", "b")], path="/w/lux"))
        _send(manager, HubId("h", 3), _project("lux", [_item("C", "c")], path="/x/lux"))
        manager.forget_hub(HubId("h", 1))

        assert _bar(manager).labels_under("Projects") == ("lux", "lux (2)")

    def test_a_freed_plain_title_is_not_taken_by_the_project_holding_a_number(
        self,
    ) -> None:
        manager = make_menu_replica()
        _send(manager, HubId("h", 1), _project("lux", [_item("A", "a")], path="/a/lux"))
        _send(manager, HubId("h", 2), _project("lux", [_item("B", "b")], path="/b/lux"))
        manager.forget_hub(HubId("h", 1))

        assert _bar(manager).labels_under("Projects") == ("lux (2)",)

    def test_a_newcomer_takes_the_next_free_number(self) -> None:
        manager = make_menu_replica()
        for n, path in enumerate(("/a/lux", "/b/lux", "/c/lux"), start=1):
            _send(
                manager, HubId("h", n), _project("lux", [_item("A", str(n))], path=path)
            )
        manager.forget_hub(HubId("h", 2))
        _send(manager, HubId("h", 4), _project("lux", [_item("D", "d")], path="/d/lux"))

        assert _bar(manager).labels_under("Projects") == ("lux", "lux (3)", "lux (2)")

    def test_a_base_dispute_changes_no_held_title(self) -> None:
        manager = make_menu_replica()
        _send(manager, HubId("h", 1), _project("lux", [_item("A", "a")], path="/w/lux"))
        _send(
            manager,
            HubId("h", 2),
            _project("lux", [_item("B", "b")], path="/w/lux", base="lucks"),
        )
        manager.forget_hub(HubId("h", 1))

        assert _bar(manager).labels_under("Projects") == ("lux",)

    def test_a_newcomer_is_led_by_its_machine_once_two_machines_are_listed(
        self,
    ) -> None:
        manager = make_menu_replica()
        _send(
            manager,
            HubId("h", 1),
            _project("lux", [_item("A", "a")], path="/w/lux", host="mac"),
        )
        _send(
            manager,
            HubId("h", 2),
            _project("lux", [_item("B", "b")], path="/w/lux", host="pc"),
        )
        _send(
            manager,
            HubId("h", 3),
            _project("lux", [_item("C", "c")], path="/x/lux", host="mac"),
        )
        manager.forget_hub(HubId("h", 1))

        assert _bar(manager).labels_under("Projects") == ("pc :: lux", "mac :: lux")

    def test_two_projects_whose_declared_text_differs_by_padding_are_two(self) -> None:
        manager = make_menu_replica()
        padded = wire_menu(
            "lux",
            [_item("B", "b")],
            host="mac",
            project=_checkout("/w/lux" + chr(32), "mac"),
            base="lux",
        )
        plain = _project("lux", [_item("A", "a")], path="/w/lux")
        _send(manager, HubId("h", 1), plain, padded)

        assert _bar(manager).labels_under("Projects") == ("lux", "lux (2)")

    def test_two_projects_whose_declared_text_differs_by_a_no_break_space_are_two(
        self,
    ) -> None:
        manager = make_menu_replica()
        odd = wire_menu(
            "lux",
            [_item("B", "b")],
            host="mac",
            project=_checkout(f"/w/lux{chr(0xA0)}", "mac"),
            base="lux",
        )
        plain = _project("lux", [_item("A", "a")], path="/w/lux")
        _send(manager, HubId("h", 1), plain, odd)

        assert _bar(manager).labels_under("Projects") == ("lux", "lux (2)")


class TestMenuModelDoesNoCompositionWhilePainting:
    def test_painting_again_composes_and_decodes_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        manager = make_menu_replica()
        for n in range(20):
            _send(
                manager,
                HubId("h", n),
                _project("lux", [_item("A", f"a{n}")], path=f"/{n}/lux"),
            )
        manager.menu_model()
        calls: list[str] = []
        real_join = MenuMerge.joined_by_label
        real_wire = Submenu.__dict__["from_wire"].__func__

        def counting_join(self: MenuMerge, menus: Sequence[WireMenu]) -> object:
            calls.append("compose")
            return real_join(self, menus)

        def counting_wire(
            cls: type[Submenu], menu: WireMenu, handlers: MenuHandlers
        ) -> Submenu:
            calls.append("decode")
            built: Submenu = real_wire(cls, menu, handlers)
            return built

        monkeypatch.setattr(MenuMerge, "joined_by_label", counting_join)
        monkeypatch.setattr(Submenu, "from_wire", classmethod(counting_wire))

        for _ in range(50):
            manager.menu_model()

        assert calls == []


class TestAMalformedProjectsMenu:
    def test_the_error_names_the_hub_and_says_the_whole_menu_was_dropped(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        manager = make_menu_replica()
        bad = wire_menu("bad", [], host="mac")
        bad["host"] = 42

        with caplog.at_level(logging.ERROR):
            manager.replace_callback_menus(
                [wire_menu("Projects", [bad])], hub=HubId("okinos", 7)
            )

        (record,) = caplog.records
        assert ("okinos" in record.getMessage(), "dropped" in record.getMessage()) == (
            True,
            True,
        )


def _random_submenu(
    rng: random.Random, hub: HubId, serial: list[int]
) -> dict[str, Any]:
    """Return one submenu: a shared checkout, a headless client or an old-wire one.

    Every item id names its project, its Hub and a serial: ``key|hub|serial``.
    """
    kind = rng.choice(["checkout", "checkout", "headless", "old"])
    host = rng.choice(["mac", "pc", "linux", ""])
    base = rng.choice(["lux", "vox", "lu\u200bx"])
    if kind == "checkout":
        path = f"/{rng.choice('abc')}/{base}"
        key, project = f"co:{host}:{path}", _checkout(path, host)
    elif kind == "headless":
        client = rng.choice("xy")
        key, project = f"hl:{hub.pid}:{host}:{client}", f"session\x1fclient\x1f{client}"
    else:
        key, project = f"ow:{hub.pid}:{host}:{base}", None
    items: list[dict[str, Any]] = []
    for _ in range(rng.randint(1, 3)):
        serial[0] += 1
        label = rng.choice(["Beads", "Build", "Beads (2)", "Be\u200bads"])
        items.append(_item(label, f"{key}|{hub.pid}|{serial[0]}"))
    return wire_menu(
        base,
        items,
        host=host or None,
        project=project,
        base=base if project else None,
    )


def _clicked(
    manager: MenuReplica, sent: list[RemoteEventHandlerInvocation]
) -> FakeImGui:
    """Click every line of the bar once; the events land in *sent*."""
    first = FakeImGui(())
    manager.render_bar(first)
    sent.clear()
    imgui = FakeImGui({line.label for line in first.lines})
    manager.render_bar(imgui)
    return imgui


@pytest.mark.parametrize("seed", range(20))
def test_churn_keeps_bar_and_inventory_equal_labels_unique_and_titles_held(
    seed: int,
) -> None:
    rng = random.Random(seed)  # noqa: S311 - a test shuffle, not a secret
    sent: list[RemoteEventHandlerInvocation] = []
    manager = make_menu_replica(emit_event=sent.append)
    serial = [0]
    live: dict[int, set[str]] = {}
    titles: dict[str, str] = {}

    for _ in range(40):
        pid = rng.randrange(1, 7)
        hub = HubId("h", pid)
        if pid in live and rng.random() < 0.4:
            manager.forget_hub(hub)
            live.pop(pid)
        else:
            subs = [_random_submenu(rng, hub, serial) for _ in range(rng.randint(1, 3))]
            _send(manager, hub, *subs)
            live[pid] = {i["id"] for s in subs for i in s["items"]}

        imgui = _clicked(manager, sent)

        assert Counter(_rows(manager)) == Counter(_bar_leaves(imgui))
        for path in {ln.path for ln in imgui.lines if ln.path[:1] == ("Projects",)}:
            shown = [t.replace(_ZWSP, "") for t in imgui.labels_under(*path)]
            assert len(shown) == len(set(shown))
        assert {e.element_id for e in sent} == set().union(*live.values())
        assert all(
            e.hub_token == HubId("h", int(e.element_id.split("|")[1])).wire_token
            for e in sent
        )
        now = {e.element_id.split("|")[0]: str(e.value["menu"]) for e in sent}
        assert all(titles[key] == title for key, title in now.items() if key in titles)
        titles = now
