"""The Ready boundary closes failed connections and names incompatible peers."""

from __future__ import annotations

import socket
from unittest.mock import patch

import pytest

from punt_lux.hub.display_not_connected import (
    DisplayNotConnectedError,
    DisplayRefusedError,
)
from punt_lux.hub.ready_handshake import ReadyHandshake
from punt_lux.wire.model import (
    PROTOCOL_VERSION,
    ReadyMessage,
    encode_frame,
    send_message,
)


class TestReadyHandshake:
    def test_a_current_ready_keeps_the_socket_open(self) -> None:
        client, display = socket.socketpair()
        with client, display:
            send_message(display, ReadyMessage())
            ready = ReadyHandshake.receive(client, "current-display", 1)
            assert ready.version == "0.19"
            assert client.fileno() != -1

    def test_an_empty_handshake_closes_the_socket(self) -> None:
        client, display = socket.socketpair()
        with (
            client,
            display,
            patch("punt_lux.hub.ready_handshake.recv_message", return_value=None),
        ):
            with pytest.raises(DisplayNotConnectedError, match="Handshake timed out"):
                ReadyHandshake.receive(client, "silent-display", 1)
            assert client.fileno() == -1

    @pytest.mark.parametrize("version", ["0.1", "0.2", "0.3", "0.4"])
    def test_an_old_display_logs_an_error_with_the_restart_action(
        self, caplog: pytest.LogCaptureFixture, version: str
    ) -> None:
        client, display = socket.socketpair()
        with client, display:
            send_message(display, ReadyMessage(version=version))
            with pytest.raises(DisplayNotConnectedError, match="lux display restart"):
                ReadyHandshake.receive(client, "old-display", 1)
            assert client.fileno() == -1
        assert any(
            r.levelname == "ERROR" and "`lux display restart`" in r.message
            for r in caplog.records
        )


_DISPLAY = "Run `lux display restart` on the Display's host."
_HUB = "Run `lux hub restart` on the Hub's host."
_BOTH = f"{_DISPLAY} If that does not help: {_HUB}"


class TestTheRefusalNamesTheOlderSide:
    @staticmethod
    def _refusal(frame: dict[str, object]) -> str:
        client, display = socket.socketpair()
        with client, display:
            display.sendall(encode_frame(frame))
            with pytest.raises(DisplayRefusedError) as caught:
                ReadyHandshake.receive(client, "other-display", 1)
            assert client.fileno() == -1
        return str(caught.value)

    def _refused_version(self, version: object) -> str:
        return self._refusal({"type": "ready", "version": version})

    @pytest.mark.parametrize("version", ["0.9", "0.10", "0.2", "0.12"])
    def test_an_older_display_is_the_one_to_restart(self, version: str) -> None:
        assert self._refused_version(version) == (
            f"{_DISPLAY} The Display speaks protocol {version}; "
            f"the Hub speaks {PROTOCOL_VERSION}."
        )

    @pytest.mark.parametrize("version", ["0.99", "0.100", "1.0"])
    def test_an_older_hub_is_the_one_to_restart(self, version: str) -> None:
        assert self._refused_version(version) == (
            f"{_HUB} The Display speaks protocol {version}; "
            f"the Hub speaks {PROTOCOL_VERSION}."
        )

    def test_versions_compare_as_numbers(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("punt_lux.hub.ready_handshake.PROTOCOL_VERSION", "0.9")
        assert self._refused_version("0.10").startswith(_HUB)
        monkeypatch.setattr("punt_lux.hub.ready_handshake.PROTOCOL_VERSION", "0.10")
        assert self._refused_version("0.9").startswith(_DISPLAY)

    @pytest.mark.parametrize(
        "version", ["", "beta", "0.", "0.1x", "\u0661.0", "9" * 5000, None, 11, ["0.1"]]
    )
    def test_an_unreadable_version_names_both_sides(self, version: object) -> None:
        refusal = self._refused_version(version)
        assert refusal.startswith(f"{_BOTH} The Display sent no readable protocol ")
        assert refusal.endswith(f"the Hub speaks {PROTOCOL_VERSION}.")
        assert len(refusal) < 300

    def test_another_message_kind_is_not_called_a_version(self) -> None:
        assert self._refusal({"type": "pong"}) == (
            f"{_BOTH} The Display opened with a PongMessage, not a ReadyMessage."
        )

    def test_an_unknown_message_kind_is_reported_as_a_refusal(self) -> None:
        refusal = self._refusal({"type": "greeting"})
        assert refusal.startswith(f"{_BOTH} malformed Ready frame from other-display")
        assert "'greeting'" in refusal


class TestAMalformedReady:
    def test_a_frame_the_wire_cannot_decode_is_a_display_not_connected(self) -> None:
        """A Display speaking garbage is not serving: the one expected ValueError."""
        client, display = socket.socketpair()
        with (
            client,
            display,
            patch(
                "punt_lux.hub.ready_handshake.recv_message",
                side_effect=ValueError("frame too large"),
            ),
        ):
            with pytest.raises(DisplayNotConnectedError, match="malformed Ready") as e:
                ReadyHandshake.receive(client, "garbled-display", 1)
            assert isinstance(e.value.__cause__, ValueError)
            assert client.fileno() == -1
