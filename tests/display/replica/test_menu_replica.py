"""MenuReplica — the menu state the Hub replicates and the model it composes.

The manager holds the agent bars and the Hub-composed Clients menu, and
composes them with the display's own menus into the one model both surfaces
render. Clicking an item here drives the real entry the bar would draw, so what
these tests exercise is what the user gets.
"""

from __future__ import annotations

import logging
import random
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from punt_lux.display.connection.outbound import Interaction
from punt_lux.display.handoff import Handoff
from punt_lux.display.interaction_delivery import InteractionDelivery
from punt_lux.display.menus import MenuModel, Submenu
from punt_lux.display.menus.inventory import MenuInventory
from punt_lux.display.menus.wire import WireMenu
from punt_lux.display.pending_interactions import PendingInteractions
from punt_lux.display.replica.frame_visibility import FrameVisibility
from punt_lux.display.replica.projects_bar import ProjectsBar
from punt_lux.display.replica.replicated_menus import ReplicatedMenus
from punt_lux.wire.model.identity import HubId
from tests.menu_doubles import (
    SEPARATOR,
    FakeChrome,
    FakeImGui,
    FakeTheme,
    make_frame,
    make_menu_replica as _manager,
    wire_menu,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from pytest import LogCaptureFixture, MonkeyPatch

    from punt_lux.display.replica.menu_replica import MenuReplica
    from punt_lux.wire.model import RemoteEventHandlerInvocation


def _labels(menus: Sequence[WireMenu]) -> tuple[str, ...]:
    """Return the label of every menu held, in order."""
    return tuple(menu.label for menu in menus)


class TestTheInventoryReport:
    """The ``list_menus`` answer is read from the menus the display holds."""

    def test_it_names_each_menu_line_by_where_it_came_from(self) -> None:
        manager = _manager()
        manager.replace_agent_menus(
            [wire_menu("File", [{"label": "Open", "id": "file.open"}])]
        )
        manager.replace_callback_menus(
            [wire_menu("voxd", [{"label": "Music", "id": "v\x1fm"}])]
        )

        report = manager.inventory_report()

        assert (
            report
            == MenuInventory.of(
                [("agent", manager.agent_menus), ("session", manager.callback_menus)]
            ).to_report()
        )
        assert "Open" in str(report)
        assert "Music" in str(report)

    def test_a_display_with_no_menus_reports_none(self) -> None:
        assert "Open" not in str(_manager().inventory_report())


class TestReplicatedMenuState:
    """The Hub-sent menus the display holds until the next send replaces them."""

    def test_callback_menus_default_empty(self) -> None:
        assert _manager().callback_menus == ()

    def test_callback_menus_replace_the_whole_set(self) -> None:
        manager = _manager()

        manager.replace_callback_menus(
            [wire_menu("voxd", [{"label": "Music", "id": "v\x1fm"}])]
        )
        assert _labels(manager.callback_menus) == ("voxd",)

        manager.replace_callback_menus([])
        assert manager.callback_menus == ()

    def test_agent_menus_default_empty(self) -> None:
        assert _manager().agent_menus == ()

    def test_agent_menus_replace_the_whole_bar(self) -> None:
        manager = _manager()

        manager.replace_agent_menus(
            [wire_menu("File", [{"label": "Open", "id": "file.open"}])]
        )

        assert _labels(manager.agent_menus) == ("File",)
        assert [line.item_id for _path, line in manager.agent_menus[0].lines()] == [
            "file.open"
        ]


class TestMenuModelComposition:
    """The model interleaves the display's Lux section, callback menus (Clients),
    agent bars, and the display's chrome sections (Windows, Help) — in that order."""

    def test_the_display_has_menus_of_its_own_with_nothing_replicated(self) -> None:
        model = _manager().menu_model()

        assert isinstance(model, MenuModel)
        assert tuple(s.label for s in model.sections) == ("Lux", "Windows", "Help")

    def test_callback_and_agent_menus_slot_between_lux_and_chrome(self) -> None:
        manager = _manager()
        manager.replace_agent_menus([wire_menu("File", [])])
        manager.replace_callback_menus([wire_menu("voxd", [])])

        labels = tuple(s.label for s in manager.menu_model().sections)

        assert labels == ("Lux", "voxd", "File", "Windows", "Help")

    def test_the_model_is_rebuilt_from_live_state(self) -> None:
        opacity = 0.25
        manager = _manager(get_opacity=lambda: opacity)
        assert manager.menu_model() is not manager.menu_model()

        imgui = FakeImGui()
        manager.render_bar(imgui)

        assert imgui.line("25%").checked is True
        assert imgui.line("100%").checked is False

    def test_the_help_version_is_not_reread_while_painting(
        self,
        monkeypatch: MonkeyPatch,
    ) -> None:
        import punt_lux.display.menus.help_menu as help_menu

        expected = f"Lux v{help_menu.HelpMenu._VERSION}"

        def unavailable(_distribution: str) -> str:
            raise AssertionError("metadata read while painting")

        monkeypatch.setattr(help_menu, "version", unavailable)
        imgui = FakeImGui()
        _manager().render_bar(imgui)
        assert imgui.labels_under("Help")[-1] == expected

    def test_the_help_menu_names_the_running_version(self) -> None:
        from importlib import metadata

        imgui = FakeImGui()
        _manager().render_bar(imgui)

        assert imgui.labels_under("Help")[-1] == f"Lux v{metadata.version('punt-lux')}"

    def test_a_callback_leafs_frame_raises_through_on_raise_frame(self) -> None:
        raised: list[str] = []

        def on_raise(frame_id: str, _hub: HubId) -> None:
            raised.append(frame_id)

        manager = _manager(on_raise_frame=on_raise)
        manager.replace_callback_menus(
            [
                wire_menu(
                    "lux",
                    [{"label": "Notes", "id": "c\x1fnotes", "frame_id": "notes-lux"}],
                )
            ]
        )

        manager.render_bar(FakeImGui(("Notes",)))

        assert raised == ["notes-lux"]


class TestTheDisplaysOwnItems:
    """Each built-in item does what its label says when it is clicked."""

    def test_choosing_a_theme_applies_it(self) -> None:
        chosen: list[str] = []
        manager = _manager(
            get_themes=lambda: [FakeTheme("imgui_colors_light")],
            on_theme_selected=chosen.append,
        )

        manager.render_bar(FakeImGui(("Imgui Colors Light",)))

        assert chosen == ["imgui_colors_light"]

    def test_increasing_the_font_steps_up_and_stops_at_the_ceiling(self) -> None:
        scales: list[float] = []
        manager = _manager(
            get_font_scale=lambda: 1.1, on_font_scale_changed=scales.append
        )
        manager.render_bar(FakeImGui(("Increase Font",)))

        at_ceiling = _manager(
            get_font_scale=lambda: 3.0, on_font_scale_changed=scales.append
        )
        at_ceiling.render_bar(FakeImGui(("Increase Font",)))

        assert scales == [1.2, 3.0]

    def test_decreasing_the_font_steps_down_and_stops_at_the_floor(self) -> None:
        scales: list[float] = []
        manager = _manager(
            get_font_scale=lambda: 1.1, on_font_scale_changed=scales.append
        )
        manager.render_bar(FakeImGui(("Decrease Font",)))

        at_floor = _manager(
            get_font_scale=lambda: 0.5, on_font_scale_changed=scales.append
        )
        at_floor.render_bar(FakeImGui(("Decrease Font",)))

        assert scales == [1.0, 0.5]

    def test_choosing_an_opacity_applies_it(self) -> None:
        applied: list[float] = []
        manager = _manager(on_opacity_changed=applied.append)

        manager.render_bar(FakeImGui(("50%",)))

        assert applied == [0.5]

    def test_borderless_flips_the_window_decoration(self) -> None:
        decorated: list[bool] = []
        manager = _manager(
            get_decorated=lambda: True, on_decorated_toggled=decorated.append
        )

        imgui = FakeImGui(("Borderless",))
        manager.render_bar(imgui)

        assert decorated == [False]
        assert imgui.line("Borderless").checked is False

    def test_always_on_top_flips_the_window_state(self) -> None:
        chrome = FakeChrome(top_most=False)
        manager = _manager(chrome=chrome)

        imgui = FakeImGui(("Always on Top",))
        manager.render_bar(imgui)

        assert chrome.asked == ("set_top_most=True",)
        assert imgui.line("Always on Top").checked is False

    def test_quit_asks_the_window_to_close(self) -> None:
        chrome = FakeChrome()

        _manager(chrome=chrome).render_bar(FakeImGui(("Quit",)))

        assert chrome.asked == ("quit",)

    def test_reset_size_asks_the_window_to_resize(self) -> None:
        chrome = FakeChrome()

        _manager(chrome=chrome).render_bar(FakeImGui(("Reset Size",)))

        assert chrome.asked == ("reset_size",)

    def test_clear_all_and_fit_all_reach_the_display(self) -> None:
        done: list[str] = []
        manager = _manager(
            get_frames=lambda: {"f1": make_frame("f1")},
            on_clear_all=lambda: done.append("clear"),
            on_fit_all=lambda: done.append("fit"),
        )

        manager.render_bar(FakeImGui(("Clear All", "Fit All")))

        assert done == ["fit", "clear"]


class TestFrameItems:
    """Collapse and expand act on every frame, and go dim when they cannot.

    The three enablement states read the three visibilities (partition V5):
    Collapse All wants something on screen to send away, Expand All wants
    something away to bring back — docked or closed alike, since "everything
    back on screen" is the whole meaning of the command.
    """

    def test_collapse_all_docks_every_frame_that_is_on_screen(self) -> None:
        frames = {"a": make_frame("a"), "b": make_frame("b")}
        manager = _manager(get_frames=lambda: frames)

        manager.render_bar(FakeImGui(("Collapse All",)))

        assert all(frame.is_docked for frame in frames.values())

    def test_expand_all_restores_every_docked_frame(self) -> None:
        frames = {"a": make_frame("a", visibility=FrameVisibility.DOCKED)}
        manager = _manager(get_frames=lambda: frames)

        manager.render_bar(FakeImGui(("Expand All",)))

        assert frames["a"].is_on_screen is True

    def test_the_frame_items_are_dim_with_no_frames(self) -> None:
        imgui = FakeImGui()

        _manager().render_bar(imgui)

        assert imgui.line("Collapse All").enabled is False
        assert imgui.line("Expand All").enabled is False
        assert imgui.line("Fit All").enabled is False

    def test_expand_all_is_dim_while_every_frame_is_on_screen(self) -> None:
        imgui = FakeImGui()

        _manager(get_frames=lambda: {"a": make_frame("a")}).render_bar(imgui)

        assert imgui.line("Collapse All").enabled is True
        assert imgui.line("Expand All").enabled is False

    def test_expand_all_lights_up_for_a_docked_frame_alone(self) -> None:
        """Docked counts as away: it is what Expand All exists to bring back."""
        imgui = FakeImGui()
        frames = {"a": make_frame("a", visibility=FrameVisibility.DOCKED)}

        _manager(get_frames=lambda: frames).render_bar(imgui)

        assert imgui.line("Expand All").enabled is True
        assert imgui.line("Collapse All").enabled is False

    def test_the_windows_menu_separates_frames_from_window_chrome(self) -> None:
        imgui = FakeImGui()

        _manager().render_bar(imgui)

        assert imgui.labels_under("Windows") == (
            *TILE_ACTIONS,
            "Collapse All",
            "Expand All",
            "Fit All",
            SEPARATOR,
            "Clear All",
            "Reset Size",
        )
        assert imgui.line("Tile Frames").path == ("Lux", "Settings")
        assert imgui.line("Frame Names").path == ("Lux", "Settings")


TILE_ACTIONS = (
    "Close",
    "Focus Left",
    "Focus Right",
    "Focus Up",
    "Focus Down",
    "Swap Left",
    "Swap Right",
    "Swap Up",
    "Swap Down",
    "Toggle Split",
    "Full Screen",
    "Float",
)


class TestTheDockedFrameList:
    """The restore affordance, beside the dock pill, for a client with no menu.

    A frame minimized to the dock is restored unchanged from its pill or from the
    Windows menu, so an ordinary ``show()`` scene's frame never needs a menu of
    its own to come back.
    """

    def test_a_docked_frame_gets_an_entry_under_a_rule(self) -> None:
        imgui = FakeImGui()
        frames = {
            "a": make_frame("a", visibility=FrameVisibility.DOCKED, title="Music")
        }

        _manager(get_frames=lambda: frames).render_bar(imgui)

        assert imgui.labels_under("Windows") == (
            *TILE_ACTIONS,
            "Collapse All",
            "Expand All",
            "Fit All",
            SEPARATOR,
            "Music",
            SEPARATOR,
            "Clear All",
            "Reset Size",
        )
        assert imgui.line("Tile Frames").path == ("Lux", "Settings")

    def test_each_docked_frame_gets_its_own_entry_by_title(self) -> None:
        imgui = FakeImGui()
        frames = {
            "a": make_frame("a", visibility=FrameVisibility.DOCKED, title="Music"),
            "b": make_frame("b", visibility=FrameVisibility.DOCKED, title="Notes"),
        }

        _manager(get_frames=lambda: frames).render_bar(imgui)

        assert imgui.labels_under("Windows")[16:18] == ("Music", "Notes")

    def test_the_list_is_absent_when_nothing_is_docked(self) -> None:
        """No docked frames, no rule and no entries — the menu does not grow."""
        imgui = FakeImGui()
        frames = {"a": make_frame("a"), "b": make_frame("b")}

        _manager(get_frames=lambda: frames).render_bar(imgui)

        assert imgui.labels_under("Windows") == (
            *TILE_ACTIONS,
            "Collapse All",
            "Expand All",
            "Fit All",
            SEPARATOR,
            "Clear All",
            "Reset Size",
        )
        assert imgui.line("Tile Frames").path == ("Lux", "Settings")

    def test_clicking_an_entry_raises_that_one_frame(self) -> None:
        """A9 — through the raise, so the frame comes back *and* to the front."""
        raised: list[str] = []
        frames = {
            "a": make_frame("a", visibility=FrameVisibility.DOCKED, title="Music"),
            "b": make_frame("b", visibility=FrameVisibility.DOCKED, title="Notes"),
        }

        def record_raise(frame_id: str, _hub: HubId) -> None:
            raised.append(frame_id)

        manager = _manager(get_frames=lambda: frames, on_raise_frame=record_raise)

        manager.render_bar(FakeImGui(("Music",)))

        assert raised == ["a"]


class TestMenuClickRoutesToItsOwningHub:
    """W6 -- a scene-less menu click carries the Hub it was replicated from,
    so interaction delivery routes to that one Hub and never broadcasts."""

    def test_a_callback_click_carries_the_hub_it_was_replicated_from(self) -> None:
        sent: list[RemoteEventHandlerInvocation] = []
        manager = _manager(emit_event=sent.append)
        hub_a, hub_b = HubId("host-a", 1), HubId("host-b", 2)
        manager.replace_callback_menus(
            [wire_menu("alpha", [{"label": "Open", "id": "a\x1fopen"}])], hub=hub_a
        )
        manager.replace_callback_menus(
            [wire_menu("beta", [{"label": "Open", "id": "b\x1fopen"}])], hub=hub_b
        )

        manager.render_bar(FakeImGui(("Open",)))

        assert len(sent) == 2
        by_id = {event.element_id: event for event in sent}
        assert by_id["a\x1fopen"].hub_token == hub_a.wire_token
        assert by_id["b\x1fopen"].hub_token == hub_b.wire_token

    def test_a_click_is_offered_only_to_its_declared_hub_not_a_second_live_one(
        self,
    ) -> None:
        """The full loop: MenuReplica emits with ``hub_token``, InteractionDelivery
        offers it naming that one Hub -- the connection thread then resolves that
        Hub's connection and no other, so it is never broadcast."""
        sent: list[RemoteEventHandlerInvocation] = []
        manager = _manager(emit_event=sent.append)
        hub_a, hub_b = HubId("host-a", 1), HubId("host-b", 2)
        manager.replace_callback_menus(
            [wire_menu("alpha", [{"label": "Open", "id": "a\x1fopen"}])], hub=hub_a
        )
        manager.replace_callback_menus(
            [wire_menu("beta", [{"label": "Open", "id": "b\x1fopen"}])], hub=hub_b
        )
        manager.render_bar(FakeImGui(("Open",)))
        (event_for_a,) = [e for e in sent if e.element_id == "a\x1fopen"]
        handoff = Handoff.detached()
        delivery = InteractionDelivery(handoff=handoff, scenes=MagicMock())
        pending = PendingInteractions()
        pending.admit([event_for_a], now=100.0)

        delivery.offer_due(pending, 100.0)

        assert handoff.outbox.drain() == (
            Interaction(0, hub_a.wire_token, event_for_a),
        )


class TestOneProjectsMenuAcrossHubs:
    """Every Hub sends its own Projects menu; the bar shows one top-level entry."""

    def test_two_hubs_projects_menus_are_one_top_level_menu(self) -> None:
        manager = _manager()
        manager.replace_callback_menus(
            [
                wire_menu(
                    "Projects", [wire_menu("lux", [{"label": "Notes", "id": "a\x1fb"}])]
                )
            ],
            hub=HubId("host-a", 1),
        )
        manager.replace_callback_menus(
            [
                wire_menu(
                    "Projects", [wire_menu("vox", [{"label": "Music", "id": "b\x1fm"}])]
                )
            ],
            hub=HubId("host-b", 2),
        )

        sections = [s.label for s in manager.menu_model().sections]

        assert sections.count("Projects") == 1

    def test_the_merged_menu_keeps_both_hubs_submenus(self) -> None:
        manager = _manager()
        manager.replace_callback_menus(
            [
                wire_menu(
                    "Projects", [wire_menu("lux", [{"label": "Notes", "id": "a\x1fb"}])]
                )
            ],
            hub=HubId("host-a", 1),
        )
        manager.replace_callback_menus(
            [
                wire_menu(
                    "Projects", [wire_menu("vox", [{"label": "Music", "id": "b\x1fm"}])]
                )
            ],
            hub=HubId("host-b", 2),
        )
        imgui = FakeImGui(("Notes", "Music"))

        manager.render_bar(imgui)

        assert imgui.labels_under("Projects") == ("lux", "vox")

    def test_a_restarted_hub_leaves_one_projects_menu(self) -> None:
        manager = _manager()
        old, new = HubId("host-a", 1), HubId("host-a", 2)
        manager.replace_callback_menus(
            [
                wire_menu(
                    "Projects", [wire_menu("lux", [{"label": "B", "id": "a\x1fb"}])]
                )
            ],
            hub=old,
        )
        manager.forget_hub(old)
        manager.replace_callback_menus(
            [
                wire_menu(
                    "Projects", [wire_menu("lux", [{"label": "B", "id": "a\x1fb"}])]
                )
            ],
            hub=new,
        )

        sections = [s.label for s in manager.menu_model().sections]

        assert sections.count("Projects") == 1

    def test_one_hub_labels_its_submenus_without_a_host(self) -> None:
        manager = _manager()
        manager.replace_callback_menus(
            [
                wire_menu(
                    "Projects", [wire_menu("lux", [{"label": "B", "id": "a\x1fb"}])]
                )
            ],
            hub=HubId("okinos", 1),
        )
        imgui = FakeImGui(("B",))

        manager.render_bar(imgui)

        assert imgui.labels_under("Projects") == ("lux",)

    @staticmethod
    def _send(manager: MenuReplica, hub: HubId, host: str, title: str = "lux") -> None:
        manager.replace_callback_menus(
            [
                wire_menu(
                    "Projects",
                    [wire_menu(title, [{"label": "B", "id": "a\x1fb"}], host=host)],
                )
            ],
            hub=hub,
        )

    def test_a_second_machine_is_shown_on_the_submenu_it_brings(self) -> None:
        manager = _manager()
        self._send(manager, HubId("okinos", 1), "okinos")
        self._send(manager, HubId("pembroke", 2), "pembroke")
        imgui = FakeImGui(("B",))

        manager.render_bar(imgui)

        assert imgui.labels_under("Projects") == (
            "okinos :: lux",
            "pembroke :: lux (2)",
        )

    def test_one_machine_under_two_hub_names_gets_no_host(self) -> None:
        manager = _manager()
        self._send(manager, HubId("okinos", 1), "okinos")
        self._send(manager, HubId("okinos.lan", 2), "okinos", title="vox")
        imgui = FakeImGui(("B",))

        manager.render_bar(imgui)

        assert imgui.labels_under("Projects") == ("lux", "vox")

    def test_a_hubs_own_name_is_never_used_as_a_submenus_host(self) -> None:
        manager = _manager()
        self._send(manager, HubId("okinos.lan", 1), "pembroke")
        self._send(manager, HubId("keble", 2), "okinos")
        imgui = FakeImGui(("B",))

        manager.render_bar(imgui)

        assert imgui.labels_under("Projects") == (
            "pembroke :: lux",
            "okinos :: lux (2)",
        )

    def test_two_hubs_serving_one_checkout_on_one_machine_are_numbered(self) -> None:
        manager = _manager()
        self._send(manager, HubId("okinos", 1), "okinos")
        self._send(manager, HubId("okinos", 2), "okinos")
        imgui = FakeImGui(("B",))

        manager.render_bar(imgui)

        assert imgui.labels_under("Projects") == ("lux", "lux (2)")

    def test_a_title_that_reads_like_a_host_prefix_is_not_parsed(self) -> None:
        manager = _manager()
        self._send(manager, HubId("okinos", 1), "okinos", title="build :: nightly")
        self._send(manager, HubId("keble", 2), "keble", title="vox")
        imgui = FakeImGui(("B",))

        manager.render_bar(imgui)

        assert imgui.labels_under("Projects") == (
            "okinos :: build :: nightly",
            "keble :: vox",
        )


_ZWSP = chr(0x200B)


def _ignore_event(*_args: object, **_kwargs: object) -> None:
    """Accept an event and drop it."""


def _ignore_raise(_frame: str, _hub: HubId) -> None:
    """Accept a frame raise and drop it."""


class TestProjectTitlesAreSettledWhenMenusArrive:
    """Titles are numbered once per arrival, reserved as sent, and held while listed."""

    @staticmethod
    def _send(
        manager: MenuReplica, hub: HubId, *titles: str, host: str | None = None
    ) -> None:
        manager.replace_callback_menus(
            [
                wire_menu(
                    "Projects",
                    [
                        wire_menu(t, [{"label": "B", "id": f"{t}\x1fb"}], host=host)
                        for t in titles
                    ],
                )
            ],
            hub=hub,
        )

    @staticmethod
    def _bar(manager: MenuReplica) -> tuple[str, ...]:
        imgui = FakeImGui(("B",))
        manager.render_bar(imgui)
        return imgui.labels_under("Projects")

    def test_a_number_never_lands_on_a_title_another_hub_sent(self) -> None:
        manager = _manager()
        self._send(manager, HubId("h", 1), "lux", host="mac")
        self._send(manager, HubId("h", 2), "lux", "lux (2)", host="mac")

        assert self._bar(manager) == ("lux", "lux (3)", "lux (2)")

    def test_a_title_holds_while_another_hub_arrives_first_in_the_store(self) -> None:
        manager = _manager()
        self._send(manager, HubId("h", 1), "lux", host="mac")
        self._send(manager, HubId("h", 2), "lux", host="mac")
        self._send(manager, HubId("h", 3), "vox", host="mac")

        assert self._bar(manager) == ("lux", "lux (2)", "vox")

    def test_a_departing_hub_does_not_rename_the_others(self) -> None:
        manager = _manager()
        for n in (1, 2, 3):
            self._send(manager, HubId("h", n), "lux", host="mac")
        manager.forget_hub(HubId("h", 2))

        assert self._bar(manager) == ("lux", "lux (3)")

    def test_a_hash_in_a_title_is_still_shown(self) -> None:
        manager = _manager()
        self._send(manager, HubId("h", 1), "C#", "F#", "a##b", host="mac")

        assert self._bar(manager) == (
            f"C#{_ZWSP}",
            f"F#{_ZWSP}",
            f"a#{_ZWSP}#{_ZWSP}b",
        )

    def test_c_sharp_and_c_stay_two_submenus(self) -> None:
        manager = _manager()
        self._send(manager, HubId("h", 1), "C#", "C", host="mac")
        imgui = FakeImGui(("B",))

        manager.render_bar(imgui)

        raw = imgui.raw_ids_under("Projects")
        assert len(set(raw)) == 2

    def test_a_hash_in_the_host_is_still_shown(self) -> None:
        manager = _manager()
        self._send(manager, HubId("h", 1), "lux", host="c")
        self._send(manager, HubId("h", 2), "lux", host="a##b")

        assert self._bar(manager) == ("c :: lux", f"a#{_ZWSP}#{_ZWSP}b :: lux (2)")

    def test_a_hostless_submenu_is_warned_about_once_per_hub(
        self, caplog: LogCaptureFixture
    ) -> None:
        manager = _manager()
        with caplog.at_level("WARNING", logger="punt_lux.display.replica"):
            for _ in range(3):
                self._send(manager, HubId("h", 1), "lux")
            self._send(manager, HubId("h", 2), "lux")

        warned = [r for r in caplog.records if "without a host" in r.getMessage()]
        assert len(warned) == 2

    def test_painting_the_bar_logs_nothing(self, caplog: LogCaptureFixture) -> None:
        manager = _manager()
        self._send(manager, HubId("h", 1), "lux")
        caplog.clear()

        with caplog.at_level("DEBUG"):
            self._bar(manager)
            self._bar(manager)

        assert caplog.records == []

    @staticmethod
    @pytest.mark.parametrize("host", [123, None, 42, ["a"]])
    def test_a_host_that_is_not_text_rejects_the_menu(
        host: object, caplog: LogCaptureFixture
    ) -> None:
        payload = {"label": "lux", "items": [], "host": host}

        accepted = WireMenu.accepted(
            [payload], origin="callback_menus", hub=HubId.stub()
        )

        assert accepted == ()

    @staticmethod
    def test_an_absent_host_reads_as_no_machine() -> None:
        (menu,) = WireMenu.accepted(
            [{"label": "lux", "items": []}], origin="callback_menus", hub=HubId.stub()
        )

        assert menu.host == ""

    @staticmethod
    def test_an_empty_host_reads_as_no_machine() -> None:
        (menu,) = WireMenu.accepted(
            [{"label": "lux", "items": [], "host": ""}],
            origin="callback_menus",
            hub=HubId.stub(),
        )

        assert menu.host == ""

    @staticmethod
    def test_a_bad_nested_host_costs_the_whole_top_level_menu(
        caplog: LogCaptureFixture,
    ) -> None:
        good = wire_menu("ok", [{"label": "B", "id": "a\x1fb"}], host="mac")
        bad = wire_menu("bad", [{"label": "B", "id": "c\x1fb"}], host="mac")
        bad["host"] = 42

        with caplog.at_level("ERROR"):
            accepted = WireMenu.accepted(
                [wire_menu("Projects", [good, bad])],
                origin="callback_menus",
                hub=HubId.stub(),
            )

        assert (accepted, [r.levelname for r in caplog.records]) == (
            (),
            ["ERROR", "ERROR"],
        )

    def test_the_hostless_warning_names_the_hub_without_control_bytes(
        self, caplog: LogCaptureFixture
    ) -> None:
        manager = _manager()
        with caplog.at_level("WARNING", logger="punt_lux.display.replica"):
            self._send(manager, HubId("h", 1), "lux")

        assert all("\x1f" not in r.getMessage() for r in caplog.records)

    def test_two_submenus_with_one_title_and_host_are_warned_about_per_arrival(
        self, caplog: LogCaptureFixture
    ) -> None:
        manager = _manager()
        with caplog.at_level("WARNING", logger="punt_lux.display.replica"):
            for _ in range(2):
                self._send(manager, HubId("h", 1), "lux", "lux", host="mac")
            self._bar(manager)
            self._bar(manager)

        shared = [r for r in caplog.records if "share one title" in r.getMessage()]
        assert len(shared) == 2

    def test_a_menu_read_before_an_arrival_still_decodes_after_it(self) -> None:
        menus = ReplicatedMenus()
        hub = HubId("h", 1)
        menus.replace_callback_menus(
            [wire_menu("Projects", [wire_menu("lux", [], host="mac")])], hub=hub
        )
        before = menus.callback_menus
        menus.replace_callback_menus(
            [wire_menu("Projects", [wire_menu("vox", [], host="mac")])], hub=hub
        )

        decoded = ProjectsBar(_ignore_event, _ignore_raise).sections(before)

        nested = [e for s in decoded for e in s.entries if isinstance(e, Submenu)]
        assert [e.label for e in nested] == ["lux"]

    def test_a_blank_host_is_no_machine_and_is_warned_about(
        self, caplog: LogCaptureFixture
    ) -> None:
        manager = _manager()
        with caplog.at_level("WARNING", logger="punt_lux.display.replica"):
            self._send(manager, HubId("h", 1), "lux", host="   ")

        warned = [r for r in caplog.records if "without a host" in r.getMessage()]
        assert len(warned) == 1

    def test_a_host_is_read_without_its_padding(self) -> None:
        (menu,) = WireMenu.accepted(
            [{"label": "lux", "items": [], "host": " mac "}],
            origin="callback_menus",
            hub=HubId.stub(),
        )

        assert menu.host == "mac"

    def test_a_machine_joining_renumbers_no_surviving_title(self) -> None:
        manager = _manager()
        for n in (1, 2, 3):
            self._send(manager, HubId("h", n), "lux", host="mac")
        manager.forget_hub(HubId("h", 2))
        self._send(manager, HubId("h", 4), "lux", host="pc")

        assert self._bar(manager) == ("mac :: lux", "mac :: lux (3)", "pc :: lux (2)")

    def test_the_machine_prefix_going_away_renumbers_no_surviving_title(self) -> None:
        manager = _manager()
        for n in (1, 2, 3):
            self._send(manager, HubId("h", n), "lux", host="mac")
        self._send(manager, HubId("h", 4), "lux", host="pc")
        manager.forget_hub(HubId("h", 4))
        manager.forget_hub(HubId("h", 2))

        assert self._bar(manager) == ("lux", "lux (3)")

    def test_the_inventory_reports_the_titles_the_bar_shows(self) -> None:
        manager = _manager()
        self._send(manager, HubId("h", 1), "lux", host="mac")
        self._send(manager, HubId("h", 2), "lux", host="mac")

        report = manager.inventory_report()

        paths = [tuple(row["path"]) for row in report["menu_items"]]
        assert paths == [("Projects", "lux"), ("Projects", "lux (2)")]

    def test_one_hosted_and_one_hostless_project_never_read_the_same(self) -> None:
        manager = _manager()
        self._send(manager, HubId("h", 1), "lux", host="mac")
        self._send(manager, HubId("h", 2), "lux")

        assert self._bar(manager) == ("lux", "lux (2)")

    def test_a_hostless_title_that_looks_like_a_prefixed_one_is_numbered(self) -> None:
        manager = _manager()
        self._send(manager, HubId("h", 1), "lux", host="mac")
        self._send(manager, HubId("h", 2), "lux", host="pc")
        self._send(manager, HubId("h", 3), "mac :: lux")

        bar = self._bar(manager)

        assert len(set(bar)) == len(bar) == 3

    def test_the_inventory_never_reports_two_projects_under_one_title(self) -> None:
        manager = _manager()
        self._send(manager, HubId("h", 1), "lux", host="mac")
        self._send(manager, HubId("h", 2), "lux")

        report = manager.inventory_report()

        paths = [tuple(row["path"]) for row in report["menu_items"]]
        assert paths == [("Projects", "lux"), ("Projects", "lux (2)")]

    def test_a_collision_numbered_for_the_bar_does_not_renumber_a_settled_title(
        self,
    ) -> None:
        manager = _manager()
        self._send(manager, HubId("h", 1), "lux", host="mac")
        self._send(manager, HubId("h", 2), "lux")
        self._send(manager, HubId("h", 3), "vox", host="mac")

        assert self._bar(manager) == ("lux", "lux (2)", "vox")

    @staticmethod
    def _send_projects(
        manager: MenuReplica, hub: HubId, *projects: tuple[str, str, str, str]
    ) -> None:
        """Send submenus given as (title, project identity, base, item label)."""
        manager.replace_callback_menus(
            [
                wire_menu(
                    "Projects",
                    [
                        wire_menu(
                            title,
                            [{"label": item, "id": f"{hub.pid}\x1f{item}"}],
                            host="mac",
                            project=identity,
                            base=base,
                        )
                        for title, identity, base, item in projects
                    ],
                )
            ],
            hub=hub,
        )

    def test_one_checkout_relayed_by_two_hubs_is_one_submenu(self) -> None:
        manager = _manager()
        checkout = "checkout\x1fmac\x1f/w/lux"
        self._send_projects(manager, HubId("h", 1), ("lux", checkout, "lux", "Notes"))
        self._send_projects(manager, HubId("h", 2), ("lux", checkout, "lux", "Build"))
        imgui = FakeImGui(("Notes", "Build"))

        manager.render_bar(imgui)

        assert (
            imgui.labels_under("Projects"),
            imgui.labels_under("Projects", "lux"),
        ) == (("lux",), ("Notes", "Build"))

    def test_three_checkouts_across_two_hubs_are_numbered_on_the_base(self) -> None:
        manager = _manager()
        one, two, three = (f"checkout\x1fmac\x1f/{d}/lux" for d in "abc")
        self._send_projects(
            manager,
            HubId("h", 1),
            ("lux", one, "lux", "A"),
            ("lux (2)", two, "lux", "B"),
        )
        self._send_projects(manager, HubId("h", 2), ("lux", three, "lux", "C"))

        assert self._bar(manager) == ("lux", "lux (2)", "lux (3)")

    def test_numbered_titles_are_never_numbered_again(self) -> None:
        manager = _manager()
        a, b, c, d = (f"checkout\x1fmac\x1f/{x}/lux" for x in "abcd")
        self._send_projects(
            manager,
            HubId("h", 1),
            ("lux", a, "lux", "A"),
            ("lux (2)", b, "lux", "B"),
        )
        self._send_projects(
            manager,
            HubId("h", 2),
            ("lux", c, "lux", "C"),
            ("lux (2)", d, "lux", "D"),
        )

        assert self._bar(manager) == ("lux", "lux (2)", "lux (3)", "lux (4)")

    def test_a_headless_project_is_not_merged_across_hubs(self) -> None:
        manager = _manager()
        voxd = "session\x1fclient\x1fa"
        self._send_projects(manager, HubId("h", 1), ("voxd", voxd, "voxd", "Play"))
        self._send_projects(manager, HubId("h", 2), ("voxd", voxd, "voxd", "Stop"))

        assert self._bar(manager) == ("voxd", "voxd (2)")

    @staticmethod
    def _send_one(
        manager: MenuReplica, hub: HubId, title: str, item: str, host: str | None
    ) -> None:
        """Send one submenu whose single item names it, so a title can be traced."""
        manager.replace_callback_menus(
            [
                wire_menu(
                    "Projects",
                    [
                        wire_menu(
                            title,
                            [{"label": item, "id": f"{hub.pid}\x1f{item}"}],
                            host=host,
                        )
                    ],
                )
            ],
            hub=hub,
        )

    @staticmethod
    def _title_of_each_item(manager: MenuReplica, *items: str) -> dict[str, str]:
        """Return the title each item sits under, without any machine prefix."""
        imgui = FakeImGui(items)
        manager.render_bar(imgui)
        return {
            line.label: line.path[1].rpartition(" :: ")[2]
            for line in imgui.lines
            if line.label in items and len(line.path) == 2
        }

    def test_a_machine_joining_and_leaving_changes_no_title(self) -> None:
        manager = _manager()
        self._send_one(manager, HubId("h", 1), "lux", "one", "mac")
        self._send_one(manager, HubId("h", 2), "lux", "two", None)
        before = self._title_of_each_item(manager, "one", "two")

        self._send_one(manager, HubId("h", 3), "vox", "three", "pc")
        manager.forget_hub(HubId("h", 3))

        assert self._title_of_each_item(manager, "one", "two") == before

    @pytest.mark.parametrize("seed", range(25))
    def test_no_held_title_changes_as_other_machines_come_and_go(
        self, seed: int
    ) -> None:
        rng = random.Random(seed)  # noqa: S311 - a test shuffle, not a secret
        manager = _manager()
        self._send_one(manager, HubId("h", 1), "lux", "one", "mac")
        self._send_one(manager, HubId("h", 2), "lux", "two", None)
        self._send_one(manager, HubId("h", 3), "lux", "three", "mac")
        settled = self._title_of_each_item(manager, "one", "two", "three")
        live: set[int] = set()

        for _ in range(12):
            pid = rng.randrange(10, 14)
            if pid in live:
                manager.forget_hub(HubId("h", pid))
                live.discard(pid)
            else:
                host = rng.choice(["pc", "linux", "mac", None])
                self._send_one(
                    manager,
                    HubId("h", pid),
                    rng.choice(["lux", "vox"]),
                    f"x{pid}",
                    host,
                )
                live.add(pid)
            assert self._title_of_each_item(manager, "one", "two", "three") == settled

        for pid in sorted(live):
            manager.forget_hub(HubId("h", pid))

        assert self._title_of_each_item(manager, "one", "two", "three") == settled

    def test_a_held_number_is_kept_when_a_machine_joins(self) -> None:
        manager = _manager()
        self._send_one(manager, HubId("h", 1), "lux", "one", "mac")
        self._send_one(manager, HubId("h", 2), "lux", "two", None)

        self._send_one(manager, HubId("h", 3), "vox", "three", "pc")

        assert self._bar(manager) == ("mac :: lux", "lux (2)", "pc :: vox")

    def test_two_hubs_relaying_one_checkout_number_a_repeated_item(self) -> None:
        manager = _manager()
        checkout = "checkout\x1fmac\x1f/w/lux"
        self._send_projects(manager, HubId("h", 1), ("lux", checkout, "lux", "Notes"))
        self._send_projects(manager, HubId("h", 2), ("lux", checkout, "lux", "Notes"))
        imgui = FakeImGui(("Notes", "Notes (2)"))

        manager.render_bar(imgui)
        rows = manager.inventory_report()["menu_items"]

        assert (
            imgui.labels_under("Projects", "lux"),
            [r["label"] for r in rows if r["path"] == ["Projects", "lux"]],
        ) == (("Notes", "Notes (2)"), ["Notes", "Notes (2)"])

    def test_the_bar_and_the_inventory_agree_on_one_merged_tree(self) -> None:
        manager = _manager()
        checkout = "checkout\x1fmac\x1f/w/lux"
        self._send_projects(manager, HubId("h", 1), ("lux", checkout, "lux", "A"))
        self._send_projects(manager, HubId("h", 2), ("lux", checkout, "lux", "B"))

        rows = manager.inventory_report()["menu_items"]

        assert [tuple(r["path"]) for r in rows] == [("Projects", "lux")] * 2

    def test_two_checkouts_whose_titles_differ_only_by_a_zero_width_space(
        self,
    ) -> None:
        manager = _manager()
        one, two = (f"checkout\x1fmac\x1f/{d}" for d in ("a/lux", "b/lux"))
        self._send_projects(manager, HubId("h", 1), ("lux", one, "lux", "A"))
        self._send_projects(
            manager, HubId("h", 2), ("lu\u200bx", two, "lu\u200bx", "B")
        )

        assert len(self._bar(manager)) == 2

    def test_a_merged_title_keeps_its_hash_guard(self) -> None:
        manager = _manager()
        checkout = "checkout\x1fmac\x1f/w/foo##bar"
        self._send_projects(
            manager, HubId("h", 1), ("foo##bar", checkout, "foo##bar", "A")
        )
        self._send_projects(
            manager, HubId("h", 2), ("foo##bar", checkout, "foo##bar", "B")
        )

        assert self._bar(manager) == (f"foo#{_ZWSP}#{_ZWSP}bar",)

    def test_a_checkout_sent_with_two_bases_takes_the_oldest_hubs_and_warns(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        manager = _manager()
        checkout = "checkout\x1fmac\x1f/w/lux"
        self._send_projects(manager, HubId("h", 1), ("lux", checkout, "lux", "A"))

        with caplog.at_level(logging.WARNING):
            self._send_projects(manager, HubId("h", 2), ("lux", checkout, "lucks", "B"))

        assert (
            self._bar(manager),
            [r.levelname for r in caplog.records if "base" in r.getMessage()],
        ) == (("lux",), ["WARNING"])
