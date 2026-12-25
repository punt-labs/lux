"""The problems frame stays true to terminals.toml for as long as it is open."""

from __future__ import annotations

import asyncio

import pytest

from punt_lux.pty.problems_frame import ProblemsFrame
from punt_lux.wire.stream.launcher_requests import LauncherListing
from tests.pty.stub_hub import StubHub

PATH = "/home/u/.punt-labs/lux/terminals.toml"
BROKEN = LauncherListing((), PATH, 1, ("htop: command is missing",))
WORSE = LauncherListing(
    (), PATH, 2, ("htop: command is missing", "vim: unknown key 'cmd'")
)
FIXED = LauncherListing(("htop",))


def _lines(hub: StubHub) -> list[object]:
    return [element["content"] for element in hub.scenes[ProblemsFrame.SCENE].elements]


async def _open(frame: ProblemsFrame, listing: LauncherListing) -> None:
    async def fetch() -> LauncherListing:
        return listing

    await frame.open(fetch)


async def _fail_to_open(frame: ProblemsFrame) -> None:
    async def fetch() -> LauncherListing:
        raise OSError("connection reset")

    await frame.open(fetch)


def test_open_shows_the_path_and_each_problem() -> None:
    hub = StubHub()
    asyncio.run(_open(ProblemsFrame(hub.clients), WORSE))
    assert _lines(hub) == [PATH, *WORSE.problems]


def test_open_counts_the_problems_that_were_not_sent() -> None:
    hub = StubHub()
    listing = LauncherListing((), PATH, 5, WORSE.problems)
    asyncio.run(_open(ProblemsFrame(hub.clients), listing))
    assert _lines(hub) == [PATH, *WORSE.problems, "and 3 more"]


def test_a_failed_fetch_is_said_on_screen_and_still_raised() -> None:
    hub = StubHub()
    with pytest.raises(OSError, match="connection reset"):
        asyncio.run(_fail_to_open(ProblemsFrame(hub.clients)))
    assert _lines(hub) == [
        "The problems could not be read: the terminal service closed the connection.",
        "Run lux terminal status to check it, then try again.",
    ]


@pytest.mark.parametrize(
    ("listing", "expected"),
    [
        (BROKEN, [PATH, *BROKEN.problems]),
        (FIXED, ["No problems now. The Terminals menu is up to date."]),
    ],
)
def test_the_next_list_read_replaces_the_failure_message(
    listing: LauncherListing, expected: list[str]
) -> None:
    hub = StubHub()
    frame = ProblemsFrame(hub.clients)

    async def scenario() -> None:
        await frame.follow(BROKEN)  # the helper has already read the list once
        with pytest.raises(OSError, match="connection reset"):
            await _fail_to_open(frame)
        await frame.follow(listing)

    asyncio.run(scenario())
    assert _lines(hub) == expected


def test_follow_leaves_a_closed_frame_closed() -> None:
    hub = StubHub()
    frame = ProblemsFrame(hub.clients)

    async def scenario() -> None:
        await _open(frame, BROKEN)
        await hub.clear(ProblemsFrame.SCENE)
        await frame.follow(WORSE)
        await frame.follow(FIXED)

    asyncio.run(scenario())
    assert ProblemsFrame.SCENE not in hub.scenes


def test_follow_updates_an_open_frame_when_the_problems_change() -> None:
    hub = StubHub()
    frame = ProblemsFrame(hub.clients)

    async def scenario() -> None:
        await _open(frame, BROKEN)
        await frame.follow(BROKEN)
        await frame.follow(WORSE)

    asyncio.run(scenario())
    assert _lines(hub) == [PATH, *WORSE.problems]


def test_follow_does_not_redraw_unchanged_problems() -> None:
    hub = StubHub()
    frame = ProblemsFrame(hub.clients)

    async def scenario() -> None:
        await frame.follow(BROKEN)  # the helper has already read the list once
        await _open(frame, BROKEN)
        await frame.follow(BROKEN)

    asyncio.run(scenario())
    assert hub.shows == [ProblemsFrame.SCENE]


def test_a_fixed_file_is_reported_under_the_path_already_shown() -> None:
    hub = StubHub()
    frame = ProblemsFrame(hub.clients)

    async def scenario() -> None:
        await _open(frame, BROKEN)
        await frame.follow(FIXED)

    asyncio.run(scenario())
    assert _lines(hub) == [PATH, "No problems now. The Terminals menu is up to date."]


def test_the_first_follow_updates_a_frame_an_earlier_helper_left_open() -> None:
    hub = StubHub()

    async def scenario() -> None:
        await _open(ProblemsFrame(hub.clients), BROKEN)
        await ProblemsFrame(hub.clients).follow(WORSE)

    asyncio.run(scenario())
    assert _lines(hub) == [PATH, *WORSE.problems]
