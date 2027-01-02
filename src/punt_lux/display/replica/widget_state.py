"""Per-scene key-value store for interactive widget state across ImGui frames."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, ClassVar, Self

from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.wire_scalar_shape import WireScalar, WireScalarShape


class WidgetState:
    """Key-value store for interactive widget state across ImGui frames."""

    # Per-render-session slots, reset on a re-push. Honoured = the tab/header
    # state last force-selected (echo); pending = the change outstanding. A
    # tree's branch toggles are not among them: ``NodeOpenPending`` ends a hold
    # on the first push after its toggle was sent, read from a marker the push discards.
    HONOURED_SUFFIX: ClassVar[str] = ":active_honoured"
    PENDING_SUFFIX: ClassVar[str] = ":active_pending"
    HEADER_OPEN_PENDING_SUFFIX: ClassVar[str] = ":header_open_pending"
    NODE_OPEN_PENDING_SUFFIX: ClassVar[str] = ":node_open_pending"
    # The branches of a tree whose toggle has left for the Hub since the last
    # push. A push discards it, which is how a hold learns the Hub has answered.
    NODE_OPEN_SENT_SUFFIX: ClassVar[str] = ":node_open_pending_sent"
    # A plot's last painted x and y ranges (``PlotViewport``), kept across a
    # re-push: the viewer's pan and zoom outlive the producer's update.
    PLOT_VIEWPORT_SUFFIX: ClassVar[str] = ":plot_viewport"
    # The axis limits the producer last configured on a plot (``PlotViewport``),
    # kept across a re-push so a changed limit is seen as a change.
    PLOT_CONFIGURED_SUFFIX: ClassVar[str] = ":plot_configured"
    # Set while the scene as it now stands was pushed asking to be looked at.
    LOOK_ASKED_SUFFIX: ClassVar[str] = ":look_asked"
    _SESSION_SUFFIXES: ClassVar[tuple[str, ...]] = (
        HONOURED_SUFFIX,
        PENDING_SUFFIX,
        HEADER_OPEN_PENDING_SUFFIX,
        NODE_OPEN_SENT_SUFFIX,
        LOOK_ASKED_SUFFIX,
    )

    # A continuous-edit widget's commit-echo slots, kept across a re-push.
    # Buffer/editing = the live local edit and its flag; committed/commit-hub
    # = the queue of commits awaiting their echoes (the last is honoured
    # optimistically), the Hub value the window expects until the next echo, and
    # the count of idle frames that drains a window whose echo was invisible, and
    # the count of commits the window replaced at the queue bound, and whether the
    # window already logged an unechoed drop (it logs once).
    CONTINUOUS_EDIT_BUFFER_SUFFIX: ClassVar[str] = ":continuous_edit_buffer"
    CONTINUOUS_EDIT_EDITING_SUFFIX: ClassVar[str] = ":continuous_edit_editing"
    CONTINUOUS_EDIT_COMMITTED_SUFFIX: ClassVar[str] = ":continuous_edit_committed"
    CONTINUOUS_EDIT_COMMIT_HUB_SUFFIX: ClassVar[str] = ":continuous_edit_commit_hub"
    CONTINUOUS_EDIT_IDLE_SUFFIX: ClassVar[str] = ":continuous_edit_idle"
    CONTINUOUS_EDIT_DROPPED_SUFFIX: ClassVar[str] = ":continuous_edit_dropped"
    CONTINUOUS_EDIT_WARNED_SUFFIX: ClassVar[str] = ":continuous_edit_warned"

    # A live input's debounce: the monotonic time of its last uncommitted edit
    # (``LiveCommitDebounce``); present exactly while the buffer is dirty.
    LIVE_COMMIT_EDIT_AT_SUFFIX: ClassVar[str] = ":live_commit_edit_at"

    # A table's row-selection bridge (``TableSelectionArbiter``). Pending =
    # fired, held through the gesture-to-re-push window; honoured = confirmed.
    ROW_SELECTION_PENDING_SUFFIX: ClassVar[str] = ":row_selection_pending"
    ROW_SELECTION_HONOURED_SUFFIX: ClassVar[str] = ":row_selection_honoured"

    # An autofocus input's keyboard-focus slots (``SearchFocusArbiter``).
    # Seen = focused once already; refocus = armed by the enter-commit.
    FOCUS_SEEN_SUFFIX: ClassVar[str] = ":focus_seen"
    FOCUS_REFOCUS_SUFFIX: ClassVar[str] = ":focus_refocus"

    # A split pane's grid/detail divider ratio (``SplitRatioStore``), applied
    # locally with no Hub round-trip on drag.
    SPLIT_RATIO_SUFFIX: ClassVar[str] = ":split_ratio"

    # A log's Display-local view: the filter text, the minimum level shown, and
    # whether the view is pinned to the newest line (``LogFilter``/``LogFollow``).
    # The view cache holds Python objects, so it is never observable.
    LOG_FILTER_SUFFIX: ClassVar[str] = ":log_filter"
    LOG_MIN_LEVEL_SUFFIX: ClassVar[str] = ":log_min_level"
    LOG_STICK_SUFFIX: ClassVar[str] = ":log_stick"
    LOG_VIEW_CACHE_SUFFIX: ClassVar[str] = ":log_view_cache"

    # A picture viewer's zoom and pan (``PictureView``). A Display-local object,
    # kept across a re-push and never observable.
    PICTURE_VIEW_SUFFIX: ClassVar[str] = ":picture_view"
    # A tree's pending scroll to its selection (``TreeFollow``) and its filter box
    # (``TreeFilter``). Display-local objects, kept across a re-push.
    TREE_FOLLOW_SUFFIX: ClassVar[str] = ":tree_follow"
    TREE_FILTER_SUFFIX: ClassVar[str] = ":tree_filter"
    # Where a document was last asked to start (``HeadingArrival``), kept across
    # a re-push so the same request never takes the reader back.
    ARRIVAL_SUFFIX: ClassVar[str] = ":heading_arrival"
    # Whether this scene is stacked with others in its frame; never observable.
    STACKED_SUFFIX: ClassVar[str] = ":stacked"

    # True only for the width of one in-flight click -- excluded from
    # ``observable_snapshot``.
    _GESTURE_SUFFIXES: ClassVar[tuple[str, ...]] = (
        PENDING_SUFFIX,
        HEADER_OPEN_PENDING_SUFFIX,
        NODE_OPEN_PENDING_SUFFIX,
        NODE_OPEN_SENT_SUFFIX,
        CONTINUOUS_EDIT_BUFFER_SUFFIX,
        CONTINUOUS_EDIT_EDITING_SUFFIX,
        LIVE_COMMIT_EDIT_AT_SUFFIX,
        ROW_SELECTION_PENDING_SUFFIX,
        FOCUS_REFOCUS_SUFFIX,  # one-frame transient, armed by the enter-commit
        LOG_VIEW_CACHE_SUFFIX,  # derived Python objects, not a wire scalar
        PICTURE_VIEW_SUFFIX,  # view state, never on the wire (DES-046)
        TREE_FOLLOW_SUFFIX,  # view state, never on the wire
        TREE_FILTER_SUFFIX,  # view state, never on the wire
        STACKED_SUFFIX,  # frame composition, not the user's doing
        ARRIVAL_SUFFIX,  # view state, never on the wire
        LOOK_ASKED_SUFFIX,  # the push's doing, not the user's
    )
    # The commit queue's bookkeeping (pending carriers, expected Hub value, idle
    # count, replaced count, drop-announced flag): durable across a re-push but
    # internal -- a pending colour edit is a tuple of tuples, which is no wire
    # scalar, so it is never exported.
    _COMMIT_QUEUE_SUFFIXES: ClassVar[tuple[str, ...]] = (
        CONTINUOUS_EDIT_COMMITTED_SUFFIX,
        CONTINUOUS_EDIT_COMMIT_HUB_SUFFIX,
        CONTINUOUS_EDIT_IDLE_SUFFIX,
        CONTINUOUS_EDIT_DROPPED_SUFFIX,
        CONTINUOUS_EDIT_WARNED_SUFFIX,
    )
    # Every per-element suffix -- what ``discard_for`` sweeps.
    _ALL_SUFFIXES: ClassVar[tuple[str, ...]] = (
        *_GESTURE_SUFFIXES,
        *_COMMIT_QUEUE_SUFFIXES,
        HONOURED_SUFFIX,
        ROW_SELECTION_HONOURED_SUFFIX,
        FOCUS_SEEN_SUFFIX,
        SPLIT_RATIO_SUFFIX,
        PLOT_VIEWPORT_SUFFIX,
        PLOT_CONFIGURED_SUFFIX,
        LOG_FILTER_SUFFIX,
        LOG_MIN_LEVEL_SUFFIX,
        LOG_STICK_SUFFIX,
    )

    _state: dict[str, Any]
    # Shared by every scene's state: ImGui keeps a table across a scene's
    # replacement, and so does its record.
    _tables: TableStates

    def __new__(cls, tables: TableStates) -> Self:
        self = super().__new__(cls)
        self._state = {}
        self._tables = tables
        return self

    @property
    def table_states(self) -> TableStates:
        """Return the table records shared by every scene's state."""
        return self._tables

    def get(self, element_id: str, default: Any = None) -> Any:
        return self._state.get(element_id, default)

    # The typed reads reject rather than coerce a slot of the wrong type.
    # Text has an empty sentinel; a number/flag take the caller's default.
    def get_str(self, element_id: str) -> str:
        """Return the stored string, or ``""`` when absent or non-str."""
        value = self._state.get(element_id)
        return value if isinstance(value, str) else ""

    def get_float(self, element_id: str, default: float) -> float:
        """Return the stored number as ``float``, or ``default`` — a flag is a miss."""
        value = self._state.get(element_id)
        return (
            float(value)
            if isinstance(value, int | float) and not isinstance(value, bool)
            else default
        )

    def get_bool(self, element_id: str, *, default: bool) -> bool:
        """Return the stored flag, or ``default`` when absent or non-bool."""
        value = self._state.get(element_id)
        return value if isinstance(value, bool) else default

    def set(self, element_id: str, value: Any) -> None:
        self._state[element_id] = value

    def discard(self, element_id: str) -> None:
        """Remove ``element_id`` from the cache; no-op if absent."""
        self._state.pop(element_id, None)

    def discard_for(self, element_id: str) -> None:
        """Discard a removed element's key and every per-element slot beside it."""
        if not element_id:
            return
        for suffix in ("", *self._ALL_SUFFIXES):
            self._state.pop(f"{element_id}{suffix}", None)

    @property
    def is_asked_for_a_look(self) -> bool:
        """Report whether the last push asked for the scene to be looked at."""
        return f"scene{self.LOOK_ASKED_SUFFIX}" in self._state

    def forget_arrivals(self) -> None:
        """Note the ask for a look: each document goes to its heading again."""
        self._state[f"scene{self.LOOK_ASKED_SUFFIX}"] = True
        for key in [k for k in self._state if k.endswith(self.ARRIVAL_SUFFIX)]:
            del self._state[key]

    def reset_session_slots(self) -> None:
        """Discard every per-render-session slot.

        Durable user state survives.
        """
        self._state = {
            key: value
            for key, value in self._state.items()
            if not key.endswith(self._SESSION_SUFFIXES)
        }

    def for_capture(self) -> Self:
        """Copy display values and picture views without sharing mutable caches."""
        captured = type(self)(TableStates())
        captured._state = {
            key: deepcopy(value)
            for key, value in self._state.items()
            if self._is_observable(key)
            or key.endswith((self.PICTURE_VIEW_SUFFIX, self.STACKED_SUFFIX))
        }
        return captured

    def observable_snapshot(self) -> dict[str, WireScalar]:
        """Return steady-state wire values; gesture and commit-queue slots are excluded.

        A slot that is not a wire scalar is dropped and its suffix logged, so one
        malformed slot never fails a reader of the whole snapshot.
        """
        observable = (kv for kv in self._state.items() if self._is_observable(kv[0]))
        return WireScalarShape.accepted(observable, self._slot_suffix)

    @classmethod
    def _is_observable(cls, key: str) -> bool:
        return not key.endswith((*cls._GESTURE_SUFFIXES, *cls._COMMIT_QUEUE_SUFFIXES))

    @classmethod
    def _slot_suffix(cls, key: str) -> str:
        """Return the per-element suffix ``key`` ends with, never the element id."""
        return next(
            (suffix for suffix in cls._ALL_SUFFIXES if key.endswith(suffix)),
            "<value slot>",
        )
