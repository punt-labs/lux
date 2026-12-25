"""``launcher_add`` and ``launcher_remove`` on a running daemon's own socket."""

from __future__ import annotations

import tempfile
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

import pytest

pytest.importorskip("pyghostty")

from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.replies import FailureReply, Reply, SuccessReply
from punt_lux.wire.stream.session_requests import KillRequest
from tests.pty.conftest import running_daemon
from tests.pty.test_server_live import hello
from tests.pty.wire_client import WireClient

pytestmark = pytest.mark.integration

ON = "allow_runtime_launchers = true\n"


@dataclass(frozen=True)
class Raw:
    """A request as any client of the socket may write it."""

    request_id: int
    fields: Mapping[str, object]

    def to_dict(self) -> dict[str, object]:
        return {"id": self.request_id, **self.fields}

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Raw:
        return cls(int(str(raw["id"])), raw)


class Socket:
    """One greeted connection that numbers its own requests."""

    def __init__(self, path: Path) -> None:
        self.client = WireClient(path)
        self._last = 1
        hello(self.client)

    def next_id(self) -> int:
        self._last += 1
        return self._last

    def ask(self, **fields: object) -> Reply:
        return self.client.request(Raw(self.next_id(), fields))

    def add(self, name: str, command: str = "sleep 30", cwd: str = "") -> Reply:
        return self.ask(op="launcher_add", name=name, command=command, cwd=cwd)

    def remove(self, name: str) -> Reply:
        return self.ask(op="launcher_remove", name=name)

    def names(self) -> object:
        reply = self.ask(op="launcher_ls")
        assert isinstance(reply, SuccessReply), reply
        return reply.result["launchers"]


@pytest.fixture
def control(daemon: Path) -> Iterator[Socket]:
    connection = Socket(daemon)
    try:
        yield connection
    finally:
        connection.client.close()


@pytest.mark.parametrize("text", ["", "allow_runtime_launchers = false\n"])
def test_add_is_refused_while_the_key_is_not_true(
    control: Socket, terminals_file: Path, text: str
) -> None:
    terminals_file.write_text(text)

    reply = control.add("naps")

    assert isinstance(reply, FailureReply), reply
    assert (reply.code, reply.error) == (
        "rejected",
        "runtime launchers are off; set allow_runtime_launchers = true in "
        + terminals_file.as_posix().replace(str(terminals_file.parents[2]), "~"),
    )
    assert control.names() == []


def test_an_added_launcher_starts_until_it_is_removed(
    control: Socket, terminals_file: Path
) -> None:
    terminals_file.write_text(ON)

    added = control.add("naps")
    assert isinstance(added, SuccessReply), added
    assert added.result == {
        "table": '[[launcher]]\nname = "naps"\ncommand = "sleep 30"\n'
    }
    assert control.names() == ["naps"]

    started = control.client.request(NewRequest(control.next_id(), launcher="naps"))
    assert isinstance(started, SuccessReply), started
    session = str(started.result["session"])
    control.client.request(KillRequest(control.next_id(), session))

    assert isinstance(control.remove("naps"), SuccessReply)
    assert control.names() == []


def test_the_key_set_to_false_drops_every_added_launcher(
    control: Socket, terminals_file: Path
) -> None:
    terminals_file.write_text(ON)
    control.add("naps")

    terminals_file.write_text("allow_runtime_launchers = false\n")
    assert control.names() == []

    terminals_file.write_text(ON)
    assert control.names() == []  # dropped, not hidden


def test_a_restarted_daemon_has_forgotten_the_added_launchers() -> None:
    with tempfile.TemporaryDirectory(prefix="lxpty-", dir="/tmp") as root:
        file = Path(root) / "home" / ".punt-labs" / "lux" / "terminals.toml"
        file.parent.mkdir(parents=True)
        file.write_text(ON)
        with running_daemon(Path(root)) as first:
            control = Socket(first)
            control.add("naps")
            assert control.names() == ["naps"]
            control.client.close()
        with running_daemon(Path(root)) as second:
            control = Socket(second)
            assert control.names() == []
            control.client.close()
