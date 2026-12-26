"""The Hub keeps the terminal of the request that creates a frame, and only that."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.tools import tools
from punt_lux.tools.server import bind_session, unbind_session
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from tests.rest._fakes import DEFAULT_CONNECTION, DEFAULT_IDENTITY, make_client

if TYPE_CHECKING:
    from fastapi.testclient import TestClient

_ONE = "0a1b2c3d.1"
_TWO = "0a1b2c3d.2"


def _factory() -> HubStoreFactory:
    return HubStoreFactory(GraceSetting(GracePeriod.default()))


def _show(
    client: TestClient,
    scene: str = "s1",
    headers: dict[str, str] | None = None,
    frame: str = "",
) -> None:
    body: dict[str, object] = {
        "scene_id": scene,
        "elements": [{"kind": "text", "id": "t", "content": "hi"}],
    }
    if frame:
        body["frame"] = {"frame_id": frame}
    response = client.put(f"/scenes/{scene}", json=body, headers=headers or {})
    assert response.status_code == 200, response.text


def _sent(factory: HubStoreFactory, scene: str = "s1") -> str:
    """Return the origin the Display is told for ``scene``."""
    sid = SceneId(ConnectionScopedId.compose(DEFAULT_CONNECTION, scene))
    presentation = factory.display.frames.presentation_for(sid)
    return presentation.message(sid, []).frame_origin.session


def test_the_creating_requests_terminal_is_sent_to_the_display() -> None:
    factory = _factory()
    _show(make_client(factory=factory), headers={TerminalOrigin.HEADER: _ONE})
    assert _sent(factory) == _ONE


def test_a_later_request_from_another_terminal_keeps_the_first() -> None:
    factory = _factory()
    client = make_client(factory=factory)
    _show(client, headers={TerminalOrigin.HEADER: _ONE})
    _show(client, headers={TerminalOrigin.HEADER: _TWO})
    assert _sent(factory) == _ONE


def test_a_second_scene_in_the_frame_keeps_the_frames_terminal() -> None:
    factory = _factory()
    client = make_client(factory=factory)
    _show(client, "s1", {TerminalOrigin.HEADER: _ONE}, frame="f")
    _show(client, "s2", {TerminalOrigin.HEADER: _TWO}, frame="f")
    assert _sent(factory, "s2") == _ONE


def test_one_identity_in_two_terminals_opens_two_frames_in_two_places() -> None:
    factory = _factory()
    _show(make_client(factory=factory), "a", {TerminalOrigin.HEADER: _ONE})
    _show(make_client(factory=factory), "b", {TerminalOrigin.HEADER: _TWO})
    assert (_sent(factory, "a"), _sent(factory, "b")) == (_ONE, _TWO)


def test_the_connection_id_does_not_change_with_the_origin() -> None:
    factory = _factory()
    client = make_client(factory=factory)
    _show(client, "a")
    _show(client, "b", {TerminalOrigin.HEADER: _ONE})
    assert [_sent(factory, "a"), _sent(factory, "b")] == ["", _ONE]


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {TerminalOrigin.HEADER: ""},
        {TerminalOrigin.HEADER: "${LUX_TERM_SESSION}"},
        {TerminalOrigin.HEADER: "${LUX_TERM_SESSION:-}"},
        {TerminalOrigin.HEADER: "../x y"},
        {TerminalOrigin.HEADER: _ONE, TerminalOrigin.TMUX_HEADER: "%3"},
    ],
)
def test_no_origin(headers: dict[str, str]) -> None:
    factory = _factory()
    _show(make_client(factory=factory, identity=DEFAULT_IDENTITY), headers=headers)
    assert _sent(factory) == ""


def test_a_blank_tmux_pane_leaves_the_origin() -> None:
    factory = _factory()
    _show(
        make_client(factory=factory),
        headers={TerminalOrigin.HEADER: _ONE, TerminalOrigin.TMUX_HEADER: ""},
    )
    assert _sent(factory) == _ONE


def test_the_origin_appears_in_no_log_line(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    factory = _factory()
    client = make_client(factory=factory)
    _show(client, headers={TerminalOrigin.HEADER: _ONE})
    _show(client, "bad", {TerminalOrigin.HEADER: "secret text"})
    assert _ONE not in caplog.text
    assert "secret text" not in caplog.text


def test_an_mcp_tools_scope_carries_the_bound_origin() -> None:
    binding = bind_session("sess", UNOBSERVED, TerminalOrigin(_ONE))
    try:
        assert tools.scope().origin == TerminalOrigin(_ONE)
    finally:
        unbind_session(binding)
    assert not tools.scope().origin
