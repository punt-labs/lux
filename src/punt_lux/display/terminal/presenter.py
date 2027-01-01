"""A terminal paint boundary keeps malformed replicas from aborting the frame."""

from __future__ import annotations

from typing import TYPE_CHECKING

from imgui_bundle import ImVec2, imgui

from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.terminal.remote_sessions import RemoteSessions
from punt_lux.wire.model.path_interaction import PathClicked
from punt_lux.wire.stream.control_fields import ControlError

if TYPE_CHECKING:
    from punt_lux.display.terminal.remote import RemoteSession
    from punt_lux.wire.model.elements.terminal import TerminalElement


class TerminalPresenter:
    @staticmethod
    def paint(elem: TerminalElement) -> str:
        """Paint the element's session; return a path clicked in it, else empty."""
        try:
            session = RemoteSessions.get(elem.session)
            session.mark_shown()  # this frame paints it: keep the loop awake
            links = session.view.links
            links.offer_paths(is_heard=elem.handler_count(PathClicked) > 0)
            TerminalPresenter._render(elem, session)
            return links.take_path()
        except ControlError as error:
            imgui.text_wrapped(f"Terminal unavailable: {error}")
            return ""

    @staticmethod
    def _render(elem: TerminalElement, session: RemoteSession) -> None:
        with TerminalFont.worn():
            session.render_in_child(
                f"##terminal-{elem.id}",
                ImVec2(0, elem.height),
                elem.notice,
            )
