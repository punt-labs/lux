"""Validate the terminal menu's two text notices and their showing lifetimes."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

from punt_lux.hub.show_answered_error import ExpiredLaunchError
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations.render import FrameFlags, FrameSpec, RenderRequest

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.element import Element
    from punt_lux.wire.model.scope import Scope


@dataclass(frozen=True, slots=True)
class _NoticeFormat:
    """The scene's name, permitted headings and numbered plain text lines."""

    scene: str
    titles: tuple[str, ...]

    def scene_id(self, owner: ConnectionId) -> SceneId:
        return SceneId(ConnectionScopedId.compose(owner, self.scene))

    def names(self, frame: str) -> bool:
        return bool(re.fullmatch(rf"{self.scene}\.[0-9a-f]{{8}}", frame))

    def holds(self, roots: Sequence[Element]) -> bool:
        """Recognize the decoded lines when listing or updating the notice."""
        return self._valid_count(len(roots)) and all(
            isinstance(root, TextElement) and root.id == f"line{i}"
            for i, root in enumerate(roots)
        )

    def _valid_count(self, count: int) -> bool:
        return count > 0 and (self == _PROBLEMS or count <= 2)

    def matches(self, request: RenderRequest) -> bool:
        if request.title not in self.titles or not self.names(request.frame_key()):
            return False
        if not self._lines(request.elements):
            return False
        return request == RenderRequest(
            scene_id=self.scene,
            title=request.title,
            elements=request.elements,
            frame=FrameSpec(
                frame_id=request.frame_key(),
                lifetime="owned",
                flags=FrameFlags(floating=True),
                request_id=request.show_request(),
                push=request.push_number(),
            ),
        )

    def _lines(self, lines: list[dict[str, object]]) -> bool:
        if not self._valid_count(len(lines)):
            return False
        for index, line in enumerate(lines):
            content = line.get("content")
            if not isinstance(content, str) or line != {
                "kind": "text",
                "id": f"line{index}",
                "content": content,
            }:
                return False
        return True


_PROBLEMS = _NoticeFormat("terminals-problems", ("terminals.toml",))
_REFUSAL = _NoticeFormat(
    "terminals-refused", ("Terminal not started", "Terminal may not have started")
)
_FORMATS = {notice.scene: notice for notice in (_PROBLEMS, _REFUSAL)}


@final
@dataclass(frozen=True, slots=True)
class TerminalNotice:
    """Authorize a menu answer or a refresh under the authenticated store lock."""

    store: HubDisplay
    scope: Scope

    def owns(self, key: ConnectionScopedId) -> bool:
        """Recognize a single notice scene in this helper's floating frame."""
        if key.connection_id != self.scope.connection_id:
            return False
        notice = _FORMATS.get(key.local_id.partition(".")[0])
        if not notice or not notice.names(key.local_id):
            return False
        sid = notice.scene_id(key.connection_id)
        if self.store.frames.scenes_in_frame(str(key)) != [sid]:
            return False
        return notice.holds(self.store.scene_roots(sid))

    def owner_for(self, request: RenderRequest) -> Scope | None:
        """Keep the click for the first show. A push cannot start a showing."""
        notice = _FORMATS.get(request.scene_id)
        if not notice or not notice.matches(request):
            return None
        owner = self.scope.connection_id
        sid = notice.scene_id(owner)
        if self.store.quarantine_record(sid) is not None:
            return None
        frame = ConnectionScopedId(owner, request.frame_key())
        if self.store.frames.generation_of(str(frame)).serial:
            return self._refresh(notice, frame)
        if request.push_number() is not None:
            return None
        if not self.store.scene_roots(sid):
            return self.scope
        return self._replace(request, sid)

    def _refresh(
        self, notice: _NoticeFormat, frame: ConnectionScopedId
    ) -> Scope | None:
        """Only the configuration watcher updates a live notice in place."""
        if self.scope.launch or notice != _PROBLEMS or not self.owns(frame):
            return None
        return self.scope

    def _replace(self, request: RenderRequest, sid: SceneId) -> Scope | None:
        """Redeem a second click for its fresh frame before moving the notice."""
        current = self.store.frames.presentation_for(sid).frame_id
        try:
            if not self.owns(ConnectionScopedId.from_composed(current)):
                return None
        except ValueError:
            return None
        if not self.scope.launch:
            return self.scope
        # The generic click check pins an existing scene to its old frame.
        # Check the empty window independently of the validated scene it replaces.
        target = request.presentation().scoped(self.scope.connection_id)
        try:
            placed = self.store.launches.place(
                self.scope, SceneId(target.frame_id), target
            )
        except ExpiredLaunchError:
            return None
        if not placed.initial_room:
            return None
        return self.scope.from_click("").for_provider(placed.initial_room)
