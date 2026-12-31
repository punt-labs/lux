"""Run pytest and publish results to the Hub on the same host."""

from __future__ import annotations

import asyncio
import os
from contextlib import suppress
from typing import TYPE_CHECKING, Self, cast, final

from punt_lux.build.pytest_command import PytestCommand
from punt_lux.build.results import BuildState
from punt_lux.build.scene import BuildScene
from punt_lux.client.facade import LuxClient
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.patches import UpdateRequest

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.operations.render import RenderRequest


class BuildDisplayError(RuntimeError):
    """The local Hub could not show the results frame."""


@final
class BuildRunner:
    """Own the results frame and run one local pytest command at a time."""

    __slots__ = ("_client", "_command", "_published", "_requests", "_scene", "_state")
    _client: LuxClient
    _command: PytestCommand
    _published: RenderRequest | None
    _requests: asyncio.Queue[tuple[str, ...]]
    _scene: BuildScene
    _state: BuildState

    def __new__(cls, frame_id: str | None, title: str, args: tuple[str, ...]) -> Self:
        """Set up the result scene and the matching REST and listen identity."""
        self = super().__new__(cls)
        origin = TerminalOrigin.from_environment(os.environ)
        if frame_id is None:
            scope = origin.session or f"pid-{os.getpid()}"
            frame_id = f"build-results-{scope}"
        self._command = PytestCommand(args)
        self._state = BuildState()
        self._scene = BuildScene(frame_id, title, self._state)
        self._published = None
        self._requests = asyncio.Queue(maxsize=1)
        identity = ClientIdentity(kind="app", name=frame_id, friendly=title)
        self._client = LuxClient.for_identity(identity, origin=origin)
        return self

    async def run(self, *, once: bool) -> int:
        """Run pytest once, or keep the live frame available for reruns."""
        if once:
            return await self._run_tests((), interactive=False)
        ready = asyncio.Event()
        listener = self._client.listener(
            on_callback=lambda _name: None,
            on_event=self._receive,
            on_connect=ready.set,
        )
        listener.subscribe(self._scene.topic)
        leg = asyncio.create_task(listener.listen())
        try:
            try:
                await asyncio.wait_for(ready.wait(), timeout=10)
            except TimeoutError as exc:
                msg = "The Hub did not open the build results listen connection."
                raise BuildDisplayError(msg) from exc
            await self._run_tests((), interactive=True)
            while True:
                await self._run_tests(await self._requests.get(), interactive=True)
        finally:
            leg.cancel()
            with suppress(asyncio.CancelledError):
                await leg

    def _receive(self, topic: str, payload: Mapping[str, object]) -> None:
        if not self._requests.full():
            selectors = self._scene.resolve(topic, payload)
            if selectors is not None:
                self._requests.put_nowait(selectors)

    async def _run_tests(self, selectors: tuple[str, ...], *, interactive: bool) -> int:
        command = self._command.argv(selectors)
        self._state.begin(command, selective=bool(selectors))
        await self._publish(interactive=interactive)
        try:
            child = await asyncio.create_subprocess_exec(
                *command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                env={**os.environ, "PYTHONUNBUFFERED": "1", "PY_COLORS": "0"},
            )
        except OSError as exc:
            self._state.finish(
                1, detail=f"Could not start pytest: {exc.strerror or exc}"
            )
            await self._publish(interactive=interactive)
            return 1
        try:
            output = cast("asyncio.StreamReader", child.stdout)
            async for line in output:
                if self._state.apply(line.decode(errors="replace")):
                    await self._publish(interactive=interactive)
            code = await child.wait()
        finally:
            if child.returncode is None:
                with suppress(ProcessLookupError):
                    child.kill()
                await child.communicate()
        self._state.finish(code)
        await self._publish(interactive=interactive)
        return code if code >= 0 else 128 - code

    async def _publish(self, *, interactive: bool) -> None:
        request = self._scene.render(interactive=interactive)
        previous = self._published
        if previous is not None and previous.elements[1:] == request.elements[1:]:
            result = await self._client.scene.update(
                request.scene_id,
                UpdateRequest.parse(
                    [
                        {
                            "id": "summary",
                            "set": {"content": request.elements[0]["content"]},
                        }
                    ]
                ),
            )
        else:
            result = await self._client.scene.show(request)
        if isinstance(result, OpError):
            raise BuildDisplayError(result.reason)
        self._published = request
