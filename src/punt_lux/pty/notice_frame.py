"""One small floating frame of text lines that the terminal menu owns."""

from __future__ import annotations

import secrets
from typing import TYPE_CHECKING, Self

from punt_lux.wire.model.id_separator import ID_SEPARATOR
from punt_lux.wire.operations import OpError, RenderRequest
from punt_lux.wire.operations.render import FrameFlags, FrameSpec

if TYPE_CHECKING:
    from punt_lux.pty.menu_clients import TerminalClients


class NoticeFrame:
    """Put lines of text on screen under one scene, and say whether it is open.

    ``answer`` is for a click and ``show`` for a refresh. A frame the user docked
    stays docked while its scene is replaced, and only the Display moves a
    frame, so an answer goes into a new frame, which comes up on screen.
    """

    _clients: TerminalClients
    _scene: str
    _frame_id: str

    def __new__(cls, clients: TerminalClients, scene: str) -> Self:
        self = super().__new__(cls)
        self._clients, self._scene = clients, scene
        self._frame_id = scene
        return self

    async def answer(self, title: str, lines: tuple[str, ...]) -> None:
        """Put the lines on screen for a user who has just asked for them.

        Raises:
            OSError: The Hub is unreachable or refused the frame.
        """
        # Random, so a restarted helper cannot reuse a docked frame's id.
        self._frame_id = f"{self._scene}.{secrets.token_hex(4)}"
        await self.show(title, lines)

    async def show(self, title: str, lines: tuple[str, ...]) -> None:
        """Open the frame, or replace what an open one says where it stands.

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
            frame=FrameSpec(
                frame_id=self._frame_id,
                lifetime="owned",
                flags=FrameFlags(floating=True),
            ),
        )
        result = await self._clients.client().scene.show(request)
        if isinstance(result, OpError):
            raise OSError(f"{self._scene} frame not shown: {result.reason}")

    async def is_open(self) -> bool:
        """Say whether the Hub still holds the frame, and adopt where it is.

        A new helper did not open the frame the Hub may hold, and a refresh sent
        anywhere else would move it, bringing a docked frame back on screen.

        Raises:
            OSError: The Hub is unreachable or refused the query.
        """
        scenes = await self._clients.client().scene.ls()
        if isinstance(scenes, OpError):
            raise OSError(f"{self._scene} frame not read: {scenes.reason}")
        for scene in scenes.scenes:
            if scene.local_id == self._scene:
                self._frame_id = scene.frame_id.rpartition(ID_SEPARATOR)[2]
                return True
        return False
