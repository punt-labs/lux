"""The Help menu offers Performance above the running version."""

from __future__ import annotations

from punt_lux.display.menus import MenuModel
from punt_lux.display.menus.help_menu import HelpMenu
from tests.menu_doubles import SEPARATOR, FakeImGui, make_menu_replica


class TestTheHelpMenu:
    def test_it_is_named_help(self) -> None:
        assert HelpMenu(lambda: None, lambda: None).section().label == "Help"

    def test_keys_and_performance_lead_then_a_rule_then_the_version(self) -> None:
        imgui = FakeImGui(())

        MenuModel([HelpMenu(lambda: None, lambda: None).section()]).render(imgui)

        labels = imgui.labels_under("Help")
        assert labels[:3] == ("Keys…", "Performance…", SEPARATOR)
        assert labels[3].startswith("Lux v")

    def test_clicking_performance_runs_the_open_action(self) -> None:
        opened: list[str] = []
        imgui = FakeImGui(("Performance…",))

        HelpMenu(lambda: None, lambda: opened.append("open")).section().render(imgui)

        assert opened == ["open"]

    def test_clicking_keys_runs_the_keys_action_only(self) -> None:
        opened: list[str] = []
        imgui = FakeImGui(("Keys…",))

        HelpMenu(
            lambda: opened.append("keys"), lambda: opened.append("perf")
        ).section().render(imgui)

        assert opened == ["keys"]

    def test_the_version_line_cannot_be_clicked(self) -> None:
        opened: list[str] = []
        imgui = FakeImGui(())

        HelpMenu(
            lambda: opened.append("keys"), lambda: opened.append("open")
        ).section().render(imgui)

        assert opened == []


class TestTheDisplaysOwnMenus:
    def test_help_in_the_menu_bar_offers_performance(self) -> None:
        opened: list[str] = []
        replica = make_menu_replica(on_open_performance=lambda: opened.append("x"))
        imgui = FakeImGui(("Performance…",))

        replica.render_bar(imgui)

        assert opened == ["x"]
