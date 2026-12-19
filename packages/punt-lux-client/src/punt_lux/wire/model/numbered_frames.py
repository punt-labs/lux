"""NumberedFrames -- one stream of numbered frames, read a frame at a time.

A reader of a numbered stream must answer every frame, so it must never lose the
place of the next one: a body that cannot be decoded is consumed whole, and a frame
declared too large is either discarded as it arrives or ends the stream. The reader
also knows the number the next frame must carry, which is how it can answer a frame
it cannot decode.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.frame_header import HEADER_SIZE, MAX_MESSAGE_SIZE
from punt_lux.wire.model.json_payload import JsonPayload
from punt_lux.wire.model.messages import Message, message_from_dict

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from punt_lux.wire.model.frame_reader import FrameReader
    from punt_lux.wire.model.messages.wire_vocabulary import WireVocabulary

__all__ = [
    "DISCARD_CAP_BYTES",
    "Arrival",
    "Numbered",
    "NumberedFrames",
    "Oversize",
    "Undecodable",
]

logger = logging.getLogger(__name__)

# The most a reader will discard for one oversize frame: past it the peer is cut off.
DISCARD_CAP_BYTES = 64 * 1024 * 1024


@final
@dataclass(frozen=True, slots=True)
class Numbered:
    """A frame that decoded; ``seq`` is the number it declares.

    ``seq`` is ``None`` when the peer sent none, or one that is not an integer,
    so a malformed number cannot make the reader raise.
    """

    seq: int | None  # PY-TS-14 OK: a peer that predates numbering sends none
    message: Message


@final
@dataclass(frozen=True, slots=True)
class Undecodable:
    """A frame consumed whole that was not a message of the stream's vocabulary.

    ``seq`` is the number the frame was owed, which is how it can be answered.
    """

    seq: int
    detail: str


@final
@dataclass(frozen=True, slots=True)
class Oversize:
    """A frame whose header declares more than ``MAX_MESSAGE_SIZE`` bytes.

    ``seq`` is the number the frame was owed. ``discarding`` says the body is being
    dropped as it arrives and the stream stays aligned; otherwise the stream cannot
    be read on.
    """

    seq: int
    length: int
    discarding: bool


type Arrival = Numbered | Undecodable | Oversize


@final
class NumberedFrames:
    """Reads numbered frames off a :class:`FrameReader` and counts them."""

    _reader: FrameReader
    _vocabulary: WireVocabulary
    _expected: int  # the number the next frame must carry
    _discarding: int  # body bytes of an oversize frame still to be dropped
    __slots__ = ("_discarding", "_expected", "_reader", "_vocabulary")

    def __new__(cls, reader: FrameReader, vocabulary: WireVocabulary) -> Self:
        self = super().__new__(cls)
        self._reader = reader
        self._vocabulary = vocabulary
        self._expected = 1
        self._discarding = 0
        return self

    @property
    def expected(self) -> int:
        """The number the next frame must carry."""
        return self._expected

    def admit(self, seq: int | None) -> bool:  # PY-TS-14 OK: see Numbered.seq
        """Count a decoded frame; whether ``seq`` was the number it must carry."""
        if seq != self._expected:
            return False
        self._expected += 1
        return True

    def arrivals(self, may_discard: Callable[[], bool]) -> Iterator[Arrival]:
        """Yield each frame the buffer completes, consuming it as it is yielded.

        ``may_discard`` is asked when an oversize frame arrives, and lets one of at
        most ``DISCARD_CAP_BYTES`` be dropped, as its bytes arrive and without
        waiting for them, instead of ending the stream. A frame that is dropped or
        cannot be decoded counts as the number it was owed.
        """
        if self._discarding:
            self._discarding -= self._reader.discard(self._discarding)
            if self._discarding:
                return
        while (length := self._reader.declared_length()) is not None:
            if length > MAX_MESSAGE_SIZE:
                owed = self._expected
                discarding = may_discard() and length <= DISCARD_CAP_BYTES
                if discarding:
                    self._begin_discard(length)
                yield Oversize(owed, length, discarding)
                if not discarding or self._discarding:
                    return
                continue
            body = self._reader.pop_body()
            if body is None:
                return
            yield self._decoded(body)

    def _begin_discard(self, length: int) -> None:
        self._reader.discard(HEADER_SIZE)
        self._expected += 1
        self._discarding = length
        self._discarding -= self._reader.discard(length)

    def _decoded(self, body: bytes) -> Arrival:
        try:
            raw = JsonPayload(body).as_object()
            self._vocabulary.require(raw.get("type"))
            message = message_from_dict(raw)
        except ProgrammerError:
            raise
        except Exception as exc:  # wire boundary: any decoder failure
            logger.warning("undecodable frame: %s", type(exc).__name__, exc_info=exc)
            owed = self._expected
            self._expected += 1
            return Undecodable(owed, type(exc).__name__)
        seq = raw.get("seq")
        number = seq if isinstance(seq, int) and not isinstance(seq, bool) else None
        return Numbered(number, message)
