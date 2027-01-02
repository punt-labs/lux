"""SceneInstaller — validate a built element tree, install it, mark it for resend.

The one install: every scene reaches ``HubDisplay`` through here, whether a
client submitted it over the wire or the Hub constructed it itself (target.md —
the Hub decodes *or constructs* UI). It runs the submission gate first, so a
tree with any invalid element is refused whole and nothing partial is installed.

Installing registers nobody: the owner is attribution, not contact, so an install
never recreates a session its client's departure removed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.frame_ending_conflict import FrameEndingConflictError
from punt_lux.hub.frame_gone_error import FrameGoneError
from punt_lux.hub.hub_display import ShowSequence
from punt_lux.hub.push_required_error import PushRequiredError
from punt_lux.hub.show_answered_error import ExpiredLaunchError, ShowAnsweredError
from punt_lux.hub.write_refusals import NestingExceededError
from punt_lux.operations.composition_boundary import CompositionBoundary
from punt_lux.wire.model.submission_gate import SubmissionGate
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.scene_results import SceneShown

if TYPE_CHECKING:
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.operations.ports import DirtyMarker
    from punt_lux.operations.scene_submission import SceneSubmission
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.scope import Scope

__all__ = ["SceneInstaller"]

_FRAME_GONE = OpError(
    code="not_found",
    reason="the frame holds no content: it was ended or the Hub restarted; show it "
    "again instead of pushing",
)
_PUSH_REQUIRED = OpError(
    code="push_required",
    reason="frame_lifetime 'owned' needs an owner that can be told the frame ended: "
    "a session with an inbox (call topic_subscribe or menu_set first), or a "
    "connection holding luxd's /ws listen leg, such as an applet or a client built "
    "with LuxClient.listener; otherwise use frame_lifetime 'detached'",
)


@final
class SceneInstaller:
    """Install validated element trees into the store on an owner's behalf."""

    _display: HubDisplay
    _replicator: DirtyMarker
    __slots__ = ("_display", "_replicator")

    def __new__(cls, display: HubDisplay, replicator: DirtyMarker) -> Self:
        self = super().__new__(cls)
        self._display = display
        self._replicator = replicator
        return self

    def install(
        self, submission: SceneSubmission, *, owner: Scope
    ) -> SceneShown | OpError:
        """Install ``submission`` as ``owner``'s scene, or return why it was refused.

        The install and the dirty mark are one step. The store key is never the
        raw id the caller submitted: ``.scoped(owner)`` composes scene and frame
        ids against ``owner`` here, so two owners' identical raw ids can never
        alias one store key. The result still reports the caller's own raw name.
        """
        rejection = SubmissionGate().first_rejection(
            submission.scene_id, submission.elements
        )
        if rejection is not None:
            return OpError(code="rejected", reason=rejection)
        scoped = CompositionBoundary.compose_or_reject(
            lambda: submission.scoped(owner.connection_id)
        )
        if isinstance(scoped, OpError):
            return scoped
        left = self._display.frames.presentation_for(scoped.scene_id).frame_id
        placed = self._place(owner, scoped)
        if isinstance(placed, OpError):
            return placed
        generation = placed
        self._replicator.mark_dirty(scoped.scene_id)
        self._resend_survivors(left, scoped.presentation.frame_id)
        return SceneShown(scene_id=submission.name, frame_generation=generation)

    def _place(
        self, owner: Scope, scoped: SceneSubmission
    ) -> FrameGeneration | OpError:
        """Show ``scoped`` into the store, or return the refusal the store gave."""
        try:
            return self._display.show_scene(
                owner,
                scoped.scene_id,
                scoped.elements,
                scoped.presentation,
                ttl_seconds=scoped.ttl_seconds,
                sequence=ShowSequence(scoped.request, scoped.push),
            )
        except (
            ExpiredLaunchError,
            NestingExceededError,
            FrameEndingConflictError,
            ShowAnsweredError,
        ) as exc:  # the store refused it whole: nothing dropped
            return OpError(code="rejected", reason=exc.reason)
        except PushRequiredError:
            return _PUSH_REQUIRED
        except FrameGoneError:
            return _FRAME_GONE

    def _resend_survivors(self, left: str, entered: str) -> None:
        """Resend what a move out of ``left`` leaves, for the new canonical owner."""
        survivors = (
            self._display.frames.scenes_in_frame(left) if left != entered else ()
        )
        for survivor in survivors:
            self._replicator.mark_dirty(survivor)
