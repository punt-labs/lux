"""Limit terminal maintenance to session windows and menu notices."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from punt_lux.operations.terminal_notice import TerminalNotice
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.render import FrameSpec, RenderRequest

if TYPE_CHECKING:
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.wire.model.scope import Scope


@final
@dataclass(frozen=True, slots=True)
class TerminalWindows:
    """Check names, content and showing lifetime under the store lock."""

    store: HubDisplay
    scope: Scope

    def owns(self, frame: str) -> bool:
        """List only single-scene windows in the helper's namespace."""
        try:
            key = ConnectionScopedId.from_composed(frame)
        except ValueError:
            return False
        if key.connection_id != self.scope.connection_id:
            return False
        if key.local_id.startswith("terminal-"):
            return self._owns_session(key)
        return TerminalNotice(self.store, self.scope).owns(key)

    def _owns_session(self, key: ConnectionScopedId) -> bool:
        frame = str(key)
        roots = self.store.scene_roots(SceneId(frame))
        return (
            len(roots) == 1
            and isinstance(roots[0], TerminalElement)
            and key.local_id == f"terminal-{roots[0].session}"
            and self.store.frames.scenes_in_frame(frame) == [frame]
        )

    def admit(self, request: RenderRequest) -> Scope | OpError:
        """Keep the click for installation and deny every other kind of show."""
        if any((self.scope.origin, self.scope.files_session, self.scope.provider_room)):
            return self.refused()
        if request.scene_id.startswith("terminal-"):
            return self.scope if self._session(request) else self.refused()
        notices = TerminalNotice(self.store, self.scope)
        return notices.owner_for(request) or self.refused()

    def _session(self, request: RenderRequest) -> bool:
        """Allow a first show or title refresh; a closed id cannot be reused."""
        match = re.fullmatch(
            r"terminal-(t[0-9a-f]{1,16}\.[1-9][0-9]{0,18})", request.scene_id
        )
        if not match:
            return False
        canonical = RenderRequest(
            scene_id=request.scene_id,
            title=request.title,
            elements=[
                {"kind": "terminal", "id": "shell", "height": 0, "session": match[1]}
            ],
            frame=FrameSpec(
                lifetime="owned",
                end_action="owner",
                request_id=request.show_request(),
                push=request.push_number(),
            ),
        )
        if request != canonical:
            return False
        frame = ConnectionScopedId.compose(self.scope.connection_id, request.scene_id)
        if self.store.frames.generation_of(frame).serial == 0:
            return True
        return self.owns(frame) and self.store.quarantine_record(SceneId(frame)) is None

    @staticmethod
    def refused() -> OpError:
        """Return a uniform refusal without exposing the target's existence."""
        return OpError(code="rejected", reason="Terminal maintenance unavailable")
