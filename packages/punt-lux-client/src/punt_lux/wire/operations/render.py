"""The render request and the frame presentation it carries."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_serializer,
    model_validator,
)

from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.frame_ending import (
    EndAction,
    EndingPairingError,
    FrameEnding,
    FrameLifetime,
)
from punt_lux.wire.model.owner_counts import PushNumber, ShowRequestId
from punt_lux.wire.model.scene_presentation import SceneLayout, ScenePresentation
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from collections.abc import Mapping

    from pydantic import SerializerFunctionWrapHandler

__all__ = ["FrameFlags", "FrameSpec", "RenderRequest"]


class FrameFlags(BaseModel):
    """ImGui window flags a scene's frame may carry; unknown keys are ignored.

    ``extra="ignore"`` mirrors the legacy path, which silently dropped unknown flags.
    """

    model_config = ConfigDict(frozen=True, extra="ignore")

    no_resize: bool = False
    no_collapse: bool = False
    auto_resize: bool = False
    no_title_bar: bool = False
    no_background: bool = False
    no_scrollbar: bool = False
    # Not an ImGui flag: the Display reads it once, on the frame's arrival, to
    # float the frame instead of tiling it (DES-130).
    floating: bool = False

    @model_serializer(mode="wrap")
    def _only_declared(self, dump: SerializerFunctionWrapHandler) -> dict[str, bool]:
        """Dump the flags the sender set, so the rest keep the Display's defaults."""
        flags: dict[str, bool] = dump(self)
        return {name: flags[name] for name in flags if name in self.model_fields_set}


class FrameSpec(BaseModel):
    """Where and how a scene is shown into its frame; every field defaults."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    frame_id: str | None = None  # None defaults to the scene id
    frame_title: str | None = None  # None defaults to the title, then the scene id
    size: tuple[int, int] | None = None  # None lets the display choose
    flags: FrameFlags | None = None  # None means no window flags
    layout: Literal["tab", "stack"] | None = None  # None uses the display default
    # None is the "permanent" state (PY-TS-14): the frame never expires unless a
    # re-show arms a TTL. A set value must be positive; zero/negative is rejected.
    ttl_seconds: float | None = Field(default=None, gt=0)
    lifetime: FrameLifetime = "detached"
    end_action: EndAction = "hub_remove"
    # Absent for a caller that never asks what became of its show; a set id is
    # recorded by the Hub so the owner can read the final outcome.
    request_id: ShowRequestId | None = None
    # Absent for a show and for a caller that numbers nothing; a push carries its
    # number so the Hub applies only the newer of two that cross.
    push: PushNumber | None = None

    @model_validator(mode="after")
    def _paired(self) -> Self:
        """Refuse an ending the pairing rule forbids, at the request boundary."""
        self.ending()
        return self

    def ending(self) -> FrameEnding:
        """Return the declared lifetime and close-button action as one value."""
        return FrameEnding(lifetime=self.lifetime, end_action=self.end_action)

    def frame_id_for(self, scene_id: str) -> str:
        """Return the frame id this spec names, or the scene's own id by default."""
        return self.frame_id if self.frame_id is not None else scene_id

    def require_served(self, *, served: bool) -> None:
        """Refuse an ``owner``-ended frame when the client has no end handler.

        Such a frame's close button could never work and its owed ends would pile
        up, so the show is refused before it is sent.

        Raises:
            ProgrammerError: the end action is ``owner`` and ``served`` is False.
        """
        if self.end_action == "owner" and not served:
            msg = (
                "frame_end_action 'owner' needs a client with an end handler: pass "
                "ends=EndServer(handler) to LuxClient.listener before showing it"
            )
            raise ProgrammerError(msg)

    @classmethod
    def declaring(
        cls, frame_id: str | None, frame_title: str | None, ending: FrameEnding
    ) -> Self:
        """Return the frame spec a convenience request names, with its ending."""
        return cls(
            frame_id=frame_id,
            frame_title=frame_title,
            lifetime=ending.lifetime,
            end_action=ending.end_action,
        )


class RenderRequest(BaseModel):
    """Specify the scene ID, element tree, and frame to install."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    scene_id: str
    # Wire element trees. dict-shaped because element kinds are open and each
    # self-validates via the element codec and the submission gate inside the
    # operation (PY-TS-14 wire boundary).
    elements: list[dict[str, object]]
    title: str | None = None  # None shows the scene id as the frame title
    layout: SceneLayout = "single"
    frame: FrameSpec | None = None  # None synthesizes a default frame at render
    # Puts a dot by the frame until the person looks; never raises or focuses it.
    worth_a_look: bool = False
    # A relayed Files show must spend its Hub-issued, one-use authorization.
    files_permit: str | None = Field(
        default=None,
        repr=False,
        min_length=32,
        max_length=32,
        exclude_if=lambda value: value is None,
    )

    @classmethod
    def parse(cls, raw: Mapping[str, object]) -> RenderRequest | OpError:
        """Validate raw arguments, or return an ``OpError`` instead of raising."""
        try:
            return cls.model_validate(raw)
        except ValidationError as exc:
            return OpError(code="invalid_request", reason=cls._reason_for(exc))

    @staticmethod
    def _reason_for(exc: ValidationError) -> str:
        """Render the first validation failure as its bare legacy message."""
        err = exc.errors()[0]
        loc = err["loc"]
        value = err.get("input")
        if loc == ("layout",):
            return f"layout must be single/rows/columns/grid, got {value!r}"
        if loc == ("frame", "layout"):
            return f"frame_layout must be 'tab' or 'stack', got {value!r}"
        if loc[:2] == ("frame", "size"):
            return "frame_size must be [width, height]"
        if loc == ("frame", "ttl_seconds"):
            return f"frame_ttl_seconds must be a positive number, got {value!r}"
        pairing = err.get("ctx", {}).get("error")
        if isinstance(pairing, EndingPairingError):
            return pairing.reason
        return OpError.describe(err)

    def show_request(self) -> ShowRequestId | None:
        """Return the id the owner gave this show, or None when it asked for none."""
        return self.frame.request_id if self.frame is not None else None

    def push_number(self) -> PushNumber | None:
        """Return the number the owner gave this push, or None when it gave none."""
        return self.frame.push if self.frame is not None else None

    def showing(self, request_id: ShowRequestId) -> RenderRequest:
        """Return this request as a show the owner can ask the outcome of."""
        frame = self._resolved_frame().model_copy(update={"request_id": request_id})
        return self.model_copy(update={"frame": frame})

    def pushed(self, number: PushNumber) -> RenderRequest:
        """Return this request numbered as the owner's push ``number``."""
        frame = self._resolved_frame().model_copy(update={"push": number})
        return self.model_copy(update={"frame": frame})

    def frame_key(self) -> str:
        """Return the id of the frame this request shows into, as the owner names it."""
        return self.presentation().frame_id

    def frame_ttl(self) -> float | None:
        """Return the frame's TTL in seconds, or None for a permanent frame (PY-TS-14).

        The Hub arms a deadline only for a positive TTL; a re-show with no TTL
        clears any prior one, so None is the "permanent" contract, not "expire now".
        """
        return self.frame.ttl_seconds if self.frame is not None else None

    def _resolved_frame(self) -> FrameSpec:
        """Return the named frame, or synthesize a default one when none was named.

        Where "every scene is framed" is guaranteed: an unnamed frame becomes a
        default ``FrameSpec`` whose ``frame_id`` resolves to the scene id below.
        """
        return self.frame if self.frame is not None else FrameSpec()

    def presentation(self) -> ScenePresentation:
        """Build the total presentation this scene renders into, framed by default."""
        frame = self._resolved_frame()
        return ScenePresentation(
            frame_id=frame.frame_id if frame.frame_id is not None else self.scene_id,
            title=self.title,
            layout=self.layout,
            frame_title=(
                frame.frame_title
                if frame.frame_title is not None
                else (self.title or self.scene_id)
            ),
            frame_size=frame.size,
            frame_flags=frame.flags.model_dump() if frame.flags is not None else None,
            frame_layout=frame.layout,
            ending=frame.ending(),
            worth_a_look=self.worth_a_look,
        )
