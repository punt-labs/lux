"""Direct tests for :class:`DisplayGetThemeCommand` (PL-TT-5)."""

from __future__ import annotations

import asyncio

from punt_lux.commands import Ctx, ThemeOps, display_get_theme
from punt_lux.wire.operations import OpError, ThemeState
from punt_lux.wire.operations.common import DISPLAY_NOT_RUNNING
from tests.commands._family_stubs import StubThemeOps
from tests.commands._scene_stub import identity


def test_success_renders_theme_line() -> None:
    ops = StubThemeOps(get_result=ThemeState(theme="dark", available=["dark"]))
    ctx: Ctx[ThemeOps] = Ctx(ops=ops, identity=identity())

    result = asyncio.run(display_get_theme(ctx))

    assert result.text == "theme:dark"
    assert result.error is False


def test_display_unavailable_renders_shared_fault_line() -> None:
    ops = StubThemeOps(
        get_result=OpError(code="display_unavailable", reason=DISPLAY_NOT_RUNNING)
    )
    ctx: Ctx[ThemeOps] = Ctx(ops=ops, identity=identity())

    result = asyncio.run(display_get_theme(ctx))

    assert result.text == "not running"


def test_routes_the_zero_arg_call_through_to_get_theme() -> None:
    ops = StubThemeOps(get_result=ThemeState(theme="dark", available=["dark"]))
    ctx: Ctx[ThemeOps] = Ctx(ops=ops, identity=identity())

    asyncio.run(display_get_theme(ctx))

    assert ops.last_call == {"method": "get_theme"}
