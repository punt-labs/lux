"""The hosts and launchers read out of the composed Services menu."""

from __future__ import annotations

import pytest

from punt_lux.display.picker.picker_selection import PickerSelection
from punt_lux.display.picker.terminal_catalogue import TerminalCatalogue
from punt_lux.display.replica.projects_tree import ProjectsTree
from punt_lux.wire.stream.launcher_callback import LauncherCallback
from tests.display_picker.menus import HUB, item_id, services


def _read(payloads: list[object]) -> TerminalCatalogue:
    tree = ProjectsTree()
    tree.replace(payloads, HUB)
    return TerminalCatalogue.read(tree.menus)


def test_each_host_lists_shell_first_then_its_own_launchers() -> None:
    catalogue = _read(services(atlas=("btop (added)",), pembroke=("htop", "Python")))

    assert [h.name for h in catalogue.hosts] == ["atlas", "pembroke"]
    assert [x.label for x in catalogue.hosts[0].launchers] == ["Shell", "btop (added)"]
    assert [x.label for x in catalogue.hosts[1].launchers] == [
        "Shell",
        "htop",
        "Python",
    ]


def test_each_launcher_is_keyed_by_the_item_a_click_would_fire() -> None:
    (host,) = _read(services(atlas=())).hosts

    assert (
        item_id("atlas", LauncherCallback().callback_id) in host.launchers[0].item_key
    )


def test_folder_keeps_named_program_in_picker_with_its_own_shell() -> None:
    payloads = services(atlas=(), pembroke=())
    host = payloads[0]["items"][0]  # type: ignore[index]  # test payload
    host["items"].insert(
        0,
        {
            "label": "Agents",
            "host": "atlas",
            "items": [
                {"id": item_id("atlas", "launcher:Pi"), "label": "Pi"},
                {"id": item_id("other", "launcher:Other"), "label": "Other"},
            ],
        },
    )
    atlas, pembroke = _read(payloads).hosts
    assert [x.label for x in atlas.launchers] == ["Shell", "Pi"]
    assert [x.label for x in pembroke.launchers] == ["Shell"]


def test_same_name_in_two_projects_keeps_its_key_when_one_disappears() -> None:
    def read(*projects: str) -> TerminalCatalogue:
        payloads = services(atlas=())
        payloads.append(
            {
                "label": "Projects",
                "items": [
                    {
                        "host": "atlas",
                        "label": project,
                        "items": [
                            {
                                "id": item_id("atlas", f"launcher:{project}"),
                                "label": "Git",
                            }
                        ],
                    }
                    for project in projects
                ],
            }
        )
        return _read(payloads)

    both = read("biff", "lux")
    selection = PickerSelection()
    selection.begin(both, "atlas")
    selection.pick_launcher(1)
    selection.refresh(read("lux"))
    with pytest.raises(LookupError):
        _ = selection.chosen
    assert {app.label for app in both.hosts[0].launchers} == {
        "Shell",
        "Git · biff",
        "Git · lux",
    }


def test_the_problems_entry_is_no_launcher() -> None:
    payloads = services(atlas=("htop",))
    terminals = payloads[0]["items"][0]["items"][0]  # type: ignore[index]  # test payload
    terminals["items"].append(
        {"id": item_id("atlas", "terminal-problems"), "label": "2 problems"}
    )

    (host,) = _read(payloads).hosts

    assert [x.label for x in host.launchers] == ["Shell", "htop"]


def test_no_terminal_service_reads_as_no_host() -> None:
    assert _read([]).hosts == ()


def test_an_unknown_host_is_an_error() -> None:
    with pytest.raises(KeyError):
        _read(services(atlas=())).host("pembroke")


def test_a_host_is_named_by_its_full_or_short_hostname() -> None:
    (host,) = _read(services(atlas=())).hosts

    assert host.is_named_by("Atlas.example.com")
    assert not host.is_named_by("pembroke.example.com")
