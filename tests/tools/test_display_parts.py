"""``display_info(part=...)`` reads every display fact and refuses misuse."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, cast

import pytest

from punt_lux.operations.display_reply import DisplayReplied
from punt_lux.service.display_mode_store import DisplayModeStore
from punt_lux.tools import mcp
from punt_lux.tools.display_parts import DisplayPartReader
from punt_lux.tools.read_tools import get_display_info
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.operations import (
    DisplayInfo,
    DisplayModeState,
    DisplayStateSnapshot,
    OpError,
    Scope,
    ThemeState,
    WindowSettings,
)
from punt_lux.wire.operations.display_link import (
    ConnectedLinkState,
    DisconnectedLinkState,
)
from tests.rest._fakes import (
    DEFAULT_CONNECTION,
    DEFAULT_IDENTITY_MODEL,
    StubPort,
    make_facade,
)

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from punt_lux.operations import Operations
    from punt_lux.tools.display_parts import DisplayPart

_SCOPE = Scope.in_process(DEFAULT_CONNECTION)
_S1 = ConnectionScopedId.compose(DEFAULT_CONNECTION, "s1")

_INFO = {
    "backend": "OpenGL3",
    "window_width": 1280,
    "window_height": 800,
    "fps": 60.0,
    "pid": 4242,
    "hub_connection_id": "spoofed",
    "uptime_seconds": 12.5,
    "protocol_version": "1",
    "element_kinds": 25,
}
_WINDOW = {"opacity": 0.9, "font_scale": 1.0, "decorated": True, "fps_idle": 10.0}
_THEME = {
    "current": "black_is_black",
    "available": ["black_is_black", "white_is_white"],
}
_STATE = {
    "scenes": {_S1: {"count": 3.0}},
    "frames": [
        {
            "frame_id": "f1",
            "visibility": "on_screen",
            "active_tab": _S1,
            "cascade_index": 0,
        }
    ],
}


def _facade(payload: Mapping[str, object]) -> Operations:
    return make_facade(display_port=StubPort(DisplayReplied(payload)))


def _reader(payload: Mapping[str, object]) -> DisplayPartReader:
    return DisplayPartReader(_facade(payload), DEFAULT_IDENTITY_MODEL, _SCOPE)


class _RecordingState:
    """A facade whose only operation records the scope it is asked about."""

    def __init__(self) -> None:
        self.scopes: list[Scope] = []

    def get_display_state(self, *, scope: Scope) -> OpError:
        self.scopes.append(scope)
        return OpError(code="invalid_request", reason="recorded")


def test_meta_reads_the_display_record() -> None:
    assert isinstance(_reader(_INFO).read("meta", None), DisplayInfo)


def test_window_reads_the_window_settings() -> None:
    assert isinstance(_reader(_WINDOW).read("window", None), WindowSettings)


def test_theme_reads_the_theme_state() -> None:
    assert isinstance(_reader(_THEME).read("theme", None), ThemeState)


def test_state_reads_the_transient_snapshot() -> None:
    assert isinstance(_reader(_STATE).read("state", None), DisplayStateSnapshot)


def test_state_passes_the_session_scope_through() -> None:
    recorder = _RecordingState()
    reader = DisplayPartReader(
        cast("Operations", recorder), DEFAULT_IDENTITY_MODEL, _SCOPE
    )

    reader.read("state", None)

    assert recorder.scopes == [_SCOPE]


def test_link_reads_the_hub_view_without_the_display() -> None:
    result = _reader(_INFO).read("link", None)
    assert isinstance(result, ConnectedLinkState | DisconnectedLinkState)


def test_mode_reads_the_recorded_preference(tmp_path: Path) -> None:
    DisplayModeStore(str(tmp_path)).write("y")

    result = _reader(_INFO).read("mode", str(tmp_path))

    assert result == DisplayModeState(mode="on")


def test_mode_without_a_repo_is_an_operation_error() -> None:
    result = _reader(_INFO).read("mode", None)

    assert isinstance(result, OpError)
    assert result.code == "invalid_request"


def test_mode_with_a_relative_repo_is_an_operation_error() -> None:
    result = _reader(_INFO).read("mode", "relative/path")

    assert isinstance(result, OpError)
    assert "absolute path" in result.reason


_OTHER_PARTS: list[DisplayPart] = ["meta", "window", "theme", "state", "link"]


@pytest.mark.parametrize("part", _OTHER_PARTS)
def test_repo_with_another_part_is_refused(part: DisplayPart, tmp_path: Path) -> None:
    result = get_display_info(part=part, repo=str(tmp_path))

    assert result == OpError(
        code="invalid_request", reason="repo applies only to part=mode"
    )


def test_the_tool_function_returns_the_same_typed_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("punt_lux.tools.tools.OPERATIONS", _facade(_INFO))
    DisplayModeStore(str(tmp_path)).write("n")

    assert get_display_info(part="mode", repo=str(tmp_path)) == DisplayModeState(
        mode="off"
    )


def test_structured_output_is_wrapped_like_every_other_typed_tool() -> None:
    # A union of models is wrapped as {"result": ...} by fastmcp, for display_info
    # as for scene_inspect; dropping ``str`` from the union does not change that.
    schemas = {
        tool.name: tool.output_schema or {}
        for tool in asyncio.run(mcp.list_tools())
        if tool.name in {"display_info", "scene_inspect"}
    }

    assert schemas["display_info"]["x-fastmcp-wrap-result"] is True
    assert schemas["scene_inspect"]["x-fastmcp-wrap-result"] is True
