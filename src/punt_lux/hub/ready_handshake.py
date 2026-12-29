"""Receive the Display's Ready frame and enforce the shared wire generation."""

from __future__ import annotations

import logging
import re
import socket
from typing import ClassVar

from punt_lux.hub.display_not_connected import (
    DisplayNotConnectedError,
    DisplayRefusedError,
)
from punt_lux.kernel.peer_text import PeerText
from punt_lux.kernel.tls_residue import TLS_CALL
from punt_lux.wire.model import PROTOCOL_VERSION, ReadyMessage, recv_message
from punt_lux.wire.model.messages.wire_vocabulary import DISPLAY_VOCABULARY

__all__ = ["ReadyHandshake"]

logger = logging.getLogger(__name__)


class ReadyHandshake:
    """Own the Ready-frame boundary, closing incompatible or failed connections."""

    # Each command is run where that process runs, which may be another host.
    _RESTART_DISPLAY: ClassVar[str] = "Run `lux display restart` on the Display's host."
    _RESTART_HUB: ClassVar[str] = "Run `lux hub restart` on the Hub's host."
    _RESTART_EITHER: ClassVar[str] = (
        f"{_RESTART_DISPLAY} If that does not help: {_RESTART_HUB}"
    )
    # Bounded, so a peer cannot send a number too long to convert or to show.
    _DOTTED_NUMBERS: ClassVar[re.Pattern[str]] = re.compile(
        r"[0-9]{1,6}(\.[0-9]{1,6}){1,3}"
    )

    @classmethod
    def receive(
        cls, sock: socket.socket, endpoint: str, connect_timeout: float
    ) -> ReadyMessage:
        """Read a compatible Ready or close the socket and report the failure."""
        try:
            with TLS_CALL:
                ready = recv_message(sock, DISPLAY_VOCABULARY, timeout=connect_timeout)
            if ready is None:
                msg = f"Handshake timed out after {connect_timeout}s at {endpoint}"
                raise DisplayNotConnectedError(msg)
            return cls._require_ready(ready)
        except ValueError as exc:
            # A frame the wire cannot decode: a Display not speaking the protocol,
            # which the Hub treats as not connected, never as a programming error.
            sock.close()
            reason = PeerText(str(exc)).line(200)
            msg = (
                f"{cls._RESTART_EITHER} malformed Ready frame from {endpoint}: {reason}"
            )
            raise DisplayRefusedError(msg) from exc
        except Exception:
            sock.close()
            raise

    @classmethod
    def _require_ready(cls, ready: object) -> ReadyMessage:
        """Refuse incompatible peers before declaring identity or sending scenes."""
        if isinstance(ready, ReadyMessage) and ready.version == PROTOCOL_VERSION:
            return ready
        if isinstance(ready, ReadyMessage):
            level, msg = logging.ERROR, cls._version_refusal(ready.version)
        else:
            level = logging.WARNING
            msg = (
                f"{cls._RESTART_EITHER} The Display opened with a "
                f"{type(ready).__name__}, not a ReadyMessage."
            )
        logger.log(level, "Handshake mismatch: %s", msg)
        raise DisplayRefusedError(msg)

    @classmethod
    def _version_refusal(cls, version: object) -> str:
        """Lead with the command that updates the older side, then name both versions.

        ``version`` is what the peer sent, so it can be any JSON value.
        """
        if not isinstance(version, str) or not cls._DOTTED_NUMBERS.fullmatch(version):
            return (
                f"{cls._RESTART_EITHER} The Display sent no readable protocol "
                f"version; the Hub speaks {PROTOCOL_VERSION}."
            )
        theirs, ours = (
            tuple(int(part) for part in dotted.split("."))
            for dotted in (version, PROTOCOL_VERSION)
        )
        remedy = cls._RESTART_HUB if theirs > ours else cls._RESTART_DISPLAY
        return (
            f"{remedy} The Display speaks protocol {version}; "
            f"the Hub speaks {PROTOCOL_VERSION}."
        )
