"""A committed close or expiry must never leave a readable report behind."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.element_index import ElementIndex
from punt_lux.hub.expiry_sweep import ExpirySweep
from punt_lux.hub.frame_end_outcome import FrameEnded
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.publications import Publications, ReportDeniedError
from punt_lux.hub.scene_updates import SceneUpdates
from punt_lux.hub.subtree_remover import SubtreeRemover
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.operations.peer_reads.projection import Projection
from punt_lux.operations.reports import ReportOperations
from punt_lux.operations.wire_tree import WireTreeDecoder
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.room_frames import FrameInspection
from tests.hub.test_room_placement import BLUE
from tests.operations.test_report_atomicity import _deny_commit, _submit
from tests.wire.model.test_expiry_sweep import FakeClock, SpyMarker

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.hub.hub_display import HubDisplay


def _restart(clock: FakeClock) -> ReportOperations:
    display = HubStoreFactory(GraceSetting(GracePeriod.default()), clock).display
    ops = ReportOperations(display, WireTreeDecoder(hub_element_factory), SpyMarker())
    ops.restore()
    return ops


def test_interrupted_cleanup_retries_before_original_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    clock = FakeClock()
    ops = _restart(clock)
    receipt = ops.publish(_submit())
    scene = SceneId(receipt["frame"])
    frames = ops.display.frames
    generation = frames.generation_of(scene)
    root = ElementId("r_0")
    assert ops.display.resolve(scene, root)
    marker = SpyMarker()
    sweep = ExpirySweep(frames, marker)

    def interrupted(index: ElementIndex, sid: SceneId, eid: ElementId) -> None:
        raise RuntimeError("storage unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(ElementIndex, "discard", interrupted)
        with pytest.raises(RuntimeError, match="storage unavailable"):
            frames.end_frame(scene, scene, generation)
        assert sweep.next_wait() == 0
        assert not frames.renewable(scene)
        assert not frames.readable_scenes({scene: generation}).get(scene)
        assert not Publications(HubPaths().dir).live()
    # A queued repaint may send the blank while cleanup is still due. The
    # sweep must finish even when the database subsequently goes offline.
    assert ops.display.reader.snapshot(scene).is_empty
    ops.display.reader.reclaim_if_rootless(scene)
    assert sweep.next_wait() == 0
    with monkeypatch.context() as patch:
        _deny_commit(patch)
        sweep.sweep()
    assert marker.marked == [scene]
    assert frames.seconds_until_next() is None
    with pytest.raises(LookupError):
        ops.display.resolve(scene, root)


def test_persistent_cleanup_backs_off_without_delaying_other_frames(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    clock = FakeClock()
    ops = _restart(clock)
    scene = SceneId(ops.publish(_submit())["frame"])
    frames = ops.display.frames
    generation = frames.generation_of(scene)
    marker = SpyMarker()
    sweep = ExpirySweep(frames, marker)
    attempts: list[SceneId] = []

    def interrupted(index: ElementIndex, sid: SceneId, eid: ElementId) -> None:
        attempts.append(sid)
        raise RuntimeError("storage unavailable")

    clock.advance(4 * 86400)
    with monkeypatch.context() as patch:
        patch.setattr(ElementIndex, "discard", interrupted)
        sweep.sweep()
        assert sweep.next_wait() == 0.25
        initial = len(attempts)
        assert initial > 0
        assert not frames.expire_due()  # Admission cannot hurry revoked storage.
        assert len(attempts) == initial
        other = SceneId("other")
        frames.present(other, ScenePresentation(frame_id=other), 0.125)
        assert sweep.next_wait() == 0.125
        clock.advance(0.125)
        sweep.sweep()
        assert marker.marked == [other]
        assert len(attempts) == initial
        assert sweep.next_wait() == 0.125
        clock.advance(0.125)
        for delay in (0.5, 1, 2, 4, 8, 16, 30, 30):
            before = len(attempts)
            sweep.sweep()
            after = len(attempts)
            assert after > before
            assert frames.seconds_until_next() == delay
            assert not frames.renewable(scene)
            assert not frames.readable_scenes({scene: generation})
            clock.advance(delay / 2)
            sweep.sweep()
            assert len(attempts) == after
            clock.advance(delay / 2)
    sweep.sweep()
    assert marker.marked == [other, scene]
    assert frames.seconds_until_next() is None


def _inject_removal(
    patch: pytest.MonkeyPatch, display: HubDisplay, failure: str
) -> list[SceneId]:
    attempts: list[SceneId] = []

    def broken_observer(remover: SubtreeRemover, sid: SceneId, eid: ElementId) -> None:
        attempts.append(sid)
        raise RuntimeError("observer failed after marking root removed")

    def broken_drop(updates: SceneUpdates, sid: SceneId) -> None:
        attempts.append(sid)
        if failure == "partial":
            heading, _ = display.scene_roots(sid)
            assert isinstance(heading, TextElement)
            heading.mark_removed()
            return
        raise RuntimeError("root removal failed")

    if failure == "observer":
        patch.setattr(SubtreeRemover, "remove_subtree", broken_observer)
    else:
        patch.setattr(SceneUpdates, "drop_scene_roots", broken_drop)
    return attempts


@pytest.mark.parametrize("expiry", [False, True], ids=["close", "expiry"])
@pytest.mark.parametrize("failure", ["raise", "partial", "observer", "commit"])
def test_revoke_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, expiry: bool, failure: str
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    clock = FakeClock()
    ops = _restart(clock)
    request = _submit()
    request["elements"] = [
        {"kind": "text", "content": "heading"},
        {"kind": "group", "children": [{"kind": "text", "content": "private"}]},
    ]
    receipt = ops.publish(request)
    scene = SceneId(receipt["frame"])
    display = ops.display
    frames = display.frames
    generation = frames.generation_of(scene)
    placement = RoomPlacement(
        layout_id="c" * 32, room=BLUE, generation=generation, serial=1, minimized=False
    )
    assert display.rooms.receive(scene, scene, placement)
    source = display.rooms.frame_source()
    reader = Projection(display, lambda: source.outputs(placement.layout_id, BLUE))
    grant = reader.grant()
    assert grant is not None
    (placed,) = grant.frames
    assert display.resolve(scene, ElementId("r_1_0"))
    assert isinstance(reader.inspect(placed.public_id), FrameInspection)
    store = Publications(HubPaths().dir)
    before = store.live()
    if expiry:
        clock.advance(4 * 86400)
    remaining = frames.seconds_until_next()
    marker = SpyMarker()
    sweep = ExpirySweep(frames, marker)

    def end() -> None:
        if expiry:
            sweep.sweep()
            assert marker.marked == [scene]
        else:
            result = frames.end_frame(scene, scene, generation)
            assert isinstance(result, FrameEnded) and result.scenes == {scene}

    with monkeypatch.context() as patch:
        attempts = _inject_removal(patch, display, failure)
        if failure == "commit":
            _deny_commit(patch)
            if expiry:
                sweep.sweep()
                assert not marker.marked
            else:
                with pytest.raises(sqlite3.DatabaseError):
                    end()
        else:
            end()
    if failure == "commit":
        assert not attempts
        assert store.live() == before
        if expiry:
            assert sweep.next_wait() == 0.25
            sweep.sweep()
            assert not marker.marked
            assert store.live() == before
            clock.advance(0.25)
        else:
            assert frames.seconds_until_next() == remaining
        assert len(display.scene_roots(scene)) == 2
        assert frames.renewable(scene) is not expiry
        assert isinstance(reader.inspect(placed.public_id), OpError) is expiry
        end()
    else:
        assert attempts and set(attempts) == {scene}
    assert not store.live()
    assert not frames.renewable(scene)
    assert not frames.readable_scenes(grant.generations()).get(scene)
    assert isinstance(reader.inspect(placed.public_id), OpError)
    assert display.rooms.frame_room(scene) is None
    assert not display.scene_roots(scene)
    assert display.reader.snapshot(scene).is_empty
    assert not display.element_count(scene)
    with pytest.raises(LookupError):
        display.resolve(scene, ElementId("r_1_0"))
    assert frames.seconds_until_next() is None
    for hub in (ops, _restart(clock)):
        assert not hub.display.live_scene_ids()
        with pytest.raises(ReportDeniedError):
            hub.publish(dict(receipt, elements=request["elements"]))
        with pytest.raises(ReportDeniedError):
            hub.publish(request)
