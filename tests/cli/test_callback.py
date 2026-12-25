"""CLI-adapter test for ``lux callback register``."""

from __future__ import annotations

from unittest.mock import patch

from typer.testing import CliRunner

from punt_lux.cli.__main__ import app
from punt_lux.cli.callback import _CallbackAdapter
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations import Ok
from punt_lux.wire.operations.callback_fields import CallbackFields
from punt_lux.wire.operations.callbacks import RegisterCallbackRequest

runner = CliRunner()
_SCOPE = Scope.in_process(ConnectionId("conn"))


class _CallbackClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str | None]] = []
        self.withdrawn: list[str] = []

    @property
    def sync(self) -> _CallbackClient:
        return self

    def register_callback(
        self,
        callback_id: str,
        label: str,
        frame_id: str | None = None,
        shortcut: str = "",
    ) -> Ok:
        self.calls.append((callback_id, label, frame_id))
        return Ok()

    def unregister_callback(self, callback_id: str) -> Ok:
        self.withdrawn.append(callback_id)
        return Ok()


class TestCallbackRegister:
    def test_register_sends_the_callback_id_and_label(self) -> None:
        client = _CallbackClient()
        with patch(
            "punt_lux.client.facade.LuxClient.for_identity", return_value=client
        ):
            result = runner.invoke(app, ["callback", "register", "notes", "Notes"])
        assert result.exit_code == 0
        assert "registered:notes" in result.output
        assert client.calls == [("notes", "Notes", None)]


class TestRegisterAdapter:
    def test_adapter_forwards_the_frame_id_the_request_carries(self) -> None:
        request = RegisterCallbackRequest.parse(
            CallbackFields("notes", "Notes", "notes-lux")
        )
        client = _CallbackClient()
        result = _CallbackAdapter(client).register_callback(request, scope=_SCOPE)
        assert isinstance(result, Ok)
        assert client.calls == [("notes", "Notes", "notes-lux")]

    def test_adapter_returns_a_parse_error_without_calling_the_client(self) -> None:
        request = RegisterCallbackRequest.parse(CallbackFields("", "Notes"))
        client = _CallbackClient()
        result = _CallbackAdapter(client).register_callback(request, scope=_SCOPE)
        assert result is request
        assert client.calls == []


class TestCallbackUnregister:
    def test_unregister_sends_the_callback_id(self) -> None:
        client = _CallbackClient()
        with patch(
            "punt_lux.client.facade.LuxClient.for_identity", return_value=client
        ):
            result = runner.invoke(app, ["callback", "unregister", "notes"])
        assert result.exit_code == 0
        assert "unregistered:notes" in result.output
        assert client.withdrawn == ["notes"]
