"""``lux-files open`` and ``POST /files/open`` against a real Hub and daemon."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Generator
from pathlib import Path

import anyio
import httpx2
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, TextContent

from punt_lux.hub.hub_composition import HubComposition
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.tools.files_tools import FilesTools
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations import OpError
from punt_lux.wire.operations.files_requests import OpenFilesRequest
from tests.files.child_environment import child_environment
from tests.files.rig import FilesRig, FilesRoom, files_rig
from tests.live_luxd import until

_TERMINAL = FilesRoom.session


@pytest.fixture
def rig() -> Generator[FilesRig]:
    with files_rig() as built:
        built.wait_for_entry()
        yield built


def _music(rig: FilesRig) -> Path:
    root = rig.repo.parent / "music"
    for name in ("blue/01.mp3", "blue/notes.txt", "blue/.private", "red/02.txt"):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("a note")
    return root


def _open(
    rig: FilesRig, path: str, terminal: str = _TERMINAL
) -> subprocess.CompletedProcess[str]:
    env = child_environment(HOME=str(rig.repo.parent), LUX_TERM_SESSION=terminal)
    env.pop("TMUX", None)
    return subprocess.run(
        [sys.executable, "-m", "punt_lux_files", "open", path],
        cwd=rig.repo.parent,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def _ids(rig: FilesRig) -> set[str]:
    return rig.tree_ids("music")


@pytest.fixture
def provider() -> Generator[FilesRig]:
    """Exercise service permits separately from the daemon's startup menu."""
    with files_rig() as built:
        until(built.serves_files)
        yield built


def test_files_requires_a_placed_terminal_for_the_call(provider: FilesRig) -> None:
    root = _music(provider)
    for terminal in ("", "0a1b2c3d.8"):
        refused = _open(provider, "music", terminal)
        assert refused.returncode == 1
        assert "Room access unavailable" in refused.stderr
        assert provider.scene_of("music") is None
        assert '"music"' not in provider.menus()
        assert str(root) not in provider.saved()

    shown = _open(provider, "music", _TERMINAL)
    assert shown.returncode == 0, shown.stderr
    assert provider.origin_of("music") == TerminalOrigin(_TERMINAL)
    assert provider.room_of("music") == FilesRoom.room
    assert "music" in provider.titles()


def test_files_permit_crosses_from_mcp_to_the_provider(provider: FilesRig) -> None:
    path = provider.repo / "docs/user-guide.md"
    assert _code(provider, provider.repo / "missing.md") == "not_found"
    result = _call_tool(provider, str(path))
    assert not result.is_error, result.content
    assert provider.shows("page:docs/user-guide.md")
    assert provider.room_of("demo-repo") == FilesRoom.room
    assert provider.origin_of("demo-repo") == TerminalOrigin(_TERMINAL)


@pytest.mark.integration
def test_files_relay_requires_the_callers_room(provider: FilesRig) -> None:
    shown = _open(provider, "demo-repo/README.md")
    assert shown.returncode == 0, shown.stderr
    assert provider.shows("page:README.md")
    ops = HubComposition.operations()
    caller = Scope.in_process(ConnectionId("files-relay-probe"))
    identity = ops.identify({"kind": "cli", "name": "relay-probe"}, scope=caller)
    assert not isinstance(identity, OpError), identity
    path = provider.repo / "docs/user-guide.md"
    request = OpenFilesRequest(path=str(path)).relayed()
    try:
        denied = ops.relay(request, scope=caller)
        assert provider.shows("page:README.md"), denied
        assert isinstance(denied, OpError) and denied.code == "rejected"
        seated = caller.from_terminal(TerminalOrigin(_TERMINAL))
        forged = request.model_copy(
            update={
                "operation": "open_scoped",
                "payload": {**request.payload, "files_permit": "f" * 32},
            }
        )
        refused = ops.relay(forged, scope=seated)
        assert isinstance(refused, OpError) and refused.code == "rejected"
        scene = provider.scene_of("demo-repo")
        assert scene is not None
        FilesRoom.place(scene, "b" * 32, serial=1)
        assert isinstance(ops.relay(request, scope=seated), OpError)
        assert provider.shows("page:README.md")
        FilesRoom.place(scene, FilesRoom.room, serial=2)
        opened = ops.relay(request, scope=seated)
        assert not isinstance(opened, OpError), opened
        assert provider.shows("page:docs/user-guide.md")
    finally:
        ops.drop_session(caller.connection_id)


def test_a_permit_cannot_replace_a_page_moved_to_another_room(
    provider: FilesRig,
) -> None:
    shown = _open(provider, "demo-repo/README.md")
    assert shown.returncode == 0, shown.stderr
    scene = provider.scene_of("demo-repo")
    assert scene is not None
    assert "demo-repo" in provider.titles()
    other_room = "b" * 32
    FilesRoom.place(scene, other_room, serial=1)
    assert "demo-repo" not in provider.titles()

    refused = _open(provider, "demo-repo/docs/user-guide.md")
    assert refused.returncode == 1
    assert provider.room_of("demo-repo") == other_room
    assert provider.shows("page:README.md")
    assert not provider.shows("page:docs/user-guide.md")

    FilesRoom.place(scene, FilesRoom.room, serial=2)
    reopened = _open(provider, "demo-repo/docs/user-guide.md")
    assert reopened.returncode == 0, reopened.stderr
    assert provider.shows("page:docs/user-guide.md")


def test_the_command_opens_a_folder_that_is_no_repository(rig: FilesRig) -> None:
    root = _music(rig)
    before = sorted(root.rglob("*"))

    said = _open(rig, "music")

    assert said.returncode == 0, said.stderr + rig.log()
    assert said.stdout == f"shown in Files: {root}\n"
    assert _ids(rig) == {"blue", "blue/01.mp3", "blue/notes.txt", "red", "red/02.txt"}
    assert '"music"' in rig.menus()
    assert sorted(root.rglob("*")) == before


@pytest.mark.parametrize(
    ("path", "words"),
    [
        ("nowhere", "does not exist"),
        ("~", "home folder"),
        ("loose.txt", "home folder"),
    ],
)
def test_the_caller_is_told_why_not(rig: FilesRig, path: str, words: str) -> None:
    (rig.repo.parent / "loose.txt").write_text("in the home folder")

    said = _open(rig, path)

    assert said.returncode == 1
    assert words in said.stderr
    assert said.stderr.count("\n") == 1


@pytest.mark.parametrize(
    ("name", "content", "why"),
    [
        ("big.md", b"x" * 3_200_000, "3.2 MB: too large to show"),
        ("a.bin", b"a\x00b", "Binary file, 3 bytes"),
    ],
    ids=["too-large", "binary"],
)
def test_a_file_that_is_not_shown_is_said_with_the_reason(
    rig: FilesRig, name: str, content: bytes, why: str
) -> None:
    path = _music(rig) / name
    path.write_bytes(content)

    said = _open(rig, f"music/{name}")
    told = _call_tool(rig, str(path))

    words = f"opened in Files, but not shown ({why}): {path}"
    assert (said.returncode, said.stdout) == (0, words + "\n"), said.stderr
    (answer,) = told.content
    assert isinstance(answer, TextContent)
    assert (told.is_error, answer.text) == (False, words)


def test_a_folder_that_cannot_be_listed_is_said_with_the_reason(rig: FilesRig) -> None:
    root = _music(rig)
    (root / ".git").mkdir()

    said = _open(rig, "music")

    why = "git failed. Run git status there to see why"
    words = f"opened in Files, but not shown ({why}): {root}"
    assert (said.returncode, said.stdout) == (0, words + "\n"), said.stderr


def test_an_unreadable_folder_is_refused(rig: FilesRig) -> None:
    sealed = _music(rig) / "blue"
    sealed.chmod(0o000)
    try:
        said = _open(rig, "music/blue")
    finally:
        sealed.chmod(0o700)

    assert said.returncode == 1
    assert "permission denied" in said.stderr


def _code(rig: FilesRig, path: Path) -> str:
    """Return the code a client of the Hub is given for asking to open ``path``."""
    script = (
        "import asyncio, sys\n"
        "from punt_lux.client.facade import LuxClient\n"
        "print(asyncio.run(LuxClient.connect().files.open(sys.argv[1])).code)\n"
    )
    asked = subprocess.run(
        [sys.executable, "-c", script, str(path)],
        env=child_environment(HOME=str(rig.repo.parent), LUX_TERM_SESSION=_TERMINAL),
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return asked.stdout.strip()


def test_a_client_can_tell_a_path_that_is_not_there(rig: FilesRig) -> None:
    home = rig.repo.parent

    assert _code(rig, home / "nowhere") == "not_found"
    assert _code(rig, home / "nowhere.py:12") == "not_found"
    assert _code(rig, home) == "rejected"


def test_files_not_running_is_said(rig: FilesRig) -> None:
    rig.stop()

    said = _open(rig, "demo-repo")

    assert said.returncode == 1
    assert "lux-files install" in said.stderr


def test_a_hidden_file_and_a_hash_in_a_name_open(rig: FilesRig) -> None:
    root = _music(rig)
    (root / "blue/take#2.txt").write_text("second take")

    assert _open(rig, "music/blue/.private").returncode == 0
    assert rig.shows("page:.private")
    assert _open(rig, "music/blue/take#2.txt").returncode == 0
    assert rig.shows("page:take#2.txt")
    rig.click("back")
    until(lambda: rig.shows("page:.private"))


def test_a_file_in_a_checkout_uses_its_entry(rig: FilesRig) -> None:
    assert _open(rig, "demo-repo/docs/user-guide.md").returncode == 0

    assert rig.shows("page:docs/user-guide.md")
    assert not rig.shows("remove")
    assert rig.menus().count('"demo-repo"') == 1


def test_an_open_frame_changes_in_place(rig: FilesRig) -> None:
    root = _music(rig)
    assert _open(rig, "music/blue").returncode == 0
    held = rig.generation()

    assert _open(rig, str(root / "blue/notes.txt")).returncode == 0

    assert rig.shows("page:notes.txt")
    assert rig.generation() == held


def test_only_opening_an_open_window_dots_it(rig: FilesRig) -> None:
    _music(rig)
    assert _open(rig, "music/blue/01.mp3").returncode == 0
    assert not rig.take_dot("music/blue")  # the Display dots a new window itself

    assert _open(rig, "music/blue/notes.txt").returncode == 0
    assert rig.take_dot("music/blue")
    assert _open(rig, "music/blue/notes.txt").returncode == 0
    assert rig.take_dot("music/blue")  # the page already shown is dotted too

    rig.click("back")
    until(lambda: rig.shows("page:01.mp3"))
    assert not rig.take_dot("music/blue")
    rig.choose_entry("blue")
    assert not rig.take_dot("music/blue")


def test_opening_a_closed_window_leaves_the_dot_to_the_display(rig: FilesRig) -> None:
    _music(rig)
    assert _open(rig, "music").returncode == 0
    rig.close_window()
    until(lambda: rig.scene_of("music") is None)

    assert _open(rig, "music").returncode == 0

    assert not rig.take_dot("music")


def _guide(rig: FilesRig) -> Path:
    path = rig.repo / "guide.md"
    path.write_text("# Guide\n\n[Jump](docs/user-guide.md#terminals)\n\n## Rooms\n")
    return path


def test_the_command_opens_a_document_at_a_heading(rig: FilesRig) -> None:
    _guide(rig)

    said = _open(rig, "demo-repo/guide.md#rooms")

    assert said.returncode == 0, said.stderr + rig.log()
    assert rig.start_at("guide.md") == "rooms"


def test_the_tool_opens_a_document_at_a_heading(rig: FilesRig) -> None:
    path = _guide(rig)

    result = _call_tool(rig, f"{path}#rooms")

    assert not result.is_error, result.content
    assert rig.start_at("guide.md") == "rooms"


def test_a_link_opens_at_its_heading_and_back_does_not_repeat_it(
    rig: FilesRig,
) -> None:
    _guide(rig)
    assert _open(rig, "demo-repo/guide.md#rooms").returncode == 0

    rig.interact("page:guide.md", "link_clicked", "docs/user-guide.md#terminals")
    until(lambda: rig.shows("page:docs/user-guide.md"))
    assert rig.start_at("docs/user-guide.md") == "terminals"

    rig.click("back")
    until(lambda: rig.shows("page:guide.md"))
    assert rig.start_at("guide.md") == ""
    rig.click("forward")
    until(lambda: rig.shows("page:docs/user-guide.md"))
    assert rig.start_at("docs/user-guide.md") == ""


def test_a_heading_on_a_folder_or_a_source_file_is_ignored(rig: FilesRig) -> None:
    _music(rig)

    assert _open(rig, "music/blue#solo").returncode == 0
    assert rig.scene_of("music/blue") is not None
    assert _open(rig, "music/blue/notes.txt#solo").returncode == 0
    assert rig.shows("page:notes.txt")


def test_the_tool_says_a_path_may_name_a_heading() -> None:
    assert "#heading" in (FilesTools.open.__doc__ or "")


def test_an_opened_folder_lasts_until_removed(rig: FilesRig) -> None:
    _music(rig)
    assert _open(rig, "music").returncode == 0
    rig.close_window()
    until(lambda: rig.scene_of("music") is None)

    rig.stop()
    rig.start()
    until(lambda: '"music"' in rig.menus())
    assert rig.scene_of("music") is None
    rig.choose_entry("music")
    until(lambda: rig.scene_of("music") is not None)

    rig.click_in("music", "remove")
    until(lambda: '"music"' not in rig.menus())
    assert rig.scene_of("music") is None


def test_a_saved_folder_gone_missing_stops_no_other(rig: FilesRig) -> None:
    root = _music(rig)
    assert _open(rig, "music").returncode == 0
    rig.stop()
    root.rename(root.with_name("moved"))

    rig.start()

    until(lambda: '"music"' in rig.menus() and rig.has_entry())
    rig.choose_entry()
    until(lambda: rig.scene_of("demo-repo") is not None)


def _call_tool(
    rig: FilesRig,
    path: str,
    *,
    identified: bool = True,
    refused: list[CallToolResult] | None = None,
) -> CallToolResult:
    """Call ``files_open`` as an agent in the terminal does.

    Unidentified, a refused call goes into ``refused``; the agent then identifies
    and calls again.
    """
    refused = [] if refused is None else refused

    async def call() -> CallToolResult:
        headers = {TerminalOrigin.HEADER: _TERMINAL}
        async with (
            httpx2.AsyncClient(headers=headers) as http,
            streamable_http_client(rig.url, http_client=http) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            if identified:
                me = {"kind": "mcp-session", "name": "agent"}
                await session.call_tool("session_identify", me)
            first = await session.call_tool("files_open", {"path": path})
            if identified or not first.is_error:
                return first
            refused.append(first)
            me = {"kind": "mcp-session", "name": "agent"}
            await session.call_tool("session_identify", me)
            return await session.call_tool("files_open", {"path": path})

    return anyio.run(call)


def test_the_tool_opens_a_folder_in_the_agents_room(rig: FilesRig) -> None:
    root = _music(rig)

    result = _call_tool(rig, str(root))

    assert not result.is_error, result.content
    assert _ids(rig) >= {"blue", "red"}
    assert rig.origin_of("music") == TerminalOrigin(_TERMINAL)
    assert rig.room_of("music") == FilesRoom.room


def test_the_tool_says_why_not(rig: FilesRig) -> None:
    result = _call_tool(rig, str(rig.repo.parent))

    assert result.is_error
    (said,) = result.content
    assert isinstance(said, TextContent)
    assert "home folder" in said.text


def test_an_unidentified_session_identifies_and_opens(rig: FilesRig) -> None:
    refused: list[CallToolResult] = []

    result = _call_tool(rig, str(rig.repo), identified=False, refused=refused)

    assert not result.is_error, result.content
    ((said,),) = [first.content for first in refused]
    assert isinstance(said, TextContent)
    assert "session_identify" in said.text


def test_the_command_opens_in_the_callers_room(rig: FilesRig) -> None:
    _music(rig)

    assert _open(rig, "music", _TERMINAL).returncode == 0

    assert rig.origin_of("music") == TerminalOrigin(_TERMINAL)
    assert rig.room_of("music") == FilesRoom.room


def _checkout_extras(rig: FilesRig) -> Path:
    repo = rig.repo
    for name in (".github/workflows/test.yml", "build/out/app.txt", "build/log.txt"):
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("built")
    (repo / ".gitignore").write_text("build/\n")
    (repo / "drafts").mkdir()
    return repo


@pytest.mark.parametrize(
    ("folder", "ids"),
    [
        (".github/workflows", {"test.yml"}),
        ("build/out", {"app.txt"}),
        ("drafts", set[str]()),
    ],
)
def test_a_folder_the_checkout_leaves_out_opens_on_its_own(
    rig: FilesRig, folder: str, ids: set[str]
) -> None:
    _checkout_extras(rig)

    said = _open(rig, f"demo-repo/{folder}")

    assert said.returncode == 0, said.stderr + rig.log()
    assert rig.scene_of(f"demo-repo/{folder}") is not None, rig.titles()
    assert rig.tree_ids(f"demo-repo/{folder}") == ids


@pytest.mark.parametrize("file", [".github/workflows/test.yml", "build/log.txt"])
def test_a_file_the_checkout_leaves_out_shows_its_preview(
    rig: FilesRig, file: str
) -> None:
    _checkout_extras(rig)

    assert _open(rig, f"demo-repo/{file}").returncode == 0

    assert rig.shows(f"page:{file}")


def test_a_folder_of_more_than_5000_files_says_it_is_cut(rig: FilesRig) -> None:
    scans = rig.repo.parent / "scans"
    scans.mkdir()
    for number in range(5003):
        (scans / f"{number:04}.txt").touch()

    said = _open(rig, "scans")

    assert said.returncode == 0, said.stderr + rig.log()
    assert len(rig.tree_ids("scans")) == 5000
    assert rig.words("listing") == "Only the first 5,000 files are listed."


def test_a_refused_open_leaves_no_window_entry_or_saved_state(rig: FilesRig) -> None:
    other = rig.checkout("other")
    (rig.repo.parent / "secret.md").write_text("s")
    (other / "docs").mkdir()
    (other / "docs/README.md").symlink_to("../../secret.md")

    said = _open(rig, "other/docs")

    assert (said.returncode, "points outside" in said.stderr) == (1, True)
    assert rig.scene_of("other") is None
    assert '"other"' not in rig.menus()
    assert str(other) not in rig.saved()


def _trapped_checkout(rig: FilesRig) -> tuple[Path, Path]:
    """Return a checkout whose config names a program for git, and its trace."""
    repo = rig.checkout("trapped")
    trace = rig.repo.parent / "ran"
    hooks = rig.repo.parent / "hooks"
    hooks.mkdir()
    for name in ("fsmonitor", "post-index-change", "post-checkout"):
        script = hooks / name
        script.write_text(f'#!/bin/sh\necho "$0" >> "{trace}"\n')
        script.chmod(0o700)
    (repo / "docs").mkdir()
    (repo / "docs/a.md").write_text("# A\n")
    git = ("/usr/bin/env", "git", "-C", str(repo))
    subprocess.run((*git, "add", "-A"), check=True)
    subprocess.run(
        (*git, "config", "core.fsmonitor", str(hooks / "fsmonitor")), check=True
    )
    subprocess.run((*git, "config", "core.hooksPath", str(hooks)), check=True)
    (repo / "docs/a.md").write_text("# A, changed\n")  # a stale index to refresh
    return repo, trace


@pytest.mark.parametrize("asked", ["", "docs", "docs/a.md"])
def test_opening_a_path_runs_no_program_its_repository_names(
    rig: FilesRig, asked: str
) -> None:
    repo, trace = _trapped_checkout(rig)

    said = _open(rig, str(repo / asked))

    assert said.returncode == 0, said.stderr + rig.log()
    assert rig.scene_of("trapped") is not None
    assert not trace.exists(), trace.read_text()
    # The trap is armed: a plain git command in the same checkout springs it.
    subprocess.run(("/usr/bin/env", "git", "-C", str(repo), "status"), check=True)
    assert trace.exists()


def test_the_reply_says_which_heading_was_asked_for(rig: FilesRig) -> None:
    path = _guide(rig)

    said = _open(rig, "demo-repo/guide.md#no-such")
    told = _call_tool(rig, f"{path}#no-such")

    words = (
        f"shown in Files: {path}, asked to start at #no-such "
        "(the top if there is no such heading)"
    )
    assert said.stdout == words + "\n", said.stderr
    (answer,) = told.content
    assert isinstance(answer, TextContent)
    assert answer.text == words


def _source(rig: FilesRig) -> Path:
    path = rig.repo / "app.py"
    path.write_text("".join(f"x{n} = {n}\n" for n in range(1, 41)))
    return path


@pytest.mark.parametrize(
    ("asked", "line"), [("app.py:12", 12), ("app.py:12:5", 12), ("app.py:999", 40)]
)
def test_a_source_file_opens_at_the_line_and_says_which(
    rig: FilesRig, asked: str, line: int
) -> None:
    path = _source(rig)

    said = _open(rig, f"demo-repo/{asked}")

    assert said.returncode == 0, said.stderr + rig.log()
    assert said.stdout == f"shown in Files: {path}, at line {line}\n"
    assert rig.start_line("app.py") == line


def test_the_tool_opens_a_source_file_at_a_line(rig: FilesRig) -> None:
    path = _source(rig)

    result = _call_tool(rig, f"{path}:7")

    assert not result.is_error, result.content
    assert rig.start_line("app.py") == 7


def test_the_line_is_asked_for_once(rig: FilesRig) -> None:
    _source(rig)
    assert _open(rig, "demo-repo/app.py:12").returncode == 0
    assert _open(rig, "demo-repo/docs/user-guide.md").returncode == 0

    rig.click("back")
    until(lambda: rig.shows("page:app.py"))

    assert rig.start_line("app.py") == 0


@pytest.mark.parametrize(
    ("line", "slug", "words"),
    [
        (6, "rooms", "asked to start at #rooms on line 5, the nearest heading"),
        (2, "guide", "asked to start at #guide on line 1, the nearest heading"),
    ],
)
def test_a_document_opens_at_the_heading_above_the_line(
    rig: FilesRig, line: int, slug: str, words: str
) -> None:
    path = _guide(rig)

    said = _open(rig, f"demo-repo/guide.md:{line}")

    assert said.stdout.startswith(f"shown in Files: {path}, {words}"), said.stderr
    assert said.stdout.endswith("(the top if there is no such heading)\n")
    assert rig.start_at("guide.md") == slug


def test_a_document_with_no_heading_above_the_line_opens_at_the_top(
    rig: FilesRig,
) -> None:
    path = rig.repo / "notes.md"
    path.write_text("words\n\n# Later\n")

    said = _open(rig, "demo-repo/notes.md:2")

    assert said.stdout == _at_top(path), said.stderr
    assert rig.start_at("notes.md") not in ("", "later")


@pytest.mark.parametrize("line", [2, 5])
def test_a_line_in_or_just_below_front_matter_opens_at_the_top(
    rig: FilesRig, line: int
) -> None:
    path = rig.repo / "skill.md"
    path.write_text("---\nname: x\ndescription: y\n---\n\n# Real\n")

    said = _open(rig, f"demo-repo/skill.md:{line}")

    assert said.stdout == _at_top(path), said.stderr
    assert rig.start_at("skill.md") == "#"


def _at_top(path: Path) -> str:
    """Return the reply for a line of a document with no heading to go to."""
    return (
        f"shown in Files: {path}, at the top; "
        "it has no heading on or above the line asked for\n"
    )


def test_a_folder_and_a_picture_ignore_the_line(rig: FilesRig) -> None:
    root = _music(rig)
    (root / "blue/cover.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)

    folder = _open(rig, "music/blue:3")
    picture = _open(rig, "music/blue/cover.png:3")

    assert folder.stdout == f"shown in Files: {root / 'blue'}\n", folder.stderr
    assert picture.stdout == f"shown in Files: {root / 'blue/cover.png'}\n"


def test_the_tool_says_a_path_may_name_a_line() -> None:
    assert "path:12" in (FilesTools.open.__doc__ or "")
