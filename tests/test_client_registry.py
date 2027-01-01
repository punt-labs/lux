"""``ClientRegistry`` — the one connect, and the DES-068 connect hook.

``_connect_and_reconcile`` is the one choke point every fresh low-level
connect passes through (DES-068): it sends the manifest and marks the
Hub's live scenes (and the menu) dirty on whatever replicator is
attached, so a display that only just learned what the Hub holds also
gets repainted, not just told.
"""

from __future__ import annotations

import inspect
import threading
import time
from typing import TYPE_CHECKING, Self

import pytest

from punt_lux.hub import clients
from punt_lux.hub.clients import ClientRegistry
from punt_lux.hub.display_not_connected import DisplayNotConnectedError
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.hub.peripherals import DISPLAY, peripherals
from punt_lux.hub.reconnect_wait import ReconnectWait
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.service.display_paths import DisplayPaths
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.scope import Scope

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from punt_lux.hub.display_dialer import DisplayDialer


class _FakeClient:
    """Records connect / close / start_listener / send_manifest calls.

    ``is_connected`` tracks real connect/close state, not just a cumulative
    call count: ``close()`` must flip it back to ``False`` the way the real
    ``DisplayLink`` does, so a test can prove a forced close after a partial
    connect makes the *next* ``asks()`` reconnect rather than treat a
    half-connected link (handshake done, manifest never landed) as healthy.
    ``connect_calls``/``close_calls`` stay separate cumulative counters for
    assertions on how many attempts actually happened.
    """

    connect_calls: int
    close_calls: int
    start_listener_calls: int
    manifests_sent: list[tuple[str, ...]]
    connect_timeouts: list[float | None]
    fallbacks: list[object]
    _connected: bool
    _fail_send_manifest_once: bool

    def __new__(cls, *, fail_send_manifest_once: bool = False) -> Self:
        self = super().__new__(cls)
        self.connect_calls = 0
        self.close_calls = 0
        self.start_listener_calls = 0
        self.manifests_sent = []
        self.connect_timeouts = []
        self.fallbacks = []
        self._connected = False
        self._fail_send_manifest_once = fail_send_manifest_once
        return self

    @property
    def events(self) -> _FakeClient:
        """The push port: this fake is its own."""
        return self

    def connect(self, *, listen: bool = False) -> None:
        self.connect_calls += 1
        self._connected = True
        if listen:
            self.start_listener_calls += 1

    def open_as_hub(
        self,
        manifest: Callable[[], Sequence[str]],
        connect_timeout: float | None = None,
    ) -> tuple[str, ...]:
        """Connect with a reader, then write the manifest: it fails once if told to."""
        self.connect_timeouts.append(connect_timeout)
        self.connect(listen=True)
        scene_ids = tuple(manifest())
        if self._fail_send_manifest_once:
            self._fail_send_manifest_once = False
            self.close()
            err = "simulated manifest send failure"
            raise BrokenPipeError(err)
        self.manifests_sent.append(scene_ids)
        return scene_ids

    def close(self) -> None:
        self.close_calls += 1
        self._connected = False

    @property
    def desk(self) -> _FakeClient:
        """The request desk: this fake is its own."""
        return self

    def asks(self) -> _FakeClient:
        """The ask port: this fake is its own."""
        return self

    def set_fallback_handler(self, handler: object) -> None:
        """Record the handler the registry wires when it makes the client."""
        self.fallbacks.append(handler)

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def listener_active(self) -> bool:
        return self.start_listener_calls > 0


class _FakeMarker:
    """Records dirty marks the connect hook makes."""

    scenes_marked: list[SceneId]
    menu_marks: int
    __slots__ = ("menu_marks", "scenes_marked")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.scenes_marked = []
        self.menu_marks = 0
        return self

    def mark_dirty(self, scene_id: SceneId) -> None:
        self.scenes_marked.append(scene_id)

    def mark_menus(self) -> None:
        self.menu_marks += 1


def _install_client(registry: ClientRegistry, fake: _FakeClient) -> None:
    """Plant ``fake`` into ``registry`` as the link its ``asks`` connects."""
    registry._client = fake  # type: ignore[assignment]  # test-only duck type


class TestTheClientIsMadeOnce:
    """The registry makes its link on first use, and wires the fallback then."""

    def test_the_hub_dispatch_is_the_fallback_exactly_once_however_often_asked(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake = _FakeClient()

        from punt_lux.hub import hub_display

        def make_link(
            _dialer: DisplayDialer, *, connected: Callable[[str], None]
        ) -> _FakeClient:
            assert connected == hub_display.rooms.connected
            return fake

        monkeypatch.setattr(clients, "DisplayLink", make_link)
        registry = ClientRegistry()

        registry.asks()
        registry.asks()

        assert fake.fallbacks == [HubInteractionDispatch.dispatch]


class TestConnectAndReconcile:
    """``asks()``'s lazy connect runs through the same choke point as reconnect."""

    def test_get_sends_the_manifest_on_a_fresh_connect(self) -> None:
        registry = ClientRegistry()
        fake = _FakeClient()
        _install_client(registry, fake)

        registry.asks()

        assert fake.connect_calls == 1
        assert fake.manifests_sent == [()]

    def test_get_marks_the_marker_dirty_on_a_fresh_connect(self) -> None:
        registry = ClientRegistry()
        marker = _FakeMarker()
        registry.attach_replicator(marker)
        fake = _FakeClient()
        _install_client(registry, fake)

        registry.asks()

        assert marker.menu_marks == 1
        assert marker.scenes_marked == []  # nothing live in a fresh HubDisplay

    def test_get_does_not_reconnect_when_already_connected(self) -> None:
        registry = ClientRegistry()
        fake = _FakeClient()
        _install_client(registry, fake)
        fake.connect()  # already connected, and cleanly so

        registry.asks()

        assert fake.connect_calls == 1  # unchanged — no fresh connect ran
        assert fake.manifests_sent == []

    def test_null_marker_is_the_default_before_attach(self) -> None:
        """A registry with no replicator wired in still connects safely."""
        registry = ClientRegistry()
        fake = _FakeClient()
        _install_client(registry, fake)

        registry.asks()  # must not raise despite no attach_replicator call

        assert fake.manifests_sent == [()]

    def test_a_manifest_send_failure_after_connect_force_closes_the_link(self) -> None:
        """A half-connected link must not look healthy to the fresh-connect gate.

        ``connect()`` can succeed while ``send_manifest()`` then fails -- without
        forcing a close, ``is_connected`` would stay ``True`` and every later
        ``asks()`` would skip reconciliation entirely, silently dropping every
        live scene's re-mark along with the manifest itself.
        """
        registry = ClientRegistry()
        fake = _FakeClient(fail_send_manifest_once=True)
        _install_client(registry, fake)

        with pytest.raises(BrokenPipeError):
            registry.asks()

        assert fake.is_connected is False  # forced closed, not half-connected
        assert fake.close_calls == 1

    def test_a_manifest_send_failure_is_retried_by_the_next_get(self) -> None:
        """The next ``asks()`` must see a disconnected link and reconcile again."""
        registry = ClientRegistry()
        fake = _FakeClient(fail_send_manifest_once=True)
        _install_client(registry, fake)

        with pytest.raises(BrokenPipeError):
            registry.asks()  # connect succeeds, send_manifest fails, link closed

        registry.asks()  # must reconnect from scratch, not skip reconciliation

        assert fake.connect_calls == 2  # the failed attempt, then the retry
        assert fake.manifests_sent == [()]  # the retry's manifest actually landed


def test_the_composition_root_wires_client_registry_to_the_real_replicator() -> None:
    """``replicator_instance`` attaches itself at import time, not left null.

    The production Display endpoint is registered before
    ``hub_replicator`` exists; this proves the bootstrap gap actually closes,
    not just that ``attach_replicator`` works when called directly.
    """
    from punt_lux.hub.replicator_instance import hub_replicator

    endpoint = peripherals.require(DISPLAY)
    assert isinstance(endpoint, ClientRegistry)
    assert endpoint._marker is hub_replicator  # test-only introspection


def test_reconcile_reads_live_scene_ids_so_quarantined_scenes_never_leak(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The reconcile boundary must use the FILTERED read, not the introspection one.

    Test-gap 7: production has two independent quarantine filters — one at the
    reconcile boundary (``hub_display.live_scene_ids()``) and one at the
    send-time boundary (``HubReplicator._attempt``). A bug in the first is
    masked by the second, so no scene-level test catches it. This test
    monkeypatches ``hub_display.all_scene_ids`` to *raise* — asserting the
    reconcile never touches the introspection-only read — and checks that the
    quarantined scene does not appear in the marks the reconcile fired.
    """
    from punt_lux.hub import hub_display, hub_lifecycle
    from punt_lux.hub.clients import ClientRegistry
    from punt_lux.hub.quarantine_record import QuarantineRecord
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.elements.text import TextElement

    conn = ConnectionId("reconcile-boundary-conn")
    kept = SceneId("reconcile-kept")
    poison = SceneId("reconcile-poison")
    original_all = hub_display.all_scene_ids

    def raise_if_called() -> tuple[SceneId, ...]:
        msg = "reconcile must not read all_scene_ids — it must read live_scene_ids"
        raise AssertionError(msg)

    monkeypatch.setattr(hub_display, "all_scene_ids", raise_if_called)
    hub_lifecycle.arrive(conn, UNOBSERVED)
    hub_display.replace_scene(
        Scope.in_process(conn), kept, [TextElement(id="k", content="ok")]
    )
    hub_display.replace_scene(
        Scope.in_process(conn), poison, [TextElement(id="p", content="ok")]
    )
    hub_display.quarantine(poison, QuarantineRecord(death_count=2, last_death_at=1.0))

    registry = ClientRegistry()
    marker = _FakeMarker()
    registry.attach_replicator(marker)
    fake = _FakeClient()
    _install_client(registry, fake)

    try:
        registry.asks()  # runs _connect_and_reconcile
        assert kept in marker.scenes_marked
        assert poison not in marker.scenes_marked
        assert poison not in fake.manifests_sent[0]
    finally:
        monkeypatch.setattr(hub_display, "all_scene_ids", original_all)
        hub_display.replace_scene(Scope.in_process(conn), kept, ())  # cleanup
        hub_display.replace_scene(Scope.in_process(conn), poison, ())
        hub_lifecycle.depart(conn)


# -- DisplayLinkage: is_connected / wait_for_reconnect (design §6.3, §9) -----


def test_is_connected_is_false_with_no_client_and_no_io() -> None:
    registry = ClientRegistry()
    assert registry.is_connected is False


def test_is_connected_is_false_before_any_connect() -> None:
    registry = ClientRegistry()
    fake = _FakeClient()
    _install_client(registry, fake)
    assert registry.is_connected is False


def test_is_connected_is_true_once_the_client_connects() -> None:
    registry = ClientRegistry()
    fake = _FakeClient()
    _install_client(registry, fake)
    fake.connect()
    assert registry.is_connected is True


def test_is_connected_is_false_again_once_closed() -> None:
    registry = ClientRegistry()
    fake = _FakeClient()
    _install_client(registry, fake)
    fake.connect()
    fake.close()
    assert registry.is_connected is False


def test_get_advances_the_generation_only_on_a_not_connected_to_connected_edge() -> (
    None
):
    """Fires once per genuine reconnect, never on an already-connected asks()."""
    registry = ClientRegistry()
    fake = _FakeClient()
    _install_client(registry, fake)
    since_gen = registry.reconnects.reconnect_generation
    woke: list[bool] = []
    entered = threading.Event()

    def wait() -> None:
        entered.set()
        woke.append(
            registry.reconnects.wait_for_reconnect(ReconnectWait(since_gen, 2.0))
        )

    waiter = threading.Thread(target=wait)
    waiter.start()
    assert entered.wait(2.0)
    registry.asks()  # the fresh connect: not-connected -> connected, wakes the waiter
    waiter.join(timeout=2.0)
    assert woke == [True]
    connected_gen = registry.reconnects.reconnect_generation
    assert connected_gen > since_gen

    registry.asks()  # already connected: no edge, generation unchanged
    assert registry.reconnects.reconnect_generation == connected_gen
    assert (
        registry.reconnects.wait_for_reconnect(ReconnectWait(connected_gen, 0.05))
        is False
    )


def test_a_reconnect_landing_in_the_get_to_wait_gap_is_not_lost() -> None:
    """The exact race Bugbot/Copilot found: a liveness probe's reconnect
    landing AFTER the caller's own failed dial but BEFORE it calls
    ``wait_for_reconnect`` must still be seen -- because ``since_gen`` is
    snapshotted BEFORE the dial attempt (not after catching its failure),
    the racing reconnect always advances the generation past the snapshot.
    The wait returns True at once, not after the full backoff -- unlike a
    bare ``Event``'s clear-before-wait, which can still drop a set landing
    in that exact gap.
    """
    registry = ClientRegistry()
    fake = _FakeClient()
    _install_client(registry, fake)

    since_gen = (
        registry.reconnects.reconnect_generation
    )  # snapshot BEFORE the "dial attempt"
    racing_connect_done = threading.Event()

    def racing_reconnect() -> None:
        registry.asks()  # e.g. a liveness probe reconnecting concurrently
        racing_connect_done.set()

    threading.Thread(target=racing_reconnect).start()
    assert racing_connect_done.wait(2.0)  # the race resolves before we wait

    started = time.monotonic()
    woke = registry.reconnects.wait_for_reconnect(ReconnectWait(since_gen, 5.0))
    elapsed = time.monotonic() - started

    assert woke is True
    assert elapsed < 0.5  # promptly detected, not after the full 5s "backoff"


def test_a_wait_snapshotted_after_its_own_connect_waits_out_its_own_timeout() -> None:
    """A caller that snapshots ``since_gen`` AFTER a connect it already knows
    about correctly waits out its own timeout for the NEXT edge -- there is
    no notion of a "stale" wake left to leak forward, because the caller's
    snapshot IS the reference point, not a shared sticky flag."""
    registry = ClientRegistry()
    fake = _FakeClient()
    _install_client(registry, fake)

    registry.asks()  # not-connected -> connected
    since_gen = (
        registry.reconnects.reconnect_generation
    )  # snapshotted AFTER that connect

    started = time.monotonic()
    assert (
        registry.reconnects.wait_for_reconnect(ReconnectWait(since_gen, 0.2)) is False
    )
    assert time.monotonic() - started >= 0.2  # genuinely waited for a NEW edge


def test_wait_for_reconnect_wakes_promptly_on_a_concurrent_connect() -> None:
    """A waiter parked on a 60s timeout wakes in well under a second."""
    registry = ClientRegistry()
    fake = _FakeClient()
    _install_client(registry, fake)
    since_gen = registry.reconnects.reconnect_generation
    woke: list[bool] = []
    entered = threading.Event()

    def wait() -> None:
        entered.set()
        woke.append(
            registry.reconnects.wait_for_reconnect(ReconnectWait(since_gen, 60.0))
        )

    waiter = threading.Thread(target=wait)
    waiter.start()
    assert entered.wait(2.0)
    registry.asks()  # the connect that should wake the waiter
    waiter.join(timeout=2.0)

    assert not waiter.is_alive()
    assert woke == [True]  # woke early, not by the 60s timeout


def test_wait_for_reconnect_does_not_hold_the_registry_lock() -> None:
    """A concurrent asks() must complete while a wait is in flight (I8)."""
    registry = ClientRegistry()
    fake = _FakeClient()
    _install_client(registry, fake)
    done = threading.Event()

    waiter = threading.Thread(
        target=registry.reconnects.wait_for_reconnect, args=(ReconnectWait(0, 0.5),)
    )
    waiter.start()

    def call_get() -> None:
        registry.asks()
        done.set()

    getter = threading.Thread(target=call_get)
    getter.start()
    getter.join(timeout=2.0)

    assert done.is_set(), "asks() blocked behind a lock the wait should not hold"
    waiter.join(timeout=2.0)


def test_request_stop_wakes_a_parked_wait_for_reconnect_promptly() -> None:
    """A stop must not be trapped behind the (up to 120s) disconnected
    backoff: a waiter parked on a long timeout wakes as soon as
    ``request_stop`` is called, not once that timeout elapses."""
    registry = ClientRegistry()
    woke: list[bool] = []
    entered = threading.Event()

    def wait() -> None:
        entered.set()
        woke.append(registry.reconnects.wait_for_reconnect(ReconnectWait(0, 120.0)))

    waiter = threading.Thread(target=wait)
    waiter.start()
    assert entered.wait(2.0)

    started = time.monotonic()
    registry.reconnects.request_stop()
    waiter.join(timeout=2.0)
    elapsed = time.monotonic() - started

    assert not waiter.is_alive()
    assert woke == [True]  # woke on the stop, not the 120s timeout
    assert elapsed < 2.0


def test_request_stop_is_a_no_op_for_a_registry_with_no_parked_waiter() -> None:
    """Calling it early (before any wait) must not raise -- latches quietly."""
    registry = ClientRegistry()
    registry.reconnects.request_stop()
    assert registry.reconnects.wait_for_reconnect(ReconnectWait(0, 5.0)) is True


class TestDropHasNoFormWithoutADial:
    """A drop names the dial that failed; none drops "whatever is current"."""

    def test_the_dial_is_a_required_parameter(self) -> None:
        params = inspect.signature(ClientRegistry.drop).parameters

        assert list(params) == ["self", "dial"]
        assert params["dial"].default is inspect.Parameter.empty

    def test_a_drop_naming_nothing_is_refused(self) -> None:
        registry = ClientRegistry()

        with pytest.raises(TypeError):
            registry.drop()  # type: ignore[call-arg]  # the refusal under test


def test_a_connect_timeout_given_to_asks_reaches_the_dial() -> None:
    registry = ClientRegistry()
    registry.attach_replicator(_FakeMarker())
    fake = _FakeClient()
    _install_client(registry, fake)

    registry.asks(0.7)

    assert fake.connect_timeouts == [0.7]


def test_asks_without_a_connect_timeout_keeps_the_dials_own_default() -> None:
    registry = ClientRegistry()
    registry.attach_replicator(_FakeMarker())
    fake = _FakeClient()
    _install_client(registry, fake)

    registry.asks()

    assert fake.connect_timeouts == [None]


def test_the_hubs_dialer_never_auto_spawns_the_display(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``DisplayPaths.reap_unless`` redials under the spawn lock; auto-spawn would
    take that lock a second time, on a new descriptor, and block on itself."""

    def unexpected_spawn(_paths: DisplayPaths, _timeout: float) -> None:
        pytest.fail("Hub must not spawn a Display when the socket is missing")

    monkeypatch.setattr(DisplayPaths, "ensure", unexpected_spawn)
    monkeypatch.setenv("LUX_SOCKET", "/nonexistent/display.sock")
    registry = ClientRegistry()
    registry.attach_replicator(_FakeMarker())

    with pytest.raises(DisplayNotConnectedError, match="Cannot connect to display"):
        registry.asks()
