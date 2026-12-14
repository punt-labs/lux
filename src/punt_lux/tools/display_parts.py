"""The display facts one MCP tool reads, selected by ``part``."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Literal, Self, assert_never, final

from punt_lux.commands import (
    Ctx as CommandCtx,
    DisplayInfoOps,
    DisplayModeOps,
    ThemeOps,
    WindowOps,
    display_get_theme as display_get_theme_command,
    display_info as display_info_command,
    display_mode_get as display_mode_get_command,
    display_window_get as display_window_get_command,
)
from punt_lux.commands.display_state_get import (
    display_state_get as display_state_get_command,
)
from punt_lux.wire.operations import (
    DisplayInfo,
    DisplayModeState,
    DisplayStateSnapshot,
    OpError,
    ThemeState,
    WindowSettings,
)
from punt_lux.wire.operations.display_link import DisplayLinkState

if TYPE_CHECKING:
    from punt_lux.operations.facade import Operations
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.ops.display_state import DisplayStateOps

__all__ = ["DisplayPart", "DisplayPartReader", "DisplayPartResult"]

type DisplayPart = Literal["meta", "window", "theme", "state", "link", "mode"]
type DisplayPartResult = (
    DisplayInfo
    | WindowSettings
    | ThemeState
    | DisplayStateSnapshot
    | DisplayLinkState
    | DisplayModeState
    | OpError
)


@final
class DisplayPartReader:
    """Read one named part of the display's facts for the calling session."""

    _ops: Operations
    _identity: ClientIdentity
    _scope: Scope
    __slots__ = ("_identity", "_ops", "_scope")

    def __new__(cls, ops: Operations, identity: ClientIdentity, scope: Scope) -> Self:
        self = super().__new__(cls)
        self._ops = ops
        self._identity = identity
        self._scope = scope
        return self

    def read(self, part: DisplayPart, repo: str | None) -> DisplayPartResult:
        """Return the fact set ``part`` names; ``mode`` also needs ``repo``."""
        if repo is not None and part != "mode":
            return OpError(
                code="invalid_request", reason="repo applies only to part=mode"
            )
        match part:
            case "meta":
                return self._meta()
            case "window":
                return self._window()
            case "theme":
                return self._theme()
            case "state":
                return self._state()
            case "link":
                return self._ops.get_link()
            case "mode":
                return self._mode(repo)
            case _:
                assert_never(part)

    def _meta(self) -> DisplayInfo | OpError:
        ctx: CommandCtx[DisplayInfoOps] = CommandCtx(
            ops=self._ops, identity=self._identity
        )
        return asyncio.run(display_info_command.execute(ctx))

    def _window(self) -> WindowSettings | OpError:
        ctx: CommandCtx[WindowOps] = CommandCtx(ops=self._ops, identity=self._identity)
        return asyncio.run(display_window_get_command.execute(ctx))

    def _theme(self) -> ThemeState | OpError:
        ctx: CommandCtx[ThemeOps] = CommandCtx(ops=self._ops, identity=self._identity)
        return asyncio.run(display_get_theme_command.execute(ctx))

    def _state(self) -> DisplayStateSnapshot | OpError:
        ctx: CommandCtx[DisplayStateOps] = CommandCtx(
            ops=self._ops, identity=self._identity
        )
        return asyncio.run(display_state_get_command.execute(ctx, scope=self._scope))

    def _mode(self, repo: str | None) -> DisplayModeState | OpError:
        if repo is None:
            return OpError(
                code="invalid_request", reason="repo is required for part=mode"
            )
        ctx: CommandCtx[DisplayModeOps] = CommandCtx(
            ops=self._ops, identity=self._identity
        )
        return asyncio.run(display_mode_get_command.execute(ctx, repo))
