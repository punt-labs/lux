"""Slow listeners must leave queue space for consent checkpoints."""

from __future__ import annotations

from punt_lux.hub.scene_outbox import SceneOutbox
from punt_lux.wire.model.messages.scene_notice import SceneNotice, SceneRemoved


def test_burst_queues_one_token_and_keeps_the_last_change_per_scene() -> None:
    outbox = SceneOutbox()
    assert outbox.offer(SceneNotice(scene_id="report", title="First"))
    for i in range(64):
        assert not outbox.offer(SceneRemoved(scene_id=str(i)))
    assert not outbox.offer(SceneRemoved(scene_id="report"))
    latest = SceneNotice(scene_id="report", title="Second")
    assert not outbox.offer(latest)
    changes = outbox.take()
    assert len(changes) == 65
    assert latest in changes
    assert outbox.offer(SceneRemoved(scene_id="report"))
