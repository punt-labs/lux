"""Direct tests for :class:`DisplayScreenshotCommand` (PL-TT-5)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from punt_lux.commands import Ctx, ScreenshotOps, display_screenshot
from punt_lux.wire.operations import OpError
from punt_lux.wire.operations.common import DISPLAY_NOT_RUNNING
from tests.commands._family_stubs import StubScreenshotOps
from tests.commands._scene_stub import identity
from tests.picture_double import picture

if TYPE_CHECKING:
    from punt_lux.wire.operations.display_probe import Screenshot


def _keep(shot: Screenshot) -> Path:
    assert shot == picture()
    return Path("/here/a.png")


def _full_disk(_shot: Screenshot) -> Path:
    msg = "disk full"
    raise OSError(msg)


def test_a_capture_renders_where_it_was_kept_and_never_the_picture() -> None:
    ops = StubScreenshotOps(result=picture())
    ctx: Ctx[ScreenshotOps] = Ctx(ops=ops, identity=identity())

    result = asyncio.run(display_screenshot(ctx, _keep))

    assert result.error is False
    assert result.text == "/here/a.png"
    assert result.json_data == {
        "path": "/here/a.png",
        "width": 4,
        "height": 2,
        "captured_width": 4,
        "captured_height": 2,
    }


def test_a_refusal_renders_the_error_line() -> None:
    ops = StubScreenshotOps(
        result=OpError(code="rejected", reason="a screenshot is already waiting")
    )
    ctx: Ctx[ScreenshotOps] = Ctx(ops=ops, identity=identity())

    result = asyncio.run(display_screenshot(ctx, _keep))

    assert result.error is True
    assert "already waiting" in result.text


def test_a_picture_that_cannot_be_saved_is_an_error() -> None:
    ops = StubScreenshotOps(result=picture())
    ctx: Ctx[ScreenshotOps] = Ctx(ops=ops, identity=identity())

    result = asyncio.run(display_screenshot(ctx, _full_disk))

    assert result.error is True
    assert result.text == "error: cannot save the screenshot: disk full"


@pytest.mark.parametrize(
    ("error", "text"),
    [
        (
            OpError(code="display_unavailable", reason=DISPLAY_NOT_RUNNING),
            "The Lux Display is not running. Run `lux display start` on its machine.",
        ),
        (
            OpError(code="timeout", reason="no reply"),
            "The screenshot took too long. Try again.",
        ),
    ],
)
def test_a_failure_says_what_to_do(error: OpError, text: str) -> None:
    ctx: Ctx[ScreenshotOps] = Ctx(
        ops=StubScreenshotOps(result=error), identity=identity()
    )

    result = asyncio.run(display_screenshot(ctx, _keep))

    assert result.text == text
    assert result.exit_code == 1
