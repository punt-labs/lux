"""An app may withdraw a shared topic it never registered itself."""

from __future__ import annotations

import asyncio
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from punt_lux.client.hub_client import LuxHubClient
from punt_lux.client.topic_choices import AppTopics, TopicChoices
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.messages.listen import EventFrame, SubscribeFrame

_APP = ClientIdentity(kind="app", name="choices")


@pytest.fixture
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    return LuxHome.resolve().prepare_root() / f"topics-{_APP.connection_id}.sqlite3"


@pytest.mark.parametrize("existing", [True, False])
def test_refuse_linked_database_for_load_and_edit(
    database: Path, *, existing: bool
) -> None:
    target = database.with_name("other.sqlite3")
    if existing:
        target.write_bytes(b"private")
    database.symlink_to(target)
    store = AppTopics(_APP)
    with pytest.raises(PermissionError, match="linked"):
        store.load()
    with pytest.raises(PermissionError, match="linked"):
        store.change(("a",), ())
    if existing:
        assert target.read_bytes() == b"private"
    else:
        assert not target.exists()


def test_load_translates_sqlite_failure_without_erasing_preferences(
    database: Path, caplog: pytest.LogCaptureFixture
) -> None:
    damaged = b"unreadable private topic names"
    database.write_bytes(damaged)
    with pytest.raises(OSError, match="Cannot read Lux subscription") as caught:
        AppTopics(_APP).load()
    assert isinstance(caught.value.__cause__, sqlite3.DatabaseError)
    assert "Cannot read Lux subscription" in caplog.text
    assert str(database) not in caplog.text
    assert "private topic" not in caplog.text
    assert database.read_bytes() == damaged


def test_existing_choices_and_withdrawals_sync_after_restart(database: Path) -> None:
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("CREATE TABLE topics (name TEXT PRIMARY KEY)")
        db.execute("INSERT INTO topics VALUES ('old')")
    choices = TopicChoices(_APP, local=True)
    assert choices.desired == {"old"}
    choices.change(remove=("shared",))
    frames: list[SubscribeFrame] = []

    class Socket:
        async def send(self, text: str, /) -> None:
            frames.append(SubscribeFrame.model_validate_json(text))

    async def drive() -> None:
        current = TopicChoices(_APP, local=True)
        socket = Socket()
        await current.sync(socket, fresh=True)
        await current.sync(socket)
        choices.change(add=("shared",), remove=("old",))
        await current.sync(socket)
        assert current.accepts("shared")
        assert not current.accepts("old")

    asyncio.run(drive())
    assert frames == [
        SubscribeFrame(topics=("old",), remove=("shared",)),
        SubscribeFrame(topics=("shared",), remove=("old",)),
    ]


def test_only_explicit_withdrawals_suppress_shared_events(database: Path) -> None:
    seen: list[str] = []

    def listener() -> LuxHubClient:
        return LuxHubClient.connect(
            _APP,
            on_callback=lambda _key: None,
            on_event=lambda topic, _payload: seen.append(topic),
        )

    def deliver(client: LuxHubClient, topic: str) -> None:
        asyncio.run(
            client._dispatch(EventFrame(topic=topic, payload={}).model_dump_json())
        )

    client = listener()
    deliver(client, "shared")
    client.unsubscribe("shared")
    deliver(client, "shared")
    deliver(listener(), "shared")
    deliver(listener(), "other")
    assert seen == ["shared", "other"]
    client.subscribe("shared")
    deliver(listener(), "shared")
    assert seen == ["shared", "other", "shared"]
