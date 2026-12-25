"""One small floating frame of text lines that the terminal menu owns."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.wire.operations import OpError, RenderRequest
from punt_lux.wire.operations.render import FrameFlags, FrameSpec

if TYPE_CHECKING:
    from punt_lux.pty.menu_clients import TerminalClients


class NoticeFrame:
    """Put lines of text on screen under one scene, and say whether it is open."""

    _clients: TerminalClients
    _scene: str

    def __new__(cls, clients: TerminalClients, scene: str) -> Self:
        self = super().__new__(cls)
        self._clients, self._scene = clients, scene
        return self

    async def show(self, title: str, lines: tuple[str, ...]) -> None:
        """Open the frame, or replace what an open one says.

        Raises:
            OSError: The Hub is unreachable or refused the frame.
        """
        elements: list[dict[str, object]] = [
            {"kind": "text", "id": f"line{number}", "content": line}
            for number, line in enumerate(lines)
        ]
        request = RenderRequest(
            scene_id=self._scene,
            title=title,
            elements=elements,
            frame=FrameSpec(lifetime="owned", flags=FrameFlags(floating=True)),
        )
        result = await self._clients.client().scene.show(request)
        if isinstance(result, OpError):
            raise OSError(f"{self._scene} frame not shown: {result.reason}")

    async def is_open(self) -> bool:
        """Say whether the Hub still holds the frame.

        Raises:
            OSError: The Hub is unreachable or refused the query.
        """
        scenes = await self._clients.client().scene.ls()
        if isinstance(scenes, OpError):
            raise OSError(f"{self._scene} frame not read: {scenes.reason}")
        return any(scene.local_id == self._scene for scene in scenes.scenes)
