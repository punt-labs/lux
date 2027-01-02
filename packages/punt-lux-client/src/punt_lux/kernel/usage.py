"""Declare and scope Lux's typed usage telemetry."""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, Literal, Self, final

from punt_observe.telemetry import (
    EnumAttr,
    SignalSchema,
    TelemetryConfig,
    open_telemetry,
)

if TYPE_CHECKING:
    from collections.abc import Generator

    from punt_observe.telemetry import Telemetry

_OPERATION_DURATION = "lux.hub.operation_duration"
_FIRST_PAINT_DURATION = "lux.display.first_paint_duration"
_SCHEMAS = (
    SignalSchema(
        _OPERATION_DURATION,
        1,
        "histogram",
        {
            "operation": EnumAttr(
                (
                    "render",
                    "update",
                    "clear",
                    "clear_scene",
                    "render_table",
                    "frame_ls",
                    "frame_inspect",
                    "remove_frame",
                    "end_frame",
                    "show_outcome",
                    "set_menu",
                    "register_callback",
                    "show_client_details",
                )
            ),
            "outcome": EnumAttr(("ok", "error")),
        },
        unit="ms",
    ),
    SignalSchema(_FIRST_PAINT_DURATION, 1, "histogram", {}, unit="ms"),
    SignalSchema("lux.terminal.attach_duration", 1, "histogram", {}, unit="ms"),
    SignalSchema("lux.terminal.reply_duration", 1, "histogram", {}, unit="ms"),
    SignalSchema("lux.terminal.paused_duration", 1, "histogram", {}, unit="ms"),
    SignalSchema(
        "lux.terminal.input_pause",
        1,
        "counter",
        {"cause": EnumAttr(("restarted", "link_lost", "unseen_keys"))},
    ),
    SignalSchema(
        "lux.terminal.input_dropped",
        1,
        "counter",
        {"reason": EnumAttr(("paused", "screen_not_shown", "not_attached"))},
    ),
)
_DEFAULT_CONFIG = TelemetryConfig()

type InputPauseCause = Literal["restarted", "link_lost", "unseen_keys"]
type InputDropReason = Literal["paused", "screen_not_shown", "not_attached"]


@final
class _Usage:
    _active: Telemetry | None
    __slots__ = ("_active",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._active = None
        return self

    @contextmanager
    def open(self, config: TelemetryConfig = _DEFAULT_CONFIG) -> Generator[None]:
        """Own a daemon's telemetry for its lifetime, including bounded shutdown."""
        previous = self._active
        telemetry = open_telemetry("lux", _SCHEMAS, config)
        self._active = telemetry
        try:
            yield
        finally:
            self._active = previous
            telemetry.shutdown()

    def record_operation(self, name: str, elapsed_ms: float, *, failed: bool) -> None:
        """Record an allowlisted operation and outcome, never inputs or results."""
        telemetry = self._active
        if telemetry is not None:
            telemetry.record(
                _OPERATION_DURATION,
                1,
                elapsed_ms,
                operation=name,
                outcome="error" if failed else "ok",
            )

    def record_first_paint(self, elapsed_ms: float) -> None:
        """Record Display delivery latency without any scene identifiers."""
        telemetry = self._active
        if telemetry is not None:
            telemetry.record(_FIRST_PAINT_DURATION, 1, elapsed_ms)

    def duration(self, name: str, elapsed_ms: float) -> None:
        """Record an allowlisted duration that carries no attributes."""
        telemetry = self._active
        if telemetry is not None:
            telemetry.record(name, 1, elapsed_ms)

    def tally(self, name: str, **attrs: object) -> None:
        """Count one allowlisted event."""
        telemetry = self._active
        if telemetry is not None:
            telemetry.count(name, 1, 1, **attrs)


@final
class _TerminalUsage:
    """How terminals are used: timings and counts, never names or bytes."""

    _usage: _Usage
    __slots__ = ("_usage",)

    def __new__(cls, usage: _Usage) -> Self:
        self = super().__new__(cls)
        self._usage = usage
        return self

    def attached(self, elapsed_ms: float) -> None:
        self._usage.duration("lux.terminal.attach_duration", elapsed_ms)

    def replied(self, elapsed_ms: float) -> None:
        self._usage.duration("lux.terminal.reply_duration", elapsed_ms)

    def resumed(self, paused_ms: float) -> None:
        self._usage.duration("lux.terminal.paused_duration", paused_ms)

    def paused(self, cause: InputPauseCause) -> None:
        self._usage.tally("lux.terminal.input_pause", cause=cause)

    def dropped(self, reason: InputDropReason) -> None:
        self._usage.tally("lux.terminal.input_dropped", reason=reason)


_usage = _Usage()
capture_usage = _usage.open
record_operation = _usage.record_operation
record_first_paint = _usage.record_first_paint
TERMINAL_USAGE = _TerminalUsage(_usage)
