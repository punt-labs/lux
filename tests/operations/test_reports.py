"""Exercise durable report restoration, expiry, and serialized user close."""

from __future__ import annotations

import secrets
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.frame_end_outcome import FrameEnded, FrameEndRefused
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.publications import Publications
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.operations.reports import ReportOperations
from punt_lux.operations.scene_listing import SceneListing
from punt_lux.operations.wire_tree import WireTreeDecoder
from punt_lux.wire.model.ids import SceneId

if TYPE_CHECKING:
    from pathlib import Path


def test_publication_is_a_valid_store_key(caplog: pytest.LogCaptureFixture) -> None:
    frame = "report-" + "a" * 32
    assert SceneListing.local_id_of(frame) == frame
    assert frame not in caplog.text


class _Marks:
    def mark_dirty(self, scene_id: SceneId) -> None:
        assert scene_id.startswith("report-")

    def mark_menus(self) -> None:
        pytest.fail("Reports never install menus")


def test_user_close_before_late_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    clock = [0.0]

    def restart() -> ReportOperations:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()), lambda: clock[0])
        operations = ReportOperations(
            factory.display, WireTreeDecoder(hub_element_factory), _Marks()
        )
        operations.restore()
        return operations

    ops = restart()
    elements = [{"kind": "group", "children": [{"kind": "text", "content": 10}]}]
    request = {
        "name": "Sales",
        "request": secrets.token_hex(32),
        "proof": secrets.token_hex(32),
        "elements": elements,
    }
    receipt = ops.publish(request)
    store = Publications(HubPaths().dir)
    before = store.live()
    ops = restart()
    assert store.live() == before
    frame = receipt["frame"]
    scene = SceneId(frame)
    assert ops.display.scene_roots(scene)
    frames = ops.display.frames
    assert isinstance(frames.end_current(frame), FrameEndRefused)
    generation = frames.generation_of(frame)
    refresh = dict(receipt, elements=elements)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with ops.display.write_lock():
            late = pool.submit(ops.publish, refresh)
            assert isinstance(frames.end_frame(frame, scene, generation), FrameEnded)
        with pytest.raises(PermissionError):
            late.result()
    assert store.live() == []
    assert not restart().display.scene_roots(scene)
    with pytest.raises(PermissionError):
        ops.publish(request)
    new = ops.publish(dict(request, request=secrets.token_hex(32)))
    assert new["frame"] != frame
    clock[0] += 2 * 86400
    ops.publish(dict(new, elements=elements))
    clock[0] += 2 * 86400
    assert not frames.expire_due()
    clock[0] += 2 * 86400
    with pytest.raises(PermissionError):
        ops.publish(dict(new, elements=elements))
    assert frames.expire_due() == {SceneId(new["frame"])}
    assert not store.live()
    with pytest.raises(PermissionError):
        restart().publish(dict(new, elements=elements))
