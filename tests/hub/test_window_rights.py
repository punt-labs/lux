"""A batch clear needs the grant for every affected service window."""

from punt_lux.hub.window_rights import WindowRights
from punt_lux.kernel.client_host import UNOBSERVED, ClientHost
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.scope import Scope
from tests.hub.test_launched_controls import Player


class _Listener:
    def wake(self) -> None:
        pass

    def grant_patch(self, scene: str, frame: str, generation: FrameGeneration) -> str:
        return f"{scene}-{generation.serial}"

    def accepts_patch(
        self, scene: str, frame: str, generation: FrameGeneration, key: str
    ) -> bool:
        return key == self.grant_patch(scene, frame, generation)


def test_clear_checks_every_owned_window_before_removing_any() -> None:
    player = Player()
    app = ClientIdentity(kind="app", name="player")
    listener = _Listener()
    player.factory.lifecycle.attach(player.owner, app, listener, UNOBSERVED)
    first = player.show("one")
    second = player.show("two")
    foreign = player.show("three", identity=ClientIdentity(kind="app", name="other"))
    scope = Scope.observed(player.owner, ClientHost("127.0.0.1"))
    store = player.store
    with store.write_lock():
        a = listener.grant_patch("one", first, store.frames.generation_of(first))
        b = listener.grant_patch("two", second, store.frames.generation_of(second))
        partial = WindowRights(store, scope.with_window_keys(a))
        assert partial.frame(first) and partial.clear(first)
        assert not partial.frame(second) and not partial.clear(None)
        both = WindowRights(store, scope.with_window_keys(f"{a},{b}"))
        assert both.clear(None)
        assert not both.frame(foreign)
        assert store.rooms.room_for(scope) is None
    player.factory.lifecycle.depart(player.owner)
    with store.write_lock():
        assert store.rooms.control_listener(scope) is None
