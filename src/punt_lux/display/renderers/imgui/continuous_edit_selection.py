# pyright: reportUnknownMemberType=false
"""The shared continuous-edit arbiter — the honour-or-defer decision, imgui-free.

A non-atomic mutable widget (``input_text``, ``slider``, ``input_number``,
``color_picker``) carries one Hub-authoritative ``value``, but while the user
edits, the *local buffer* — not the Hub value — is authoritative. This arbiter
encodes the controlled-input-over-latency rule (how form libraries handle a slow
round trip) so the honour-vs-keep-editing decision is testable without ImGui.

Idle: the rendered value is ``elem.value`` each frame, so an agent-driven
change appears next frame (checkbox-style). Editing: the buffer is
authoritative and a Hub-driven ``value`` is ignored, so two edits in flight
before a round trip returns cannot clobber the live edit. Deferring begins only
on the first genuine edit ``observe`` sees, not on mere focus, so an echo
arriving mid-focus still reaches an unedited widget. Exactly one
``ValueChanged`` fires on commit (blur, Enter, or release), never per frame.

The Hub and Display are separate processes, so a committed value returns as
``elem.value`` only after an echo-latency window. Through that window
``resolve`` honours the committed value locally — the optimistic echo — so a
re-focus or edit in it builds on it; see ``resolve`` for the rule and limits.

The four slots (buffer, editing, the in-flight commit queue, and the Hub value
the window expects) and the whole
honour/defer/commit/echo control flow are carrier-agnostic: they use only the
untyped ``WidgetState`` accessors and Python ``==``. The two carrier-typed
touches — the buffer read (with its per-type miss policy) and the committed
coercion — are delegated to an injected ``ValueAccessor[T]``. The general,
data-independent model is ``docs/specs/commit_on_idle_reconciliation.tex``
(ProB-verified).
"""

from __future__ import annotations

import logging
from typing import Protocol, Self, cast, final, runtime_checkable

from punt_lux.display.renderers.imgui.commit_queue import CommitMemento, CommitQueue
from punt_lux.display.replica.widget_state import WidgetState

__all__ = ["ContinuousEditArbiter", "ValueAccessor"]

logger = logging.getLogger(__name__)


@runtime_checkable
class ValueAccessor[T](Protocol):
    """The two carrier-typed touches a ContinuousEditArbiter delegates.

    Everything else in the arbiter — the four state slots, the honour/defer/
    commit/echo control flow, value-equality reconciliation — is carrier-
    agnostic. Only the buffer read (with its per-type miss policy) and the
    committed-value coercion carry the type.
    """

    def read(self, state: WidgetState, key: str, hub_value: T) -> T:
        """Return the live buffer this frame; the miss policy is per-type.

        ``input_text`` returns ``""`` on a miss (a real cleared-field state,
        ignoring ``hub_value``); ``slider`` and ``color_picker`` fall back to
        ``hub_value``.
        """
        ...

    def coerce(self, stored: object) -> T:
        """Coerce a stored committed value to the carrier type for return."""
        ...


@final
class ContinuousEditArbiter[T]:
    """Resolve a non-atomic mutable widget's value under the commit-echo rule."""

    _state: WidgetState
    _accessor: ValueAccessor[T]
    _element_id: str
    _buffer_key: str
    _editing_key: str
    _commit_keys: tuple[str, str, str, str, str]
    __slots__ = tuple(__annotations__)

    def __new__(
        cls, state: WidgetState, element_id: str, accessor: ValueAccessor[T]
    ) -> Self:
        self = super().__new__(cls)
        self._state = state
        self._accessor = accessor
        self._element_id = element_id
        ws = WidgetState
        self._buffer_key = f"{element_id}{ws.CONTINUOUS_EDIT_BUFFER_SUFFIX}"
        self._editing_key = f"{element_id}{ws.CONTINUOUS_EDIT_EDITING_SUFFIX}"
        # The queue's memento, one slot per part: commits, expected Hub value, idle,
        # dropped, warned.
        self._commit_keys = (
            f"{element_id}{ws.CONTINUOUS_EDIT_COMMITTED_SUFFIX}",
            f"{element_id}{ws.CONTINUOUS_EDIT_COMMIT_HUB_SUFFIX}",
            f"{element_id}{ws.CONTINUOUS_EDIT_IDLE_SUFFIX}",
            f"{element_id}{ws.CONTINUOUS_EDIT_DROPPED_SUFFIX}",
            f"{element_id}{ws.CONTINUOUS_EDIT_WARNED_SUFFIX}",
        )
        return self

    def resolve(self, hub_value: T) -> T:
        """Return the value ImGui renders this frame.

        While editing, the buffer wins (protecting the live edit). Otherwise the
        field keeps the commits whose echoes have not landed, oldest first. A Hub
        value that has moved to one of them is that commit's echo: it retires the
        commit and every older one. A Hub value equal to the expected one has not
        moved and retires nothing, even if the same value is queued later. While
        any remain, honour the last — the optimistic echo through the latency
        window — and when none remain the field has settled: forget the record and
        honour the Hub. The Hub value at the last retirement (or at the first
        commit) is still the expected value until the next echo; any other value
        is an agent override, which ends the window.

        A window can also drain. When the Hub stands unmoved on the expected
        value, each frame counts as idle, and after ``DRAIN_FRAMES`` of them the
        record is forgotten, because nothing distinguishes an unseen echo (the Hub
        already held the committed value) from one that will never come: a commit
        the Hub dropped, or an agent push taken for an echo. A commit or a
        retirement restarts the count.

        Reconciliation is by value equality alone — a commit carries no echo
        token or version. Value equality assumes ``x == x`` is reflexive; a
        ``NaN`` carrier would never match its own commit, so it would take the
        forget branch and snap to the raw Hub. Each element's ``validate`` keeps
        the carrier finite (the slider by a ``math.isfinite`` guard, the color by
        the hex encoding, the text trivially), so the window closes as intended.

        One limit follows, needing timing inside the drain bound (DRAIN_FRAMES
        frames: 1 s at 60 Hz, 2 s at the 30 fps idle rate; far above a local echo
        round-trip): equal values cannot be told apart, so
        an agent driving the Hub to a value still queued, within the bound, is
        taken for that commit's echo. Once the window has drained a push is always
        shown.
        """
        if self._editing:
            return self._accessor.read(self._state, self._buffer_key, hub_value)
        queue = self._queue(hub_value)
        if queue.accepts(hub_value):
            queue = queue.after_frame(hub_value)
            if queue.is_open:
                self._store(queue)
                return self._accessor.coerce(queue.last)
        self._close_window(queue, hub_value)
        return hub_value

    def observe(self, *, edited: bool, value: T) -> None:
        """Record ``value`` as the buffer and begin deferring — but only on a real edit.

        A genuine edit (or a widget already editing) is authoritative over its
        buffer; a focused-but-not-yet-edited frame is left honouring so an echo
        can still reach it.
        """
        if edited or self._editing:
            self._state.set(self._editing_key, value=True)
            self._state.set(self._buffer_key, value)

    def commit(self, value: T, hub_value: T) -> None:
        """Queue ``value`` as in flight, after the commits already awaiting echoes.

        ``hub_value`` is the Hub value now. When the window is still open it is
        the echo of a queued commit, or the value the window began on; echoes that
        landed while the user was editing retire their commits here. Otherwise
        this opens a fresh window. The editing flag is left for ``release`` to
        clear.
        """
        queue = self._queue(hub_value)
        if queue.accepts(hub_value):
            queue = queue.retire(hub_value)
        else:
            self._close_window(queue, hub_value)
            queue = CommitQueue((), hub_value)
        appended = queue.appended(value)
        if (unechoed := queue.drop_notice_for(appended)) is not None:
            logger.warning(
                "commit queue full for %s: %d commits not echoed, replacing the newest",
                self._element_id,
                unechoed,
            )
        self._store(appended)

    def release(self) -> None:
        """Mark the widget idle and drop the buffer, keeping the commit-echo record.

        The committed value stays honoured until ``resolve`` sees the Hub value
        move past the commit-time value; only then is it forgotten.
        """
        self._state.set(self._editing_key, value=False)
        self._state.discard(self._buffer_key)

    @property
    def _editing(self) -> bool:
        """Return whether the widget was being edited as of the last frame."""
        return self._state.get_bool(self._editing_key, default=False)

    def _queue(self, hub_value: T) -> CommitQueue[T]:
        """Restore the in-flight queue; an empty one expects the current Hub value."""
        defaults = ((), hub_value, 0, 0, False)
        parts = (
            self._state.get(k, d)
            for k, d in zip(self._commit_keys, defaults, strict=True)
        )
        memento = cast("CommitMemento[T]", tuple(parts))
        return CommitQueue[T].restored(memento)

    def _store(self, queue: CommitQueue[T]) -> None:
        """Persist the queue's memento, one slot per part."""
        for key, part in zip(self._commit_keys, queue.memento(), strict=True):
            self._state.set(key, part)

    def _close_window(self, queue: CommitQueue[T], hub_value: T) -> None:
        """Close the commit window: log what it loses, then drop the queue."""
        loss = queue.drain_notice() or queue.override_notice(hub_value)
        if loss is not None:
            logger.warning("%s", loss.describe(self._element_id))
        for key in self._commit_keys:
            self._state.discard(key)
