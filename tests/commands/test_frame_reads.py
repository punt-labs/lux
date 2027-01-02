"""Unplaced clients get the same refusal for listing and inspecting."""

from __future__ import annotations

import asyncio

from punt_lux.commands.frame_reads import FrameReads
from punt_lux.wire.model.scope import Scope
from tests.rest._fakes import DEFAULT_CONNECTION, ForbiddenPort, make_facade


def test_unplaced_reader_cannot_distinguish_a_missing_id() -> None:
    reads = FrameReads(
        make_facade(display_port=ForbiddenPort()), Scope.in_process(DEFAULT_CONNECTION)
    )
    refusal = asyncio.run(reads.listing())
    assert refusal == asyncio.run(reads.inspect("secret"))
    assert refusal.error and refusal.exit_code == 1
    assert refusal.json_data == {"code": "not_found", "reason": "frame unavailable"}
    assert refusal.text == "error: frame unavailable"
