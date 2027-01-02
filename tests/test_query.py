"""Tests for the generic QueryRequest/QueryResponse infrastructure."""

from __future__ import annotations

import socket
import tempfile
import threading
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from punt_lux.hub.display_link import DisplayLink
from punt_lux.hub.hub_composition import HubComposition
from punt_lux.service.display_paths import DisplayPaths
from punt_lux.wire.model import (
    AcceptedMessage,
    QueryRequest,
    QueryResponse,
    ReadyMessage,
    TextElement,
    message_from_dict,
    message_to_dict,
    recv_message,
    send_message,
)
from punt_lux.wire.model.messages.wire_vocabulary import CLIENT_VOCABULARY
from punt_lux.wire.operations import ClientList, MenuList, OpError
from tests.link_access import shown
from tests.placed_caller import placed_caller

# ---------------------------------------------------------------------------
# Protocol round-trip tests
# ---------------------------------------------------------------------------


class TestQueryProtocol:
    def test_query_request_defaults(self) -> None:
        msg = QueryRequest(id=1, method="get_display_info")
        assert msg.type == "query_request"
        assert msg.method == "get_display_info"
        assert msg.params == {}

    def test_query_request_with_params(self) -> None:
        msg = QueryRequest(id=1, method="inspect_scene", params={"scene_id": "s1"})
        assert msg.params == {"scene_id": "s1"}

    def test_query_request_roundtrip(self) -> None:
        original = QueryRequest(
            id=7, method="inspect_scene", params={"scene_id": "test"}
        )
        d = message_to_dict(original)
        assert message_from_dict(d) == original
        assert d["id"] == 7
        assert d["type"] == "query_request"
        assert d["method"] == "inspect_scene"
        assert d["params"] == {"scene_id": "test"}
        restored = message_from_dict(d)
        assert isinstance(restored, QueryRequest)
        assert restored.method == "inspect_scene"
        assert restored.params == {"scene_id": "test"}

    def test_query_request_empty_params_omitted(self) -> None:
        original = QueryRequest(id=1, method="list_scenes")
        d = message_to_dict(original)
        assert d["type"] == "query_request"
        assert d["method"] == "list_scenes"
        assert "params" not in d

    def test_query_request_from_dict_missing_params(self) -> None:
        d: dict[str, Any] = {"type": "query_request", "id": 1, "method": "list_scenes"}
        msg = message_from_dict(d)
        assert isinstance(msg, QueryRequest)
        assert msg.params == {}

    @pytest.mark.parametrize("kind", ["query_request", "query_response"])
    def test_a_query_message_without_a_number_is_refused(self, kind: str) -> None:
        with pytest.raises(KeyError, match="id"):
            message_from_dict({"type": kind, "method": "m"})

    @pytest.mark.parametrize("number", [None, "1", 1.0, True])
    def test_a_query_number_that_is_not_a_whole_number_is_refused(
        self, number: object
    ) -> None:
        with pytest.raises(ValueError, match="whole number"):
            message_from_dict({"type": "query_request", "id": number, "method": "m"})

    def test_query_response_defaults(self) -> None:
        msg = QueryResponse(id=1, method="get_display_info")
        assert msg.type == "query_response"
        assert msg.method == "get_display_info"
        assert msg.result == {}
        assert msg.error is None

    def test_query_response_with_result(self) -> None:
        msg = QueryResponse(
            id=1,
            method="get_display_info",
            result={"backend": "opengl3", "fps": 60.0},
        )
        assert msg.result == {"backend": "opengl3", "fps": 60.0}

    def test_query_response_with_error(self) -> None:
        msg = QueryResponse(id=1, method="unknown", error="Unknown method: unknown")
        assert msg.error == "Unknown method: unknown"
        assert msg.result == {}

    def test_query_response_roundtrip(self) -> None:
        original = QueryResponse(
            id=1,
            method="get_display_info",
            result={"backend": "opengl3", "pid": 12345},
        )
        d = message_to_dict(original)
        assert d["type"] == "query_response"
        assert d["method"] == "get_display_info"
        assert d["result"] == {"backend": "opengl3", "pid": 12345}
        assert "error" not in d
        restored = message_from_dict(d)
        assert isinstance(restored, QueryResponse)
        assert restored.method == "get_display_info"
        assert restored.result == {"backend": "opengl3", "pid": 12345}
        assert restored.error is None

    def test_query_response_error_roundtrip(self) -> None:
        original = QueryResponse(
            id=1, method="bad_method", error="Unknown method: bad_method"
        )
        d = message_to_dict(original)
        assert d["error"] == "Unknown method: bad_method"
        assert d["result"] == {}
        restored = message_from_dict(d)
        assert isinstance(restored, QueryResponse)
        assert restored.error == "Unknown method: bad_method"

    def test_message_from_dict_recognizes_query_request(self) -> None:
        d: dict[str, Any] = {
            "type": "query_request",
            "id": 1,
            "method": "list_clients",
            "params": {"verbose": True},
        }
        msg = message_from_dict(d)
        assert isinstance(msg, QueryRequest)
        assert msg.method == "list_clients"
        assert msg.params == {"verbose": True}

    def test_message_from_dict_recognizes_query_response(self) -> None:
        d: dict[str, Any] = {
            "type": "query_response",
            "id": 1,
            "method": "list_clients",
            "result": {"clients": []},
        }
        msg = message_from_dict(d)
        assert isinstance(msg, QueryResponse)
        assert msg.method == "list_clients"
        assert msg.result == {"clients": []}


# ---------------------------------------------------------------------------
# Integration helpers
# ---------------------------------------------------------------------------


def _short_sock_path() -> tuple[str, Path]:
    """Create a short temp dir + socket path (Unix sockets have ~104 char limit)."""
    d = tempfile.mkdtemp(prefix="lux-")
    return d, Path(d) / "d.sock"


def _cleanup(short_dir: str, *socks: socket.socket | None) -> None:
    import contextlib
    import shutil

    for s in socks:
        if s is not None:
            with contextlib.suppress(OSError):
                s.close()
    shutil.rmtree(short_dir, ignore_errors=True)


def _mini_query_server(
    sock_path: Path,
    ready: threading.Event,
    handler: Any = None,
) -> socket.socket:
    """Start a mini server that accepts one client and sends ReadyMessage.

    Returns the server-side connection socket. The caller owns both
    the returned connection and the listening socket (closed here).
    """
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    conn: socket.socket | None = None
    try:
        server.bind(str(sock_path))
        server.listen(1)
        ready.set()
        conn, _ = server.accept()
        send_message(conn, ReadyMessage())
        owned = conn
        conn = None  # ownership transfers to the caller; do not close here
        return owned
    finally:
        server.close()
        if conn is not None:
            # An error struck after accept but before handoff — close the
            # orphaned connection so it never leaks.
            conn.close()


def _serve_queries(
    conn: socket.socket,
    count: int,
    stop: threading.Event,
) -> None:
    """Read *count* messages, accept each, and respond to QueryRequests."""
    for seq in range(1, count + 1):
        if stop.is_set():
            break
        msg = recv_message(conn, CLIENT_VOCABULARY, timeout=5)
        if msg is None:
            break
        send_message(conn, AcceptedMessage(seq=seq))
        if isinstance(msg, QueryRequest):
            if msg.method == "echo":
                resp = msg.answered({"echo": msg.params})
            elif msg.method == "error_test":
                resp = msg.failed("deliberate test error")
            else:
                resp = msg.answered({"handled": True})
            send_message(conn, resp)


# ---------------------------------------------------------------------------
# Client query() integration tests
# ---------------------------------------------------------------------------


class TestClientQuery:
    @pytest.mark.integration
    def test_query_returns_response(self) -> None:
        """query() sends a QueryRequest and receives a QueryResponse."""
        short_dir, sock_path = _short_sock_path()
        server_conn: socket.socket | None = None
        ready_event = threading.Event()
        stop_event = threading.Event()

        def serve() -> None:
            nonlocal server_conn
            server_conn = _mini_query_server(sock_path, ready_event)
            _serve_queries(server_conn, 1, stop_event)

        t = threading.Thread(target=serve, daemon=True)
        try:
            t.start()
            assert ready_event.wait(timeout=5)

            with DisplayLink.to_socket(
                sock_path, auto_spawn=False, connect_timeout=2.0
            ) as client:
                resp = client.desk.asks().query("echo", {"key": "value"})
                assert resp is not None
                assert isinstance(resp, QueryResponse)
                assert resp.method == "echo"
                assert resp.result == {"echo": {"key": "value"}}
                assert resp.error is None
        finally:
            stop_event.set()
            t.join(timeout=5)
            _cleanup(short_dir, server_conn)

    @pytest.mark.integration
    def test_query_error_response(self) -> None:
        """query() receives error responses correctly."""
        short_dir, sock_path = _short_sock_path()
        server_conn: socket.socket | None = None
        ready_event = threading.Event()
        stop_event = threading.Event()

        def serve() -> None:
            nonlocal server_conn
            server_conn = _mini_query_server(sock_path, ready_event)
            _serve_queries(server_conn, 1, stop_event)

        t = threading.Thread(target=serve, daemon=True)
        try:
            t.start()
            assert ready_event.wait(timeout=5)

            with DisplayLink.to_socket(
                sock_path, auto_spawn=False, connect_timeout=2.0
            ) as client:
                resp = client.desk.asks().query("error_test")
                assert resp is not None
                assert resp.error == "deliberate test error"
        finally:
            stop_event.set()
            t.join(timeout=5)
            _cleanup(short_dir, server_conn)

    @pytest.mark.integration
    def test_query_timeout_returns_none(self) -> None:
        """query() returns None when the server does not respond."""
        short_dir, sock_path = _short_sock_path()
        server_conn: socket.socket | None = None
        ready_event = threading.Event()
        done_event = threading.Event()

        def serve() -> None:
            nonlocal server_conn
            server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            conn: socket.socket | None = None
            try:
                server.bind(str(sock_path))
                server.listen(1)
                server.settimeout(0.1)
                ready_event.set()
                # Loop the accept so a never-connecting client cannot wedge the
                # thread: each short timeout re-checks done_event, which the
                # test's finally sets to release us even if no client arrives.
                while not done_event.is_set():
                    try:
                        conn, _ = server.accept()
                        break
                    except TimeoutError:
                        # The 0.1s accept timeout is the expected idle retry —
                        # re-check done_event and loop. Any other OSError is a
                        # genuine failure and must surface, not spin.
                        continue
                if conn is not None:
                    server_conn = conn
                    send_message(conn, ReadyMessage())
                    # Hold the connection open — never read or respond — so the
                    # client times out; release the moment the test signals it
                    # is done.
                    done_event.wait(timeout=5)
            finally:
                # Close the listener and any accepted connection even if bind,
                # listen, accept, or the handshake raises, so neither leaks.
                server.close()
                if conn is not None:
                    conn.close()

        t = threading.Thread(target=serve, daemon=True)
        try:
            t.start()
            assert ready_event.wait(timeout=5)

            with DisplayLink.to_socket(
                sock_path, auto_spawn=False, connect_timeout=2.0, recv_timeout=0.3
            ) as client:
                resp = client.desk.asks().query("anything", timeout=0.3)
                assert resp is None
        finally:
            done_event.set()
            t.join(timeout=5)
            _cleanup(short_dir, server_conn)

    @pytest.mark.integration
    def test_query_with_listener(self) -> None:
        """query() works when the background listener is active."""
        short_dir, sock_path = _short_sock_path()
        server_conn: socket.socket | None = None
        ready_event = threading.Event()
        stop_event = threading.Event()

        def serve() -> None:
            nonlocal server_conn
            server_conn = _mini_query_server(sock_path, ready_event)
            _serve_queries(server_conn, 2, stop_event)

        t = threading.Thread(target=serve, daemon=True)
        try:
            t.start()
            assert ready_event.wait(timeout=5)

            with DisplayLink.to_socket(
                sock_path, auto_spawn=False, connect_timeout=2.0
            ) as client:
                client.connect(listen=True)
                resp = client.desk.asks().query("echo", {"data": 42})
                assert resp is not None
                assert resp.method == "echo"
                assert resp.result == {"echo": {"data": 42}}
        finally:
            stop_event.set()
            t.join(timeout=5)
            _cleanup(short_dir, server_conn)

    @pytest.mark.integration
    def test_query_interleaved_with_scene(self) -> None:
        """query() and show() can be interleaved without confusion."""
        short_dir, sock_path = _short_sock_path()
        server_conn: socket.socket | None = None
        ready_event = threading.Event()
        stop_event = threading.Event()

        def serve() -> None:
            nonlocal server_conn
            server_conn = _mini_query_server(sock_path, ready_event)
            _serve_queries(server_conn, 2, stop_event)

        t = threading.Thread(target=serve, daemon=True)
        try:
            t.start()
            assert ready_event.wait(timeout=5)

            with DisplayLink.to_socket(
                sock_path, auto_spawn=False, connect_timeout=2.0
            ) as client:
                # First: send a scene
                acked = shown(
                    client,
                    "s1",
                    elements=[TextElement(id="t1", content="hi")],
                )
                assert acked

                # Second: send a query
                resp = client.desk.asks().query("echo", {"after_scene": True})
                assert resp is not None
                assert resp.method == "echo"
        finally:
            stop_event.set()
            t.join(timeout=5)
            _cleanup(short_dir, server_conn)


# ---------------------------------------------------------------------------
# Tier 1 display-domain MCP tool tests
# ---------------------------------------------------------------------------


class TestTier1DisplayTools:
    """Test Tier 1 display-domain MCP tools."""

    def test_get_display_info_not_running(self) -> None:
        # The structured getters return a discriminated OpError, not a status
        # string; a display that is not running is a display_unavailable error.
        from unittest.mock import patch

        from punt_lux.tools import get_display_info
        from punt_lux.wire.operations import OpError

        with patch.object(DisplayPaths, "is_running", return_value=False):
            result = get_display_info()
        assert isinstance(result, OpError)
        assert result.code == "display_unavailable"

    def test_get_window_settings_not_running(self) -> None:
        from unittest.mock import patch

        from punt_lux.tools import get_display_info
        from punt_lux.wire.operations import OpError

        with patch.object(DisplayPaths, "is_running", return_value=False):
            result = get_display_info(part="window")
        assert isinstance(result, OpError)
        assert result.code == "display_unavailable"

    def test_get_theme_not_running(self) -> None:
        from unittest.mock import patch

        from punt_lux.tools import get_display_info
        from punt_lux.wire.operations import OpError

        with patch.object(DisplayPaths, "is_running", return_value=False):
            result = get_display_info(part="theme")
        assert isinstance(result, OpError)
        assert result.code == "display_unavailable"


# ---------------------------------------------------------------------------
# Tier 1 client/menu-domain MCP tool tests
# ---------------------------------------------------------------------------


class TestTier1ClientMenuTools:
    """The Hub keeps its inventory even when residents cannot enumerate it."""

    def test_only_the_placed_callers_own_delivery_state_is_available(self) -> None:
        from punt_lux.tools import list_clients
        from tests.placed_caller import unplaced_caller

        with unplaced_caller():
            assert isinstance(list_clients(own_only=True), OpError)
        with placed_caller("other"), placed_caller("reader"):
            result = list_clients(own_only=True)
            assert isinstance(result, ClientList)
            assert [row.connection_id for row in result.clients] == ["reader"]
            assert result.clients[0].owned_scenes == []
            assert isinstance(list_clients(), OpError)

    @placed_caller()
    def test_global_clients_stay_on_the_hub(self) -> None:
        from punt_lux.hub import hub, hub_clients, hub_display
        from punt_lux.operations.client_listing import ClientListing
        from punt_lux.tools import list_clients

        listing = ClientListing(
            hub_display, hub_clients, hub, HubComposition.ports().inbox_depth
        )
        with patch.object(DisplayPaths, "is_running", return_value=False):
            result = listing.read()
            assert isinstance(result, ClientList)
            assert result.clients
            assert list_clients() == OpError(
                code="rejected", reason="Global inventory unavailable"
            )

    @placed_caller()
    def test_global_menus_stay_on_the_hub(self) -> None:
        from punt_lux.hub import hub_clients, hub_display, hub_lifecycle
        from punt_lux.hub.replicator_instance import (
            hub_callback_menus,
            hub_menu_registry,
            hub_replicator,
        )
        from punt_lux.operations.menu_arming_deps import MenuArmingDeps
        from punt_lux.operations.menus import MenuOperations, MenuOperationsDeps
        from punt_lux.tools import list_menus

        arming = MenuArmingDeps(
            hub_lifecycle, hub_clients, HubComposition.ports().ensure_writer
        )
        menus = MenuOperations(
            MenuOperationsDeps(
                hub_menu_registry,
                hub_replicator,
                hub_callback_menus,
                arming.arming(),
                hub_display.write_lock,
            )
        )
        with patch.object(DisplayPaths, "is_running", return_value=False):
            result = menus.list_menus()
            assert isinstance(result, MenuList)
            assert list_menus() == OpError(
                code="rejected", reason="Global inventory unavailable"
            )


class TestTier1EventErrorTools:
    """A resident cannot inspect unattributed history, even with a down Display."""

    @placed_caller()
    def test_list_recent_events_not_running(self) -> None:
        from punt_lux.tools import list_recent_events

        with patch.object(DisplayPaths, "is_running", return_value=False):
            assert list_recent_events() == OpError(
                code="rejected", reason="Display events lack Room attribution"
            )
            port = HubComposition.display_port()
            result = port.query("list_recent_events", {"count": 50}).resolve()
        assert isinstance(result, OpError)
        assert result.code == "display_unavailable"

    @placed_caller()
    def test_list_errors_not_running(self) -> None:
        from punt_lux.tools import list_errors

        with patch.object(DisplayPaths, "is_running", return_value=False):
            assert list_errors() == OpError(
                code="rejected", reason="Display errors lack Room attribution"
            )
            port = HubComposition.display_port()
            result = port.query("list_errors", {"count": 20}).resolve()
        assert isinstance(result, OpError)
        assert result.code == "display_unavailable"
