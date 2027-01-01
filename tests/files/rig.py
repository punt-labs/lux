"""A real Hub, the ``lux-files`` daemon as a process, and a person's clicks."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Self, final

import pytest

from punt_lux.client.facade import LuxClient
from punt_lux.hub import hub_display
from punt_lux.hub.element_index import UnknownElementError, UnknownSceneError
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.hub.replicator_instance import hub_callback_router
from punt_lux.kernel.checkout import PERSONAL, Checkout
from punt_lux.kernel.enabled_checkouts import EnabledCheckouts
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.wire.model import RemoteEventHandlerInvocation
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.elements.tree import TreeElement
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.session_callback import CallbackInvocation
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations import OpError
from punt_lux_files import BrowserState, CheckoutView
from punt_lux_files.files_daemon import FilesDaemon
from punt_lux_files.history import History
from punt_lux_files.repository_browser import RepositoryBrowser
from tests.files.child_environment import child_environment
from tests.live_luxd import http_get, leaf_id, running_luxd, until

__all__ = ["FilesRig", "daemon_in_this_process", "files_rig", "unlisted_rig"]


@final
class FilesRig:
    """One temporary home, one repository and the daemon serving it."""

    _port: int  # 0: no in-process Hub; the daemon finds its own
    _home: Path
    _repo: Path
    # None: the daemon is not running.
    _daemon: subprocess.Popen[bytes] | None
    __slots__ = ("_daemon", "_home", "_port", "_repo")

    def __new__(cls, home: Path, port: int = 0) -> Self:
        self = super().__new__(cls)
        self._port, self._home = port, home
        # Lux knows a checkout by its real path, and macOS links /tmp.
        self._repo = home.resolve() / "demo-repo"
        self._daemon = None
        self._write_repo()
        (home / ".punt-labs/lux").mkdir(parents=True, mode=0o700)
        if port:
            self.join(port)
        return self

    def join(self, port: int) -> None:
        """Point the daemon, and this rig, at the Hub on ``port``."""
        self._port = port
        (self._home / ".punt-labs/lux/hub.port").write_text(str(port))

    @property
    def url(self) -> str:
        """Return the address of the Hub's MCP endpoint."""
        return f"http://127.0.0.1:{self._port}/mcp"

    @property
    def repo(self) -> Path:
        return self._repo

    def _write_repo(self) -> None:
        files = {
            "README.md": "# Demo\n\nRead the [User Guide](docs/user-guide.md).\n"
            "Or try [a way out](../secret.txt).\n",
            "docs/user-guide.md": "# User Guide\n\n[Home](../README.md)\n",
        }
        for name, text in files.items():
            path = self._repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        subprocess.run(
            ("/usr/bin/env", "git", "init", "-q"), cwd=self._repo, check=True
        )

    def enable(self) -> None:
        self.mark(self._repo)
        self._sync()

    def mark(self, folder: Path) -> None:
        """Turn Lux on in ``folder`` without telling the list."""
        marker = folder / PERSONAL / "enabled"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()

    @contextmanager
    def connected(self, folder: Path) -> Generator[None]:
        """Hold a client on the Hub that reports working in ``folder``."""
        identity = ClientIdentity(kind="cli", name=folder.name, repo=str(folder))
        joined = threading.Event()
        loop = asyncio.new_event_loop()
        with _Home(self._home):
            listener = LuxClient.for_identity(identity).listener(
                on_callback=lambda _: None,
                on_event=lambda _topic, _payload: None,
                on_connect=joined.set,
            )
            task = loop.create_task(listener.listen())
            thread = threading.Thread(
                target=_run_until_cancelled, args=(loop, task), daemon=True
            )
            thread.start()
            assert joined.wait(timeout=10), f"no connection from {folder}"
        try:
            yield
        finally:
            loop.call_soon_threadsafe(task.cancel)
            thread.join(timeout=10)

    def checkout(self, name: str) -> Path:
        """Make a second git checkout, with Lux not turned on in it."""
        root = self._repo.parent / name
        self._git("init", "-q", str(root))
        return root

    def listed(self) -> list[str]:
        """Return the folders on the list of checkouts."""
        path = self._home / ".punt-labs/lux/checkouts.json"
        return json.loads(path.read_text()) if path.exists() else []

    def disable(self) -> None:
        (self._repo / PERSONAL / "enabled").unlink()
        self._sync()

    def _sync(self, repo: Path | None = None) -> None:
        with _Home(self._home):
            assert EnabledCheckouts.sync(Checkout(repo or self._repo)) == ""

    def enable_another(self, folder: str, *, worktree: bool = False) -> Path:
        """Enable a second checkout at ``folder``, under the temporary home."""
        root = self._home / folder
        if worktree:
            self._git("add", "-A")
            self._git("-c", "user.name=a", "-c", "user.email=a@b", "commit", "-qm", "1")
            self._git("worktree", "add", "-q", str(root))
        else:
            root.mkdir(parents=True)
            self._git("init", "-q", str(root))
        (root / PERSONAL).mkdir(parents=True, exist_ok=True)
        (root / PERSONAL / "enabled").touch()
        self._sync(root)
        return root

    def _git(self, *args: str) -> None:
        subprocess.run(("/usr/bin/env", "git", *args), cwd=self._repo, check=True)

    def titles(self) -> set[str]:
        """Return the titles of the frames the Hub holds."""
        frames = json.loads(http_get(self._port, "/scenes"))["frames"]
        return {frame["title"] for frame in frames}

    def start(self) -> None:
        env = child_environment(HOME=str(self._home))
        with (self._home / "daemon.log").open("ab") as log:
            self._daemon = subprocess.Popen(
                [sys.executable, "-m", "punt_lux_files", "run"],
                env=env,
                stdout=log,
                stderr=log,
            )

    def stop(self) -> None:
        daemon, self._daemon = self._daemon, None
        if daemon is None:
            return
        assert daemon.poll() is None, self.log()
        daemon.terminate()
        daemon.wait(timeout=10)

    def log(self) -> str:
        return (self._home / "daemon.log").read_text(errors="replace")

    def menus(self) -> str:
        """Return the Hub's menus as text."""
        return json.dumps(
            json.loads(http_get(self._port, "/menus")), ensure_ascii=False
        )

    def has_entry(self) -> bool:
        return '"demo-repo"' in self.menus()

    def choose_entry(self, label: str = "demo-repo", *, room: str = "") -> None:
        until(lambda: f'"{label}"' in self.menus())
        leaf = leaf_id(self._port, label)
        if room:
            click = RemoteEventHandlerInvocation(
                element_id=leaf, action="menu", value={"room": room}
            )
            HubInteractionDispatch.dispatch(
                RemoteEventHandlerInvocation.from_dict(click.to_dict())
            )
            return
        assert (
            hub_callback_router.route(CallbackInvocation.from_menu_id(leaf)) == "routed"
        )

    def scene(self) -> SceneId | None:
        """Return the Files scene the Hub holds, or None when it holds none."""
        found = [s for s in hub_display.live_scene_ids() if "files-" in s]
        return found[0] if found else None

    def scene_of(self, folder: str) -> SceneId | None:
        """Return the Hub's Files scene of ``folder``, beside the repository."""
        root = self._repo.parent / folder
        wanted = SceneId(RepositoryBrowser.scene_id_for(root))
        live = hub_display.live_scene_ids()
        return next((s for s in live if s.endswith(wanted)), None)

    def tree_ids(self, folder: str) -> set[str]:
        """Return the node ids of the tree in ``folder``'s frame."""
        scene = self.scene_of(folder)
        assert scene is not None
        tree = hub_display.resolve(scene, ElementId("tree"))
        assert isinstance(tree, TreeElement)
        pending, found = list(tree.nodes), set[str]()
        while pending:
            node = pending.pop()
            found.add(node.id)
            pending.extend(node.children)
        return found

    def generation(self) -> int:
        """Return which showing the one Files frame is on."""
        scene = self.scene()
        assert scene is not None
        frame = hub_display.frames.presentation_for(scene).frame_id
        return hub_display.frames.generation_of(frame).serial

    def origin_of(self, folder: str) -> TerminalOrigin:
        """Return the terminal that chose the Room of ``folder``'s frame."""
        scene = self.scene_of(folder)
        assert scene is not None
        return hub_display.frames.presentation_for(scene).origin

    def take_dot(self, folder: str) -> bool:
        """Report whether a show of ``folder``'s frame asked for a look.

        Taken as the Display would take it, so the next call reports later shows.
        """
        scene = self.scene_of(folder)
        assert scene is not None
        shown = hub_display.frames.presentation_for(scene)
        hub_display.frames.delivered(scene, shown)
        return shown.worth_a_look

    def click_in(self, folder: str, button: str) -> None:
        """Click a button in ``folder``'s frame."""
        scene = self.scene_of(folder)
        assert scene is not None
        hub_display.resolve(scene, ElementId(button))
        self.interact(button, "button_clicked", True)

    def shows(self, element_id: str) -> bool:
        if (scene := self.scene()) is None:
            return False
        try:
            hub_display.resolve(scene, ElementId(element_id))
        except (UnknownElementError, UnknownSceneError):
            return False
        return True

    def words(self, element_id: str) -> str:
        """Return the text of ``element_id``, empty when it is not shown."""
        scene = self.scene()
        if scene is None or not self.shows(element_id):
            return ""
        element = hub_display.resolve(scene, ElementId(element_id))
        assert isinstance(element, TextElement)
        return element.content

    def start_at(self, path: str) -> str:
        """Return the heading the page of ``path`` is to open at, or empty."""
        scene = self.scene()
        assert scene is not None
        element = hub_display.resolve(scene, ElementId(f"page:{path}"))
        assert isinstance(element, MarkdownElement)
        document = element.features.document
        assert document is not None
        return document.start_at

    def start_line(self, path: str) -> int:
        """Return the line the listing of ``path`` is to open at, or 0."""
        scene = self.scene()
        assert scene is not None
        element = hub_display.resolve(scene, ElementId(f"page:{path}"))
        assert isinstance(element, MarkdownElement)
        return element.features.start_line

    def close_window(self) -> None:
        """Press the frame's close button."""
        scene = self.scene()
        assert scene is not None
        frame = hub_display.frames.presentation_for(scene).frame_id
        identity = ClientIdentity(kind="cli", name="the person")
        with _Home(self._home):
            client = LuxClient.for_identity(identity)
            ended = asyncio.run(client.frame.end(frame))
        assert not isinstance(ended, OpError), ended

    def saved(self) -> str:
        """Return the state file, empty before it exists."""
        path = self._home / ".punt-labs/lux/files.json"
        return path.read_text() if path.exists() else ""

    def click(self, button: str) -> None:
        """Click a button of the frame: the Hub publishes what it declares."""
        assert self.shows(button)
        self.interact(button, "button_clicked", True)

    def save_open_at(self, path: str) -> None:
        """Leave the frame saved as open on ``path``."""
        view = CheckoutView(History((path,)), frame="open")
        with _Home(self._home) as home:
            BrowserState(home).save(self._repo, view)

    def answers_back(self) -> bool:
        """Click Back and report whether the README came up."""
        if self.shows("page:README.md"):
            return True
        self.click("back")
        time.sleep(1)
        return False

    def interact(self, element_id: str, event_kind: str, value: object) -> None:
        """Send what the Display sends when the person acts on an element."""
        HubInteractionDispatch.dispatch(
            RemoteEventHandlerInvocation(
                element_id=element_id,
                action=event_kind,
                event_kind=event_kind,
                value=value,
                ts=1.0,
                scene_id=self.scene(),
            )
        )


def _run_until_cancelled(
    loop: asyncio.AbstractEventLoop, task: asyncio.Task[None]
) -> None:
    with suppress(asyncio.CancelledError):
        loop.run_until_complete(task)
    loop.close()


@final
class _Home:
    """Point ``HOME`` elsewhere for one call."""

    _home: Path
    _before: str
    __slots__ = ("_before", "_home")

    def __new__(cls, home: Path) -> Self:
        self = super().__new__(cls)
        self._home, self._before = home, ""
        return self

    def __enter__(self) -> LuxHome:
        self._before = os.environ["HOME"]
        os.environ["HOME"] = str(self._home)
        return LuxHome.resolve()

    def __exit__(self, *_: object) -> None:
        os.environ["HOME"] = self._before


@contextmanager
def files_rig() -> Generator[FilesRig]:
    """Yield a rig with the repository enabled and the daemon running."""
    with (
        tempfile.TemporaryDirectory(prefix="lxf-", dir="/tmp") as directory,
        running_luxd() as port,
    ):
        rig = FilesRig(Path(directory), port)
        rig.enable()
        rig.start()
        try:
            yield rig
        finally:
            rig.stop()


@contextmanager
def unlisted_rig() -> Generator[FilesRig]:
    """Yield a rig with an empty list of checkouts and no daemon yet."""
    with (
        tempfile.TemporaryDirectory(prefix="lxf-", dir="/tmp") as directory,
        running_luxd() as port,
    ):
        rig = FilesRig(Path(directory), port)
        try:
            yield rig
        finally:
            rig.stop()


@contextmanager
def daemon_in_this_process() -> Generator[int]:
    """Serve Files on a loop in its own thread; yield that thread's id."""
    loop = asyncio.new_event_loop()
    task = loop.create_task(FilesDaemon(LuxHome.resolve()).serve())

    def run() -> None:
        with pytest.raises(asyncio.CancelledError):
            loop.run_until_complete(task)
        loop.close()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    try:
        assert thread.ident is not None
        yield thread.ident
    finally:
        loop.call_soon_threadsafe(task.cancel)
        thread.join(timeout=20)
