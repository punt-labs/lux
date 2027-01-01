"""Wire codec for the scene-replacement message — the sibling of ``scene.py``."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Literal, cast

from pydantic import ValidationError

from punt_lux.wire.model.elements._util import strip_none
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.frame_provenance import FrameProvenance
from punt_lux.wire.model.messages.scene_element_codec import SceneElementCodec
from punt_lux.wire.model.terminal_origin import TerminalOrigin

if TYPE_CHECKING:
    from punt_lux.wire.model.frame_ending import EndAction
    from punt_lux.wire.model.messages.scene import SceneMessage

__all__ = ["SceneCodec"]

logger = logging.getLogger(__name__)

_ELEMENTS = SceneElementCodec()
_END_ACTIONS: tuple[EndAction, ...] = ("hub_remove", "owner", "none")


class SceneCodec:
    """Encode/decode a ``SceneMessage`` to/from its wire dict, validating fields.

    Element transport is delegated to :class:`SceneElementCodec`; this codec
    owns only the scene/frame field mapping and its validation.
    """

    @staticmethod
    def encode(msg: SceneMessage) -> dict[str, Any]:
        """Serialize the scene and frame; every element crosses as per-kind JSON.

        The Hub-side handlers stay on the Hub: ``remote_handlers`` carries only
        how many each interactive bucket holds, so the Display can wrap the same
        buckets for remote dispatch (DES-111).
        """
        return strip_none(
            {
                "type": msg.type,
                "id": msg.id,
                "layout": msg.layout,
                "title": msg.title,
                "elements": _ELEMENTS.encode_all(msg.elements),
                "remote_handlers": _ELEMENTS.encode_handlers(msg.elements) or None,
                "frame_id": msg.frame_id,
                "frame_title": msg.frame_title,
                "frame_size": list(msg.frame_size) if msg.frame_size else None,
                "frame_flags": msg.frame_flags,
                "frame_layout": msg.frame_layout,
                "frame_end_action": msg.frame_end_action,
                "frame_generation": msg.frame_generation.model_dump(),
                "frame_owner_facts": (
                    [[label, value] for label, value in msg.frame_owner_facts]
                    if msg.frame_owner_facts is not None
                    else None
                ),
                "frame_scope_label": msg.frame_scope_label,
                "frame_origin": msg.frame_origin.session or None,
                "frame_room": msg.frame_room,
                "launch_seat": msg.launch_seat or None,
                "frame_provenance": msg.frame_provenance.model_dump()
                if msg.frame_provenance
                else None,
                "worth_a_look": msg.worth_a_look or None,
            }
        )

    @classmethod
    def decode(cls, d: dict[str, Any]) -> SceneMessage:
        """Rebuild a scene from its wire dict, validating every field."""
        from punt_lux.wire.model.messages.scene import SceneMessage

        layout = d.get("layout", "single")
        if layout not in ("single", "rows", "columns", "grid"):
            raise ValueError(f"layout must be single/rows/columns/grid, got {layout!r}")
        return SceneMessage(
            id=cls._require_str(d, "id"),
            elements=_ELEMENTS.decode_all(d.get("elements"), d.get("remote_handlers")),
            frame_id=cls._require_str(d, "frame_id"),
            layout=layout,
            title=d.get("title"),
            frame_title=d.get("frame_title"),
            frame_size=cls._parse_frame_size(d.get("frame_size")),
            frame_flags=cls._parse_frame_flags(d.get("frame_flags")),
            frame_layout=cls._parse_frame_layout(d.get("frame_layout")),
            frame_end_action=cls._parse_end_action(d.get("frame_end_action")),
            frame_generation=cls._parse_generation(d.get("frame_generation")),
            frame_owner_facts=cls._parse_owner_facts(d.get("frame_owner_facts")),
            frame_scope_label=cls._parse_scope_label(d.get("frame_scope_label")),
            frame_origin=TerminalOrigin.parse(d.get("frame_origin")),
            launch_seat=d.get("launch_seat") is True,
            frame_room=cls._room(d.get("frame_room")),
            frame_provenance=FrameProvenance.model_validate(d["frame_provenance"])
            if d.get("frame_provenance") is not None
            else None,
            worth_a_look=d.get("worth_a_look") is True,
        )

    @staticmethod
    def _room(raw: object) -> str | None:
        if raw is None or isinstance(raw, str):
            return raw
        raise ValueError("frame_room must be a Room id or empty")

    @staticmethod
    def _require_str(d: dict[str, Any], field: str) -> str:
        if not isinstance(value := d.get(field), str):
            raise ValueError(f"scene field {field!r} must be a str, got {value!r}")
        return value

    @staticmethod
    def _parse_frame_size(raw: object) -> tuple[int, int] | None:
        if not raw:
            return None
        try:
            a, b = cast("tuple[int, int]", raw)
            return (int(a), int(b))
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _parse_frame_flags(raw: object) -> dict[str, bool] | None:
        return cast("dict[str, bool]", raw) if isinstance(raw, dict) else None

    @staticmethod
    def _parse_frame_layout(raw: object) -> Literal["tab", "stack"] | None:
        return raw if raw in ("tab", "stack") else None

    @staticmethod
    def _parse_end_action(raw: object) -> EndAction:
        """Return the frame's close-button action; absent means ``hub_remove``.

        A value outside the closed set decodes to ``none``: raising would drop
        the whole Hub connection, and offering no close button is the safe
        direction.
        """
        if raw is None:
            return "hub_remove"
        for action in _END_ACTIONS:
            if raw == action:
                return action
        logger.warning(
            "frame_end_action %r is not hub_remove/owner/none; no close button offered",
            raw,
        )
        return "none"

    @staticmethod
    def _parse_generation(raw: object) -> FrameGeneration:
        """Return the frame's generation; absent or malformed decodes to never shown.

        A generation no Hub holds is refused by the close button's Hub, and raising
        here would drop the whole Hub connection.
        """
        try:
            return FrameGeneration.from_wire(raw)
        except ValidationError:
            logger.warning(
                "frame_generation %r is absent or malformed; close is refused", raw
            )
            return FrameGeneration.never_shown()

    @staticmethod
    def _parse_owner_facts(raw: object) -> tuple[tuple[str, str], ...] | None:
        """Return the owning connection's rows, or ``None`` on absence/malformed.

        Absent and malformed both decode to ``None``. A non-None list the Hub
        serialized whose entries are not two-string rows signals protocol skew:
        the whole field degrades to ``None`` and is logged, never partly kept.
        """
        if not isinstance(raw, list):
            return None
        rows: list[tuple[str, str]] = []
        for entry in cast("list[object]", raw):
            match entry:
                case [str(first), str(second)]:
                    rows.append((first, second))
                case _:
                    logger.warning("frame_owner_facts contained a malformed entry")
                    return None
        return tuple(rows)

    @staticmethod
    def _parse_scope_label(raw: object) -> str | None:
        """Return the owner's scope label, or ``None`` if absent or malformed.

        A present value that is not a non-empty string is protocol skew: it
        is logged and the title stays plain rather than showing a corrupt rung.
        """
        if isinstance(raw, str) and raw:
            return raw
        if raw is not None:
            logger.warning("frame_scope_label must be a non-empty str")
        return None
