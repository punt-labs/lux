"""Renderer / RendererFactory Protocol structural checks.

The render-side trio lives in ``wire/model/renderer.py``.
``runtime_checkable`` makes ``isinstance(obj, Protocol)`` valid; assert that
the built-in Raising/Recording factories structurally satisfy the contracts
they implement.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from punt_lux.wire.model.renderer import Renderer, RendererFactory
from punt_lux.wire.model.renderers import (
    RaisingRendererFactory,
    RecordingLog,
    RecordingRenderer,
    RecordingRendererFactory,
)


def test_raising_factory_satisfies_renderer_factory_protocol() -> None:
    assert isinstance(RaisingRendererFactory(), RendererFactory)


def test_recording_renderer_satisfies_renderer_protocol() -> None:
    with tempfile.TemporaryDirectory(prefix="lux-rp-") as raw_dir:
        log = RecordingLog(Path(raw_dir) / "trace.jsonl")
        assert isinstance(RecordingRenderer(log, "text", "t1"), Renderer)


def test_recording_factory_satisfies_renderer_factory_protocol() -> None:
    with tempfile.TemporaryDirectory(prefix="lux-rp-") as raw_dir:
        log = RecordingLog(Path(raw_dir) / "trace.jsonl")
        assert isinstance(RecordingRendererFactory(log), RendererFactory)
