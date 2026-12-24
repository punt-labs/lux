"""Exercise the database revision check independently of retry timing."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from punt_lux.client.topic_choices import AppTopics
from punt_lux.client.topic_edits import TopicEdits
from punt_lux.wire.model.client_identity import ClientIdentity

if TYPE_CHECKING:
    import pytest


def test_delayed_enable_cannot_overwrite_later_explicit_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    identity = ClientIdentity(kind="app", name="revision-test")
    store = AppTopics(identity)
    pending = TopicEdits()
    pending.record(("a", "b"), (), store.load().revision)
    newer = AppTopics(identity)
    newer.change((), ("a",))
    newer.change(("c",), ())
    saved = store.save(pending)
    assert saved.desired == {"b", "c"}
    assert saved.withdrawn == {"a"}
    assert store.load() == saved


def test_an_edit_updates_only_the_topics_it_names() -> None:
    pending = TopicEdits()
    pending.record(("a", "b"), (), 1)
    pending.record((), ("a",), 2)
    assert pending.topics(enabled=True) == ("b",)
    assert pending.topics(enabled=False) == ("a",)


def test_two_offline_editors_converge_regardless_of_retry_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    for order in ("old-first", "new-first"):
        store = AppTopics(ClientIdentity(kind="app", name=order))
        older, newer = TopicEdits(), TopicEdits()
        base = store.load().revision
        older.record(("off",), ("on",), base)
        newer.record(("on",), ("off",), base)
        first, second = (older, newer) if order == "old-first" else (newer, older)
        store.save(first)
        store.save(second)
        assert store.load().desired == {"on"}
        assert store.load().withdrawn == {"off"}
