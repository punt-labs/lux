"""Exercise the store's scene notices without a socket or Display."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.subtree_installer import SubtreeInstaller
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.messages.scene_notice import SceneNotice, SceneRemoved
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope


class _Listener:
    def __init__(self) -> None:
        self.changes: list[SceneNotice | SceneRemoved] = []

    def scene_changed(self, notice: SceneNotice | SceneRemoved) -> None:
        self.changes.append(notice)

    def wake(self) -> None:
        pytest.fail("Scene changes must never wake an agent")


def test_replacement_reports_only_the_final_title_and_eviction_reports_once() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), hub=Hub())
    listener = _Listener()
    owner = ConnectionId("owner")
    factory.lifecycle.attach(
        owner, ClientIdentity(kind="mcp-session", name="test"), listener, UNOBSERVED
    )
    frame = ConnectionScopedId.compose(owner, "frame")
    scene = SceneId(ConnectionScopedId.compose(owner, "demo"))
    for title in ("First", "Second"):
        factory.display.show_scene(
            Scope.in_process(owner),
            scene,
            [TextElement(id="text", content="private")],
            ScenePresentation(frame, title),
        )
    factory.display.frames.remove_frame(frame)
    factory.display.frames.remove_frame(frame)
    assert listener.changes == [
        SceneNotice(scene_id="demo", title="First"),
        SceneNotice(scene_id="demo", title="Second"),
        SceneRemoved(scene_id="demo"),
    ]


def test_failed_replacement_clears_the_evicted_title_and_allows_recovery() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), hub=Hub())
    listener = _Listener()
    owner = ConnectionId("owner")
    factory.lifecycle.attach(
        owner, ClientIdentity(kind="mcp-session", name="test"), listener, UNOBSERVED
    )
    scene = SceneId(ConnectionScopedId.compose(owner, "demo"))

    def show(title: str) -> None:
        factory.display.show_scene(
            Scope.in_process(owner),
            scene,
            [TextElement(id="text", content="test")],
            ScenePresentation(ConnectionScopedId.compose(owner, "frame"), title),
        )

    show("Original")
    with (
        patch.object(SubtreeInstaller, "install", side_effect=RuntimeError("failed")),
        pytest.raises(RuntimeError, match="failed"),
    ):
        show("Rejected")
    assert not factory.display.scene_roots(scene)
    assert listener.changes[-1] == SceneRemoved(scene_id="demo")
    show("Recovered")
    assert listener.changes[2:] == [SceneNotice(scene_id="demo", title="Recovered")]


def test_unscoped_and_departed_scenes_have_no_listener() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()), hub=Hub())
    listener = _Listener()
    owner = ConnectionId("owner")
    factory.lifecycle.attach(
        owner, ClientIdentity(kind="mcp-session", name="test"), listener, UNOBSERVED
    )
    for scene in (
        SceneId("unscoped"),
        SceneId(ConnectionScopedId.compose(owner, "demo")),
    ):
        factory.display.show_scene(
            Scope.in_process(owner),
            scene,
            [TextElement(id="text", content="test")],
            ScenePresentation("review"),
        )
        factory.display.frames.remove_frame("review")
        factory.lifecycle.depart(owner)
    assert listener.changes == []
