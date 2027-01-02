"""On a real Hub, with no agent, a person reads a repository."""

from __future__ import annotations

import time

import pytest

from punt_lux.hub import hub_display
from tests.files.rig import files_rig
from tests.live_luxd import until

pytestmark = pytest.mark.integration


def test_one_provider_keeps_two_window_assignments_across_menu_clicks() -> None:
    with files_rig() as rig:
        rig.enable_another("docs")
        rig.choose_entry(room="a" * 32)
        rig.choose_entry("docs", room="b" * 32)
        until(lambda: rig.scene_of("demo-repo") is not None)
        until(lambda: rig.scene_of("docs") is not None)
        first, second = rig.scene_of("demo-repo"), rig.scene_of("docs")
        assert first and second
        frames = hub_display.frames
        original = frames.presentation_for(first), frames.presentation_for(second)
        assert rig.room_of("demo-repo") == "a" * 32
        assert rig.room_of("docs") == "b" * 32
        # A second click on a live checkout must not move its window.
        rig.choose_entry("docs", room="a" * 32)
        rig.choose_entry(room="b" * 32)
        until(lambda: frames.presentation_for(first) is not original[0])
        until(lambda: frames.presentation_for(second) is not original[1])
        assert rig.room_of("demo-repo") == "a" * 32
        assert rig.room_of("docs") == "b" * 32


def test_the_entry_shows_the_readme_and_its_link_shows_the_guide() -> None:
    with files_rig() as rig:
        rig.choose_entry()
        until(lambda: rig.shows("page:README.md"))

        rig.interact("page:README.md", "link_clicked", "docs/user-guide.md")

        until(lambda: rig.shows("page:docs/user-guide.md"))


def test_back_forward_and_a_refused_link() -> None:
    with files_rig() as rig:
        rig.choose_entry()
        until(lambda: rig.shows("page:README.md"))
        rig.interact("page:README.md", "link_clicked", "docs/user-guide.md")
        until(lambda: rig.shows("page:docs/user-guide.md"))

        rig.click("back")
        until(lambda: rig.shows("page:README.md"))
        rig.click("forward")
        until(lambda: rig.shows("page:docs/user-guide.md"))
        rig.click("back")
        until(lambda: rig.shows("page:README.md"))
        rig.interact("page:README.md", "link_clicked", "../secret.txt")

        until(lambda: "outside this repository" in rig.words("refusal"))
        assert rig.words("refusal") == (
            "Not opened: ../secret.txt is outside this repository."
        )
        assert rig.shows("page:README.md")
        # The history did not move: the guide is still the file ahead.
        rig.click("forward")
        until(lambda: rig.shows("page:docs/user-guide.md"))


def test_a_closed_frame_stays_closed_across_a_daemon_restart() -> None:
    with files_rig() as rig:
        rig.choose_entry()
        until(lambda: rig.shows("page:README.md"))
        rig.close_window()
        until(lambda: rig.scene() is None and '"open": false' in rig.saved())

        rig.stop()
        rig.start()

        until(rig.has_entry)
        time.sleep(5)  # two rounds of the daemon's check
        assert rig.scene() is None
        rig.choose_entry()
        until(lambda: rig.shows("page:README.md"))


def test_an_open_frame_stays_on_its_file_across_a_daemon_restart() -> None:
    with files_rig() as rig:
        rig.choose_entry()
        until(lambda: rig.shows("page:README.md"))
        rig.interact("page:README.md", "link_clicked", "docs/user-guide.md")
        until(lambda: rig.shows("page:docs/user-guide.md"))

        rig.stop()
        rig.start()
        until(rig.has_entry)

        assert rig.shows("page:docs/user-guide.md")
        until(lambda: rig.answers_back())


def test_reenabling_restores_the_entry_and_a_click_reopens_the_frame() -> None:
    with files_rig() as rig:
        rig.choose_entry()
        until(lambda: rig.shows("page:README.md"))

        rig.disable()
        until(lambda: not rig.has_entry() and rig.scene() is None)
        rig.enable()

        until(rig.has_entry)
        assert rig.scene() is None
        rig.choose_entry()
        until(lambda: rig.shows("page:README.md"))


def test_a_frame_the_hub_still_holds_is_clickable_when_the_state_is_lost() -> None:
    with files_rig() as rig:
        rig.choose_entry()
        until(lambda: rig.shows("page:README.md"))
        rig.stop()
        (rig.repo.parent / ".punt-labs/lux/files.json").unlink()
        rig.start()
        until(rig.has_entry)
        time.sleep(3)

        rig.interact("page:README.md", "link_clicked", "docs/user-guide.md")

        until(lambda: rig.shows("page:docs/user-guide.md"))


def test_a_frame_is_named_as_its_menu_entry_and_renamed_with_it() -> None:
    with files_rig() as rig:
        worktree = rig.enable_another("feature", worktree=True)
        until(lambda: f'"demo-repo · {worktree.name}"' in rig.menus())
        rig.choose_entry(f"demo-repo · {worktree.name}")
        until(lambda: f"demo-repo · {worktree.name}" in rig.titles())
        rig.choose_entry()
        until(lambda: "demo-repo" in rig.titles())

        rig.enable_another("elsewhere/demo-repo")

        until(lambda: f"{rig.repo.parent.name}/demo-repo" in rig.titles())
