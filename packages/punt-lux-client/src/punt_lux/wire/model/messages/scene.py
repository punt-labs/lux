"""Scene-replacement message — the full-scene replace.

Its wire mapping and validation live in the sibling
:class:`~punt_lux.wire.model.messages.scene_codec.SceneCodec`, to which ``to_dict`` /
``from_dict`` delegate.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, Self, cast

from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.messages.scene_codec import SceneCodec
from punt_lux.wire.model.terminal_origin import TerminalOrigin

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.element_union import Element
    from punt_lux.wire.model.frame_ending import EndAction
    from punt_lux.wire.model.frame_provenance import FrameProvenance

__all__ = [
    "SceneMessage",
]

_Register = Callable[
    [str, type, Callable[..., dict[str, Any]], Callable[[dict[str, Any]], Any]],
    None,
]


@dataclass(frozen=True, slots=True)
class SceneMessage:
    """Replace the entire display contents, framing the scene it carries."""

    id: str
    elements: list[Element]
    frame_id: str  # required — no scene crosses the wire unframed (Hub self-frames)
    type: Literal["scene"] = "scene"
    layout: Literal["single", "rows", "columns", "grid"] = "single"
    title: str | None = None
    frame_title: str | None = None
    frame_size: tuple[int, int] | None = None
    frame_flags: dict[str, bool] | None = None
    frame_layout: Literal["tab", "stack"] | None = None
    frame_end_action: EndAction = "hub_remove"
    # Absent = no change / owner unknown -- the display keeps its last cached
    # snapshot rather than blanking it (the departure guarantee, PY-TS-14).
    frame_owner_facts: tuple[tuple[str, str], ...] | None = None
    # The Hub's roster name of the frame's canonical owner ("lux", "lux (2)"),
    # shown as the title's connection rung. Absent = the Hub has no name for
    # the owner right now; the display keeps the last one (PY-TS-14).
    frame_scope_label: str | None = None
    # The showing of the frame this scene belongs to; the close button carries it
    # back so the Hub ends only that showing (DES-109).
    frame_generation: FrameGeneration = field(
        default_factory=FrameGeneration.never_shown
    )
    # The terminal the request that made the frame was sent from; the Display
    # opens a new frame in that terminal's Room.
    frame_origin: TerminalOrigin = field(default_factory=TerminalOrigin.none)
    # The show asks the person to look at its frame.
    worth_a_look: bool = False
    # Absent for an independent launch. Empty means the origin had no Room.
    frame_room: str | None = None
    launch_seat: bool = False
    frame_provenance: FrameProvenance | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize to the wire dict (delegates to :class:`SceneCodec`)."""
        return SceneCodec.encode(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Self:
        """Rebuild from a wire dict (delegates to :class:`SceneCodec`)."""
        return cast("Self", SceneCodec.decode(d))

    @staticmethod
    def register_codecs(register: _Register) -> None:
        """Register the scene codec into a MessageRegistry."""
        register("scene", SceneMessage, SceneMessage.to_dict, SceneMessage.from_dict)
