"""Real Hub, terminal service and helper: a clicked path reaches Files in full.

Files itself is stood in for by a client serving its ``open`` operation.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from pathlib import Path

import pytest

pytest.importorskip("pyghostty")

from punt_lux.client.facade import LuxClient
from punt_lux.client.request_server import RequestRefusedError, RequestServer
from punt_lux.hub.hub_composition import HubComposition
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.hub.hub_store_factory import hub_display
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.messages.remote_invocation import (
    RemoteEventHandlerInvocation,
)
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations import OpError
from punt_lux.wire.operations.render import RenderRequest
from punt_lux.wire.operations.service_requests import RelayRequest
from punt_lux.wire.operations.service_results import RelayReply
from tests.live_luxd import running_luxd, until

pytestmark = pytest.mark.integration

_CALLER = Scope.in_process(ConnectionId("path-probe"))


class _Files:
    """Serve ``open`` as Files would, keeping what it was asked for.

    Files answers ``not_found`` for a path that is missing and ``rejected`` for
    every other refusal, each with a sentence of its own.
    """

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []  # (path, terminal session)
        self.ready = threading.Event()
        self._client = LuxClient.for_identity(
            ClientIdentity(kind="app", name="files-stand-in", friendly="Files"),
            timeout=10.0,
        )
        self._listener = self._client.listener(
            on_callback=lambda _key: None,
            on_event=lambda _topic, _payload: None,
            on_connect=self._register,
            on_request=self._serve,
        )
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run, daemon=True)

    @contextmanager
    def serving(self) -> Generator[None]:
        self._thread.start()
        try:
            assert self.ready.wait(10), "the stand-in Files never registered"
            yield
        finally:
            self._loop.call_soon_threadsafe(self._listener.stop)
            self._thread.join(timeout=10)

    def _run(self) -> None:
        try:
            self._loop.run_until_complete(self._listener.listen())
            self._loop.run_until_complete(self._loop.shutdown_default_executor())
        finally:
            self._loop.close()

    async def _register(self) -> None:
        registered = await self._client.service.register("files")
        assert not isinstance(registered, OpError), registered
        self.ready.set()

    async def _serve(
        self, _service: str, _operation: str, payload: Mapping[str, object]
    ) -> Mapping[str, object]:
        path = str(payload["path"])
        self.asked.append((path, RequestServer.current_origin().session))
        if not Path(path.split(":")[0]).exists():
            raise RequestRefusedError("not_found", f"Not opened: {path} is missing")
        if path.endswith(".private"):
            raise RequestRefusedError("rejected", f"Not opened: {path} is private")
        return {"path": path, "shown": "file"}


def _reply(operation: str, **payload: object) -> dict[str, object]:
    reply = HubComposition.operations().relay(
        RelayRequest(service="terminal", operation=operation, payload=dict(payload)),
        scope=_CALLER,
    )
    assert isinstance(reply, RelayReply), reply
    return reply.payload


def _click(scene_id: str, path: str) -> None:
    """Deliver what the Display sends for a Ctrl+click on ``path``."""
    HubInteractionDispatch.dispatch(
        RemoteEventHandlerInvocation(
            element_id="t",
            action="path_clicked",
            event_kind="path_clicked",
            value=path,
            scene_id=scene_id,
        )
    )


def _notice() -> str:
    for scene in hub_display.live_scene_ids():
        for root in hub_display.scene_roots(scene):
            if isinstance(root, TerminalElement):
                return root.notice
    return ""


@contextmanager
def _terminal_service(home: Path, port: int) -> Generator[None]:
    state = home / ".punt-labs/lux"
    state.mkdir(parents=True)
    (state / "hub.port").write_text(str(port))
    # The program leaves the folder it was started in, as a shell's ``cd`` does.
    (state / "terminals.toml").write_text(
        '[[launcher]]\nname = "inner"\n'
        'command = "cd inner && exec sleep 60"\n'
        f'cwd = "{home / "project"}"\n'
    )
    env = {**os.environ, "HOME": str(home)}
    env.pop("LUX_PTY_NO_MENU", None)
    process = subprocess.Popen(
        [sys.executable, "-m", "punt_lux.pty", "--socket", str(home / "p.sock")],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        yield
    finally:
        if process.poll() is None:
            process.terminate()
        _, errors = process.communicate(timeout=10)
        assert process.returncode == 0, errors.decode()


def test_a_clicked_path_opens_from_the_folder_the_program_is_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = Path(tempfile.mkdtemp(prefix="lux-"))
    inner = home / "project/inner"
    inner.mkdir(parents=True)
    (inner / "app.py").write_text("print()\n")
    (inner / "key.private").write_text("")
    monkeypatch.setenv("HOME", str(home))
    try:
        with running_luxd() as port, _terminal_service(home, port):
            ops = HubComposition.operations()
            declared = ops.identify(
                {"kind": "cli", "name": "path-probe"}, scope=_CALLER
            )
            assert not isinstance(declared, OpError), declared
            until(
                lambda: any(
                    entry.service == "terminal"
                    for entry in ops.list_services(scope=_CALLER).services
                ),
                timeout=10,
            )
            session = str(_reply("new", launcher="inner", token="t-1")["session"])
            shown = ops.render(
                RenderRequest(
                    scene_id="paths",
                    elements=[{"kind": "terminal", "id": "t", "session": session}],
                ),
                scope=_CALLER,
            )
            assert not isinstance(shown, OpError), shown
            (scene_id,) = [
                str(scene)
                for scene in hub_display.live_scene_ids()
                if str(scene).endswith("paths")
            ]
            want = f"{inner.resolve()}/app.py:1"
            # The program changes folder once its shell has started.
            until(
                lambda: (
                    _reply("folder", session=session)["folder"] == str(inner.resolve())
                ),
                timeout=30,
            )
            files = _Files()
            try:
                _click(scene_id, "app.py:1")
                until(lambda: _notice() == "Files is not running", timeout=20)
                with files.serving():
                    _click(scene_id, "app.py:1")
                    until(lambda: bool(files.asked), timeout=20)
                    assert (files.asked, _notice()) == ([(want, session)], "")
                    _click(scene_id, f"{inner}/key.private")
                    until(lambda: _notice() == "Files could not open that", timeout=20)
                    _click(scene_id, "gone.py")
                    until(lambda: _notice() == "That path is not there", timeout=20)
                    until(lambda: _notice() == "", timeout=20)
            finally:
                _reply("kill", session=session)
    finally:
        shutil.rmtree(home, ignore_errors=True)
