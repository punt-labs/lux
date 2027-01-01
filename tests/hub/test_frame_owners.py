"""Resolve frame lifetimes and terminal claims against a private Hub store."""

import pytest

from punt_lux.hub.frame_owners import FrameKey, TerminalClaims
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from tests.hub.test_owed_end_notices import _away
from tests.hub.test_room_placement import SESSION
from tests.hub.test_ws_listen import _CONN, _wired
from tests.rest._fakes import DEFAULT_CONNECTION


def test_publication_name_is_ordinary_inside_a_client_namespace() -> None:
    report = "report-" + "a" * 32
    assert FrameKey(report).publication
    for raw in (report, report[:-1], report + "\n", "\x1fpanel"):
        with pytest.raises(ValueError):
            _ = FrameKey(raw).owner
    assert not FrameKey(report + "\n").publication
    key = FrameKey(ConnectionScopedId.compose(DEFAULT_CONNECTION, report))
    assert not key.publication
    assert key.owner == DEFAULT_CONNECTION


def test_retained_tabs_keep_entry_order_across_a_refresh() -> None:
    wired = _wired()
    first, _, refreshed = _away(wired, ("z", "board"), ("a", "board"), ("z", "board"))
    frames = wired.display.frames
    (kept,) = frames.kept_frames(_CONN)
    assert kept.scene_ids == ("z", "a")
    assert kept.generation == first == refreshed
    assert frames.kept_frames(DEFAULT_CONNECTION) == ()


def test_scene_reference_requires_the_same_owner_and_showing() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    display = store.display
    scope = Scope.in_process(DEFAULT_CONNECTION)
    key = FrameKey(ConnectionScopedId.compose(DEFAULT_CONNECTION, "panel"))
    scene = SceneId(ConnectionScopedId.compose(DEFAULT_CONNECTION, "tab"))
    other = ClientIdentity(kind="cli", name="other").connection_id
    foreign = ConnectionScopedId.compose(other, "tab")
    roots = [TextElement(id="body", content="first")]
    with display.write_lock():
        display.show_scene(
            Scope.in_process(other),
            SceneId(foreign),
            [TextElement(id="other", content="foreign")],
            ScenePresentation(foreign),
        )
        first = display.show_scene(scope, scene, roots, ScenePresentation(key.value))
        assert display.frames.has_content(foreign)
        assert key.live_scene(display.frames, scene, first) == scene
        assert key.live_scene(display.frames, foreign, first) is None
        assert display.frames.remove_frame(key.value) == {scene}
        assert key.live_scene(display.frames, scene, first) is None
        second = display.show_scene(
            scope,
            scene,
            [TextElement(id="next", content="new")],
            ScenePresentation(key.value),
        )
        assert key.live_scene(display.frames, scene, first) is None
        assert key.live_scene(display.frames, scene, second) == scene


def test_terminal_claim_requires_both_the_daemon_and_matching_root() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    claims = TerminalClaims(store.display, store.clients)
    daemon = ClientIdentity.terminal_daemon(30)
    ordinary = ClientIdentity(kind="cli", name="shell")

    def show(identity: ClientIdentity, session: str) -> str:
        owner = identity.connection_id
        store.lifecycle.identify(owner, identity, UNOBSERVED)
        frame = ConnectionScopedId.compose(owner, "terminal-" + SESSION)
        store.display.show_scene(
            Scope.in_process(owner),
            SceneId(frame),
            [TerminalElement(id="shell", session=session)],
            ScenePresentation(frame),
        )
        return frame

    with store.display.write_lock():
        show(ordinary, SESSION)
        show(daemon, "0a1b2c3d.2")
        assert claims.matching(SESSION) == []
        current = show(daemon, SESSION)
        assert claims.matching(SESSION) == [current]
        store.display.frames.end_current(current)
        assert claims.matching(SESSION) == []
