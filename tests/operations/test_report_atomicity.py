"""Report replacement must survive an install or SQLite commit failure intact."""

from __future__ import annotations

import secrets
import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.publications import Publications
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.operations.reports import ReportOperations
from punt_lux.operations.wire_tree import WireTreeDecoder
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import SceneId

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.hub.publications import Report


def _submit() -> dict[str, object]:
    return {
        "name": "sales",
        "request": secrets.token_hex(32),
        "proof": secrets.token_hex(32),
        "elements": [{"kind": "text", "content": "original"}],
    }


def test_install_rejection_never_renews_durable_report(tmp_path: Path) -> None:
    now = [0.0]
    store = Publications(tmp_path, lambda: now[0])
    receipt = store.publish(_submit())
    before = store.live()
    now[0] += 86400

    def refuse(_: Report) -> None:
        raise RuntimeError("install rejected")

    with pytest.raises(RuntimeError, match="install rejected"):
        store.publish(
            dict(receipt, elements=[{"kind": "text", "content": "wrong"}]),
            install=refuse,
        )
    assert store.live() == before


@dataclass
class _Marker:
    fail: bool = False
    calls: int = 0

    def mark_dirty(self, scene_id: SceneId) -> None:
        self.calls += 1
        if self.fail:
            raise RuntimeError("failed after replacement")

    def mark_menus(self) -> None:
        pytest.fail("unexpected menu change")


def _deny_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    original = Publications._open

    def authorize(action: int, sql: str | None, *_: object) -> int:
        if action == sqlite3.SQLITE_TRANSACTION and sql == "COMMIT":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    def open_db(store: Publications) -> sqlite3.Connection:
        db = original(store)
        db.set_authorizer(authorize)
        return db

    monkeypatch.setattr(Publications, "_open", open_db)


def _text(ops: ReportOperations, scene: SceneId) -> str:
    (root,) = ops.display.scene_roots(scene)
    assert isinstance(root, TextElement)
    return root.content


@pytest.mark.parametrize("failure", ["install", "commit"])
def test_failed_refresh_restores_body_and_both_deadlines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    clock = [0.0]
    marker = _Marker()

    def restart() -> ReportOperations:
        display = HubStoreFactory(
            GraceSetting(GracePeriod.default()), lambda: clock[0]
        ).display
        ops = ReportOperations(display, WireTreeDecoder(hub_element_factory), marker)
        ops.restore()
        return ops

    ops = restart()
    receipt = ops.publish(_submit())
    scene = SceneId(receipt["frame"])
    store = Publications(HubPaths().dir)
    before = store.live()
    frames = ops.display.frames
    generation = frames.generation_of(scene)
    clock[0] += 86400
    remaining = frames.seconds_until_next()
    refresh = dict(receipt, elements=[{"kind": "text", "content": "revised"}])
    with monkeypatch.context() as patch:
        if failure == "commit":
            _deny_commit(patch)
        else:
            marker.fail = True
        expected = sqlite3.DatabaseError if failure == "commit" else RuntimeError
        with pytest.raises(expected):
            ops.publish(refresh)
    marker.fail = False
    assert marker.calls == 2
    assert _text(ops, scene) == "original"
    assert frames.seconds_until_next() == remaining
    assert frames.generation_of(scene) == generation
    assert store.live() == before
    assert _text(restart(), scene) == "original"
    assert store.live() == before
    assert ops.publish(refresh) == {}
    assert _text(ops, scene) == "revised"


def test_failed_first_commit_leaves_no_visible_report_or_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    display = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    marker = _Marker()
    ops = ReportOperations(display, WireTreeDecoder(hub_element_factory), marker)
    ops.restore()
    request = _submit()
    with monkeypatch.context() as patch:
        _deny_commit(patch)
        with pytest.raises(sqlite3.DatabaseError):
            ops.publish(request)
    assert marker.calls == 1
    assert not display.live_scene_ids()
    assert display.frames.seconds_until_next() is None
    assert not Publications(HubPaths().dir).live()
    receipt = ops.publish(request)
    assert display.live_scene_ids() == (SceneId(receipt["frame"]),)
