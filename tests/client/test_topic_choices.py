"""An app may withdraw a shared topic it never registered itself."""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

import pytest

from punt_lux.client.hub_client import LuxHubClient
from punt_lux.client.topic_choices import AppTopics, TopicChoices
from punt_lux.client.topic_edits import TopicEdits
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.messages.listen import EventFrame, SubscribeFrame

_APP = ClientIdentity(kind="app", name="choices")


def _listener(seen: list[str]) -> LuxHubClient:
    return LuxHubClient.connect(
        _APP,
        on_callback=lambda _key: None,
        on_event=lambda topic, _payload: seen.append(topic),
    )


def _deliver(client: LuxHubClient, topic: str) -> None:
    asyncio.run(client._dispatch(EventFrame(topic=topic, payload={}).model_dump_json()))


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
    client = _listener(seen)
    _deliver(client, "shared")
    client.unsubscribe("shared")
    _deliver(client, "shared")
    _deliver(_listener(seen), "shared")
    _deliver(_listener(seen), "other")
    assert seen == ["shared", "other"]
    client.subscribe("shared")
    _deliver(_listener(seen), "shared")
    assert seen == ["shared", "other", "shared"]


def test_delivery_observes_another_editor_before_next_renewal(database: Path) -> None:
    seen: list[str] = []
    client = _listener(seen)
    client.subscribe("shared")
    editor = AppTopics(_APP)
    editor.change((), ("shared",))
    _deliver(client, "shared")
    assert seen == []
    assert not client.desired_topics
    editor.change(("shared",), ())
    _deliver(client, "shared")
    assert seen == ["shared"]


def test_locked_save_keeps_latest_intent_and_recovers_offline(
    database: Path, caplog: pytest.LogCaptureFixture
) -> None:
    seen: list[str] = []
    client = _listener(seen)
    client.subscribe("private")
    with closing(sqlite3.connect(database)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        client.unsubscribe("private")
        client.subscribe("added", "cancelled")
        client.unsubscribe("cancelled")
        assert client.desired_topics == {"added"}
        _deliver(client, "private")
        _deliver(client, "cancelled")
        assert seen == []
        assert "restart" in caplog.text.lower()
        assert "private" not in caplog.text
    # No listen loop, sync, new edit or reconnect may be needed to retry.
    for _ in range(200):
        with closing(sqlite3.connect(database)) as db:
            if db.execute("SELECT name FROM topics").fetchall() == [("added",)]:
                assert set(db.execute("SELECT name FROM withdrawn")) == {
                    ("private",),
                    ("cancelled",),
                }
                return
        threading.Event().wait(0.01)
    pytest.fail("pending changes were not committed after the lock cleared")


def test_locked_app_editor_silences_existing_listener_and_retries(
    database: Path,
) -> None:
    seen: list[str] = []
    listener = _listener(seen)
    listener.subscribe("queued")
    with closing(sqlite3.connect(database)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        AppTopics(_APP).change((), ("queued",))
        _deliver(listener, "queued")
        assert not seen
    for _ in range(200):
        if "queued" in AppTopics(_APP).load().withdrawn:
            return
        threading.Event().wait(0.01)
    pytest.fail("the standalone editor lost its pending save")


def test_pending_withdrawal_survives_sync_and_loses_to_newer_edit(
    database: Path,
) -> None:
    choices = TopicChoices(_APP, local=True)
    choices.change(add=("keep", "off"))
    frames: list[SubscribeFrame] = []

    class Socket:
        async def send(self, text: str, /) -> None:
            frames.append(SubscribeFrame.model_validate_json(text))

    socket = Socket()
    asyncio.run(choices.sync(socket, fresh=True))
    with closing(sqlite3.connect(database)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        choices.change(remove=("keep", "off"))
        asyncio.run(choices.sync(socket))
        assert not choices.accepts("off")
        assert frames[-1].remove == ("keep", "off")
    # Commit directly as a separate process, outside the listener's retry queue.
    editor = AppTopics(_APP)
    newer = TopicEdits()
    newer.record(("keep",), (), editor.load().revision)
    editor.save(newer)
    assert choices.accepts("keep")
    for _ in range(200):
        saved = AppTopics(_APP).load()
        if "off" in saved.withdrawn:
            assert saved.desired == {"keep"}
            assert choices.accepts("keep")
            return
        threading.Event().wait(0.01)
    pytest.fail("unrelated topic was lost while resolving a stale retry")
