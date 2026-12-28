"""A session's age survives a hand-over and reaches the viewer that attaches."""

from __future__ import annotations

import json
from unittest.mock import Mock

from punt_lux.pty.record_fields import RecordFields
from punt_lux.pty.session_spec import SessionSpec
from punt_lux.pty.stream_output import StreamPublisher
from punt_lux.pty.viewers import ViewerBindings
from punt_lux.terminal.boot_clock import BootClock
from punt_lux.terminal.output import SessionSnapshot
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.replies import ReplyCodec, SuccessReply


def test_the_birth_time_is_carried_to_new_daemon_code() -> None:
    spec = SessionSpec("t0.1", NewRequest(1), born=BootClock.seconds() - 30.0)

    carried = SessionSpec.from_record(
        RecordFields(json.loads(json.dumps(spec.record())))
    )

    assert carried.born == spec.born
    age = carried.lifetime()["age_s"]
    assert isinstance(age, float)
    assert 30.0 <= age < 90.0


def test_a_record_from_a_daemon_that_kept_no_birth_time_tells_no_age() -> None:
    record = SessionSpec("t0.1", NewRequest(1)).record()
    del record["born"]

    assert SessionSpec.from_record(RecordFields(record)).lifetime() == {}


def test_the_attach_reply_carries_the_age_when_the_daemon_knows_it() -> None:
    for extra in ({"age_s": 4.5}, {}):
        peer = Mock()
        binding = ViewerBindings().add(peer, "t0.1", 20, 4)
        snapshot = SessionSnapshot("t0.1", 0, 20, 4, "v", b"screen")

        StreamPublisher.attach(
            binding, 1, snapshot, {"ended": False, "exit_code": None, **extra}
        )

        reply = ReplyCodec.decode(peer.queue.call_args.args[0].payload)
        assert isinstance(reply, SuccessReply)
        assert reply.result.get("age_s") == extra.get("age_s")
