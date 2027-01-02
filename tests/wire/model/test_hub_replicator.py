"""HubReplicator — the single-writer send, recovery, clear-first, and liveness.

These drive the real worker thread against a real ``HubDisplay`` store and fake
display ports, so every partition exercises the shipped mechanism rather than a
stub: clear-first ordering (CL3/E1), the two send failures and their recovery
(P3/P4, K, RC), no lost update across respawn (K2/K4/RC3), the torn-read the
store lock prevents (S2), and agent-path liveness while the worker is stuck
sending (P6).
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import TYPE_CHECKING, Literal, Self, cast

import pytest

from punt_lux.hub.batch_sender import BatchSendError
from punt_lux.hub.client_lifecycle import ClientLifecycle
from punt_lux.hub.connection_closed import (
    HubRetiredError,
)
from punt_lux.hub.death_queue import StallBook
from punt_lux.hub.dial_death import DialDeath
from punt_lux.hub.dirty_signal import DrainedBatch
from punt_lux.hub.display_not_connected import DisplayNotConnectedError
from punt_lux.hub.frame_owner_facts import NoFrameOwnerFacts
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_clients import HubClientRegistry
from punt_lux.hub.hub_display import HubDisplay
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.late_display_grace import LATE_VERDICT_LIMIT
from punt_lux.hub.menu_registry import HubMenuRegistry
from punt_lux.hub.reconnect_wait import ReconnectWait
from punt_lux.hub.replicator import (
    _BASE_BACKOFF_SECONDS,
    HubReplicator,
)
from punt_lux.kernel.bounded_send import TornStreamError
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model import CallbackMenuMessage, SceneMessage
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.frame_ownership import FrameOwnership
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.menu_models import Menu, MenuAction
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.session_callback import MenuLeaf
from tests.dial_double import FakeDial, end_fake_dial, fake_dial
from tests.link_access import deaths_of

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.dial_ref import DialRef
    from punt_lux.hub.frame_owner_facts import FrameOwnerFactsReader
    from punt_lux.hub.scene_snapshot import SceneReader
    from punt_lux.wire.model.element import Element as WireElement

_CONN = ConnectionId("repl-conn")

# The one-menu bar the replication tests expect back on the wire, owner-stamped.
_FILE_BAR = [[{"label": "File", "items": [], "owner": "repl-conn"}]]


def _seed(
    store: HubDisplay, lifecycle: ClientLifecycle, scene: str, content: str = "x"
) -> SceneId:
    """Install one owned root in ``scene`` and record a framed presentation."""
    scene_id = SceneId(scene)
    lifecycle.arrive(_CONN, UNOBSERVED)
    store.replace_scene(
        Scope.in_process(_CONN),
        scene_id,
        [TextElement(id=f"{scene}-root", content=content)],
    )
    store.frames.record(scene_id, ScenePresentation(frame_id=scene))
    return scene_id


class _ProbeView:
    """The ask side of a fake display: a dial of its own, and the sender's answer."""

    _sender: _FakeSender
    __slots__ = ("_sender",)

    def __new__(cls, sender: _FakeSender) -> Self:
        self = super().__new__(cls)
        self._sender = sender
        return self

    @property
    def dial(self) -> DialRef:
        """The dial a probe goes out on, distinct from the one the sends use."""
        return self._sender.probe_dial

    def await_acks(self, timeout: float) -> bool:
        """Answer as the sender does."""
        return self._sender.await_acks(timeout)


class _FakeSender:
    """Records sends; can be armed to fail once or block until released.

    A ``_fail`` exception is raised on the next send and then cleared, so a
    healed connection (after the provider drops it) succeeds — modelling a fresh
    display. ``_gate`` blocks a send until the test releases it, modelling a slow
    send that has not yet hit its time limit.
    """

    shows: list[str]
    frames: list[str | None]
    roots: list[list[WireElement]]
    owner_facts: list[tuple[tuple[str, str], ...] | None]
    scope_labels: list[str | None]
    menus: list[list[dict[str, object]]]
    callback_submenus: list[list[dict[str, object]]]
    timeline: list[str]
    _fail: Exception | None
    _fail_scene: tuple[str, OSError] | None
    _crasher: str | None
    _deferred_dead: bool
    accepts_nothing: bool
    _defer_after: str | None
    _gate: threading.Event | None
    _unacked: set[str]
    _deaths: list[DialDeath]
    _lock: threading.Lock
    _sent: threading.Event
    _entered: threading.Event
    _dial: FakeDial
    _probe_dial: FakeDial
    __slots__ = (
        "_crasher",
        "_deaths",
        "_defer_after",
        "_deferred_dead",
        "_dial",
        "_entered",
        "_fail",
        "_fail_scene",
        "_gate",
        "_lock",
        "_probe_dial",
        "_sent",
        "_unacked",
        "accepts_nothing",
        "callback_submenus",
        "frames",
        "menus",
        "owner_facts",
        "roots",
        "scope_labels",
        "shows",
        "timeline",
    )

    @property
    def probe_dial(self) -> DialRef:
        """The dial the ask port names, apart from the writer's."""
        return self._probe_dial

    def current(self) -> _FakeSender:
        """The writer seat: this fake is its own writer."""
        return self

    @property
    def dial(self) -> DialRef:
        """The dial a failed send names when it asks for the drop."""
        return self._dial

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.accepts_nothing = False
        self.shows = []
        self.frames = []
        self.roots = []
        self.owner_facts = []
        self.scope_labels = []
        self.menus = []
        self.callback_submenus = []
        self.timeline = []
        self._fail = None
        self._fail_scene = None
        self._crasher = None
        self._deferred_dead = False
        self._dial = fake_dial()
        self._probe_dial = fake_dial()
        self._defer_after = None
        self._gate = None
        self._unacked = set()
        self._deaths = []
        self._lock = threading.Lock()
        self._sent = threading.Event()
        self._entered = threading.Event()
        return self

    def die(self) -> None:
        """The display ends the dial: what it still owed is the death's suspects.

        Records the death the production dial leaves, from the scenes this fake was
        sent and has not acked; a dial that owed nothing leaves none. A scene is
        acked by the time the next one is written, as the real display acks in order.
        """
        owed = frozenset(SceneId(scene) for scene in self._unacked)
        self._unacked = set()
        if owed:
            self._deaths.append(DialDeath(owed, "fake", "display"))

    @property
    def stalls(self) -> StallBook:
        """These fakes end no dial as unresponsive, so nothing is ever listed."""
        return StallBook()

    def take(self) -> DialDeath | None:
        """Hand over the oldest recorded death, once."""
        return self._deaths.pop(0) if self._deaths else None

    def put_back(self, death: DialDeath) -> None:
        """Return a death whose charge failed: it is the next one taken."""
        self._deaths.insert(0, death)

    def revive(self) -> None:
        """A fresh display: the dial it died on is gone and nothing is owed."""
        self._deferred_dead = False
        self._unacked = set()

    def arm_failure(self, exc: Exception) -> None:
        """Raise ``exc`` on the next send, then clear it so the retry succeeds.

        Widened to any ``Exception`` so a non-socket error (a generic cycle
        failure) can be armed alongside the two socket errors the recovery heals.
        """
        self._fail = exc

    def fail_on_scene(self, scene_id: str, exc: OSError) -> None:
        """Raise once when a specific scene is sent, leaving other sends clean."""
        self._fail_scene = (scene_id, exc)

    def crash_forever_on(self, scene_id: str) -> None:
        """Raise ``OSError`` every time ``scene_id`` is sent, until quarantined.

        Models a genuinely poison scene: unlike ``fail_on_scene`` (one-shot),
        this never disarms itself — the only way it stops firing is the
        replicator excluding the scene from every future send.
        """
        self._crasher = scene_id

    def crash_after_render(self, scene_id: str) -> None:
        """Model a scene whose SEND succeeds but whose RENDER kills the display.

        The right model for Finding 3: the send returns cleanly (fire-and-forget
        writes to a socket buffer), but the display crashes while processing
        the scene, so the *next* write or probe surfaces the death. Under this
        arming ``send_scene(message)`` records the send and then flips
        ``_deferred_dead`` on; any subsequent send raises OSError and any
        subsequent ``await_acks`` returns False.
        """
        self._defer_after = scene_id

    def block_next(self, gate: threading.Event) -> None:
        self._gate = gate

    def wait_sent(self, timeout: float) -> bool:
        return self._sent.wait(timeout)

    def wait_entered(self, timeout: float) -> bool:
        """Block until a send has entered the guard — a race-free handshake.

        Set the instant the worker reaches the send, before it parks on the
        gate, so a test can act while the worker is provably inside the send
        rather than after a hopeful sleep.
        """
        return self._entered.wait(timeout)

    def _guard(self) -> None:
        self._entered.set()
        if self._gate is not None:
            gate, self._gate = self._gate, None
            gate.wait(timeout=5.0)
        if self._fail is not None:
            exc, self._fail = self._fail, None
            self._ends_dial(exc)
            raise exc

    def _ends_dial(self, exc: Exception) -> None:
        """A socket failure the display caused leaves a death; the Hub's does not."""
        if isinstance(exc, OSError) and not isinstance(exc, HubRetiredError):
            # The dial's own record, as its writer leaves it: a send the deadline cut
            # short is the display not answering, anything else is its end.
            wedged = isinstance(exc, BlockingIOError | TornStreamError)
            end_fake_dial(self._dial, "unresponsive" if wedged else "display")
            self.die()

    def send_scene(self, message: SceneMessage) -> None:
        scene_id = message.id
        self._guard()
        if self._deferred_dead:
            # A previous send left the display dead; every subsequent write
            # sees the broken pipe (Finding 3's deferred-crash model).
            raise OSError(f"display dead; {scene_id!r} write raises EPIPE")
        self._unacked = {scene_id}  # the display acked what came before it
        if self._fail_scene is not None and self._fail_scene[0] == scene_id:
            _, exc = self._fail_scene
            self._fail_scene = None
            self._ends_dial(exc)
            raise exc
        if self._crasher == scene_id:
            self.die()  # the display took the scene and died holding it
            raise OSError(f"{scene_id} crashed the display (again)")
        with self._lock:
            self.shows.append(scene_id)
            self.frames.append(message.frame_id)
            self.roots.append(cast("list[WireElement]", list(message.elements)))
            self.owner_facts.append(message.frame_owner_facts)
            self.scope_labels.append(message.frame_scope_label)
            self.timeline.append(f"show:{scene_id}")
        if self._defer_after == scene_id:
            # The send succeeded, but the display crashes on render — the
            # crash will surface on the next write or probe. Once armed,
            # ``crash_after_render`` fires once.
            self._deferred_dead = True
            self._defer_after = None
            self.die()
        self._sent.set()

    def sent_count(self) -> int:
        """How many scenes have been sent, every record of the last one included.

        The parallel lists grow one after another under ``_lock``; a reader that
        measured ``shows`` without it could see a send whose ``roots`` and
        ``owner_facts`` are not there yet. Taking the lock waits out a send in
        progress, so every index below the count is complete in all of them.
        """
        with self._lock:
            return len(self.shows)

    def set_menu(self, menus: list[dict[str, object]]) -> None:
        self._guard()
        with self._lock:
            self.menus.append(list(menus))
            self.timeline.append("menu")
        self._sent.set()

    def set_callback_menus(self, message: CallbackMenuMessage) -> None:
        with self._lock:
            self.callback_submenus.append(list(message.submenus))

    def await_acks(self, timeout: float) -> bool:
        """Report the scene acked so long as no send has yet blown up.

        Mirrors ``DisplayRequests.await_acks``: crashes surface synchronously through
        ``send_scene`` in this fake (a crasher send raises immediately), so a wait
        *between* sends sees a healthy display right up to the send that actually
        raises. Tests that need to exercise the deferred-crash path (the crash of
        scene N surfacing on N+1's write) set ``_deferred_dead`` via
        ``crash_after_render`` -- the one path where the wait genuinely earns its keep.
        """
        del timeout  # the fake answers instantly; the real link honours it
        return not (self._deferred_dead or self.accepts_nothing)


class _FakeCallbackReader:
    """A CallbackMenuReader returning a fixed set of session-callback submenus."""

    _wire: list[dict[str, object]]
    __slots__ = ("_wire",)

    def __new__(cls, wire: list[dict[str, object]] | None = None) -> Self:
        self = super().__new__(cls)
        self._wire = wire if wire is not None else []
        return self

    def callback_menu_wire(self) -> list[dict[str, object]]:
        return [dict(menu) for menu in self._wire]


class _FakeProvider:
    """Hands out one sender; ``drop`` heals it, modelling a reconnect.

    ``get()`` right after a ``drop()`` mirrors ``ClientRegistry
    ._connect_and_reconcile``'s DES-068 connect-success hook: it is the only
    real collaborator that re-marks every live scene and the menu dirty on a
    fresh connect, and ``SendRecovery`` no longer does this itself (it
    delegates through ``get()``), so the fake must model the side effect or
    the recovery partitions it once proved -- like a mutation landing mid-
    recovery still getting repainted -- would silently stop being exercised.
    An ordinary ``get()`` while already connected has no such effect, so
    ``reconcile`` only fires once per ``drop()``.
    """

    _sender: _FakeSender
    _reconcile: Callable[[], None] | None
    _needs_reconcile: bool
    _unreachable: bool
    _unreachable_after_drop: bool
    _generic_failure: bool
    _gen: int
    _block_until_stop: bool
    _stop_event: threading.Event
    wedged: bool
    stays_serving: bool
    drops: int
    dropped: list[DialRef]
    reconnect_waits: list[float]
    stop_requests: int
    __slots__ = (
        "_block_until_stop",
        "_gen",
        "_generic_failure",
        "_needs_reconcile",
        "_reconcile",
        "_sender",
        "_stop_event",
        "_unreachable",
        "_unreachable_after_drop",
        "dropped",
        "drops",
        "reconnect_waits",
        "stays_serving",
        "stop_requests",
        "wedged",
    )

    def __new__(
        cls, sender: _FakeSender, reconcile: Callable[[], None] | None = None
    ) -> Self:
        self = super().__new__(cls)
        self._sender = sender
        self._reconcile = reconcile
        self._needs_reconcile = False
        self._unreachable = False
        self._unreachable_after_drop = False
        self._generic_failure = False
        self._gen = 0
        self._block_until_stop = False
        self._stop_event = threading.Event()
        self.wedged = False
        self.stays_serving = False
        self.drops = 0
        self.dropped = []
        self.reconnect_waits = []
        self.stop_requests = 0
        return self

    def arm_blocking_reconnect_wait(self) -> None:
        """Make ``wait_for_reconnect`` genuinely block until ``request_stop`` --
        every other test's provider returns instantly (never blocks), so this
        models the real ``ClientRegistry`` only for the one test that needs a
        provably-parked wait."""
        self._block_until_stop = True

    def arm_unreachable(self) -> None:
        """Make every ``get()`` raise ``DisplayNotConnectedError`` — never connected."""
        self._unreachable = True

    def arm_unreachable_after_drop(self) -> None:
        """Make the display unreachable once a dial is dropped: it died, stays down."""
        self._unreachable_after_drop = True

    def heal_unreachable(self) -> None:
        """Stop raising — the next ``get()`` succeeds, like a display returning."""
        was_unreachable = self._unreachable
        self._unreachable = False
        if was_unreachable:
            self._gen += 1

    def arm_generic_runtime_error(self) -> None:
        """Make every ``get()`` raise a plain ``RuntimeError`` -- NOT the dial
        failure -- to prove it is never misclassified as "never connected"."""
        self._generic_failure = True

    @property
    def reconnect_generation(self) -> int:
        return self._gen

    @property
    def stopping(self) -> bool:
        return self._stop_event.is_set()

    def asks(self, connect_timeout: float | None = None) -> _ProbeView:
        if self.wedged:  # a Display that stalled on a push never serves a handshake
            msg = "display serves no handshake"
            raise DisplayNotConnectedError(msg)
        if self._unreachable:
            msg = "no display connected"
            raise DisplayNotConnectedError(msg)
        if self._generic_failure:
            msg = "a connected-then-dropped teardown, not a dial failure"
            raise RuntimeError(msg)
        if self._needs_reconcile:
            self._sender.revive()  # the redial reached a fresh display
            if self._reconcile is not None:
                self._reconcile()
            self._needs_reconcile = False
        return _ProbeView(self._sender)

    @property
    def reconnects(self) -> Self:
        """The reconnect wait: this fake is its own."""
        return self

    def take_deaths(self) -> _FakeSender:
        """The deaths the display left on its dials: the sender holds the queue."""
        return self._sender

    def drop_unresponsive(self, dial: DialRef) -> None:
        """A dial open but silent is the display's end: it leaves its death."""
        self._sender.die()
        self.drop(dial)
        self.wedged = False  # the keepalive's own redial is not a stalled display

    def take_writer(self) -> _FakeSender:
        """The write seat: the sender is its own."""
        return self._sender

    def forgive(self, dial: DialRef) -> None:
        """A late Display's death is withdrawn: these fakes queue none."""

    def drop(self, dial: DialRef) -> None:
        self.drops += 1
        self.dropped.append(dial)
        self._needs_reconcile = True
        self.wedged = dial.ended == "unresponsive" and not self.stays_serving
        if self._unreachable_after_drop:
            self._unreachable = True

    def interruption(
        self, since_gen: int
    ) -> Literal["none", "reconnected", "stopping"]:
        if self._stop_event.is_set():
            return "stopping"
        return "reconnected" if self._gen > since_gen else "none"

    def wait_for_reconnect(self, wait: ReconnectWait) -> bool:
        """Record the wait; instant unless ``arm_blocking_reconnect_wait`` was
        called, in which case it genuinely blocks until ``request_stop``."""
        self.reconnect_waits.append(wait.timeout)
        if self._block_until_stop:
            return self._stop_event.wait(wait.timeout)
        return False

    def request_stop(self) -> None:
        """Wake a blocking ``wait_for_reconnect``, mirroring ``ClientRegistry``."""
        self.stop_requests += 1
        self._stop_event.set()


class _FakeLifecycle:
    """Records reap calls; ``reap`` can be armed to fail.

    The Hub only kills the unresponsive process; the
    display's own service unit respawns it, so there is no ``ensure`` to call
    or to arm a failure on. An armed ``reap`` raises once and then clears,
    modelling a kill that cannot complete on the first try but recovers on a
    retry.
    """

    calls: list[str]
    provider: _FakeProvider | None
    _reap_fail: Exception | None
    __slots__ = ("_reap_fail", "calls", "provider")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.calls = []
        self.provider = None
        self._reap_fail = None
        return self

    def arm_reap_failure(self, exc: Exception) -> None:
        self._reap_fail = exc

    def reap_unless(self, abandon: Callable[[int], bool], timeout: float = 2.0) -> bool:
        """Ask, then kill, as the real reap does under its lock."""
        if abandon(os.getpid()):
            return False
        self.reap(timeout)
        return True

    def reap(self, timeout: float = 2.0) -> None:
        self.calls.append("reap")
        if self.provider is not None:
            self.provider.wedged = False  # the service unit respawned it
        if self._reap_fail is not None:
            exc, self._reap_fail = self._reap_fail, None
            raise exc


@pytest.fixture(autouse=True)
def _no_grace(monkeypatch: pytest.MonkeyPatch) -> None:
    """A Display that serves no handshake counts as gone at the first look."""
    monkeypatch.setattr("punt_lux.hub.late_display_grace.LATE_GRACE_SECONDS", 0.0)


def _replicator(
    store: HubDisplay,
    clients: HubClientRegistry,
    menu_registry: HubMenuRegistry | None = None,
    callback_wire: list[dict[str, object]] | None = None,
    owner_facts: FrameOwnerFactsReader | None = None,
    reader: SceneReader | None = None,
) -> tuple[HubReplicator, _FakeSender, _FakeProvider, _FakeLifecycle]:
    sender = _FakeSender()
    provider = _FakeProvider(sender)
    lifecycle = _FakeLifecycle()
    registry = menu_registry if menu_registry is not None else HubMenuRegistry(clients)
    repl = HubReplicator(
        reader if reader is not None else store.reader,
        registry,
        _FakeCallbackReader(callback_wire),
        provider,
        lifecycle,
        store,  # HubDisplay satisfies QuarantinePort structurally
        owner_facts if owner_facts is not None else NoFrameOwnerFacts(),
    )

    def _reconcile() -> None:
        for scene_id in store.reader.live_scene_ids():
            repl.mark_dirty(scene_id)
        repl.mark_menus()

    lifecycle.provider = provider
    provider._reconcile = _reconcile  # test-only wiring, see _FakeProvider's docstring
    return repl, sender, provider, lifecycle


def test_a_dirty_scene_is_sent_to_the_display() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    repl, sender, _provider, _lifecycle = _replicator(store, clients)
    repl.start()
    try:
        repl.mark_dirty(scene)
        assert sender.wait_sent(2.0)
        assert sender.shows == ["s1"]
    finally:
        repl.stop()


def test_menu_state_is_pushed_from_a_fresh_registry_read() -> None:
    # A menu change is Hub-owned and payload-less: the operation flags it, and this
    # one background writer reads the registry fresh and sends the agent bar.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    lifecycle.arrive(_CONN, UNOBSERVED)
    registry = HubMenuRegistry(clients)
    registry.set_menus(
        _CONN, [Menu(label="File", items=[MenuAction(id="open", label="Open")])]
    )
    repl, sender, _provider, _lifecycle = _replicator(store, clients, registry)
    repl.start()
    try:
        repl.mark_menus()
        assert sender.wait_sent(2.0)
        stamped = MenuLeaf("menu", _CONN, "open").wire_id
        expected = [
            {
                "label": "File",
                "items": [{"label": "Open", "id": stamped}],
                "owner": "repl-conn",
            }
        ]
        assert sender.menus == [expected]
    finally:
        repl.stop()


def test_callback_submenus_are_pushed_on_a_menu_change() -> None:
    # A menu change also re-sends the live Clients menu, read
    # fresh from the session registry beside the agent bar.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    clients = factory.clients
    submenu: dict[str, object] = {
        "label": "voxd",
        "items": [{"label": "Music", "id": "voxd\x1fmusic"}],
    }
    repl, sender, _provider, _lifecycle = _replicator(
        store, clients, callback_wire=[submenu]
    )
    repl.start()
    try:
        repl.mark_menus()
        # wait_sent returns on the first send, which can be the agent bar; the
        # Clients submenus are their own send, so wait for them.
        _wait_until(lambda: sender.callback_submenus == [[submenu]], 5.0)
        assert sender.callback_submenus == [[submenu]]
    finally:
        repl.stop()


def test_a_menu_change_during_a_failed_send_wins_over_the_stale_state() -> None:
    # The recovery-clobber regression, sequenced deterministically with the gate
    # handshake: the first send is held until v2 has landed, then released to
    # fail; recovery re-marks the flag and the next send re-reads the registry, so
    # v2 ships. A drained v1 payload can never be re-pushed — there is no payload.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    lifecycle.arrive(_CONN, UNOBSERVED)
    registry = HubMenuRegistry(clients)
    registry.set_menus(_CONN, [Menu(label="v1", items=[])])
    repl, sender, _provider, _lifecycle = _replicator(store, clients, registry)
    gate = threading.Event()
    sender.block_next(gate)  # the first send parks here
    sender.arm_failure(OSError("EPIPE"))  # and fails once released
    repl.start()
    try:
        repl.mark_menus()
        assert sender.wait_entered(2.0)  # worker is provably inside the first send
        registry.set_menus(_CONN, [Menu(label="v2", items=[])])  # v2 lands mid-hold
        gate.set()  # release -> the first send fails -> recovery re-marks the flag
        assert sender.wait_sent(2.0)
        # The re-read at the next send shipped v2; v1 was never recorded (the send
        # raised before recording it).
        assert [{"label": "v2", "items": [], "owner": "repl-conn"}] in sender.menus
        assert [{"label": "v1", "items": [], "owner": "repl-conn"}] not in sender.menus
    finally:
        repl.stop()


def test_a_scene_only_reap_re_pushes_the_agent_bar() -> None:
    # The headline regression: a reap caused by a scene-only failure must still
    # restore the agent menu bar on the fresh display. The failing batch carried no
    # menu change, and the client handshake replays only the registered World-menu
    # items — never the bar (set_menu) — so the recovery re-marks the menu
    # unconditionally and the respawned display gets the bar re-pushed from a fresh
    # registry read. Without the unconditional re-mark the bar is silently lost
    # until some unrelated menu write.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    registry = HubMenuRegistry(clients)
    registry.set_menus(_CONN, [Menu(label="File", items=[])])
    repl, sender, provider, lifecycle_spy = _replicator(store, clients, registry)
    sender.arm_failure(BlockingIOError())  # the scene send wedges → reap/respawn
    repl.start()
    try:
        repl.mark_dirty(scene)  # scene-only batch: no menu change marked
        # The first send is the armed failure; the repaint and the bar are each
        # their own send after recovery, so wait for both of them.
        _wait_until(lambda: sender.shows == ["s1"] and bool(sender.menus), 5.0)
        assert lifecycle_spy.calls == ["reap"]
        assert provider.drops == 1
        assert sender.shows == ["s1"]  # the scene repainted
        assert sender.menus == _FILE_BAR  # bar restored
    finally:
        repl.stop()


def test_a_wedged_menu_send_is_reaped_and_the_bar_re_delivered() -> None:
    # MN8: the menu push itself raises BlockingIOError — a wedged display on the
    # menu leg. The worker reaps and respawns, re-marks the menu, and re-delivers
    # the bar to the fresh display. This is the wedged/reap counterpart to the
    # dead-peer menu recovery the race test already covers.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    lifecycle.arrive(_CONN, UNOBSERVED)
    registry = HubMenuRegistry(clients)
    registry.set_menus(_CONN, [Menu(label="File", items=[])])
    repl, sender, provider, lifecycle_spy = _replicator(store, clients, registry)
    sender.arm_failure(BlockingIOError())  # set_menu is the first guarded send
    repl.start()
    try:
        repl.mark_menus()  # menu-only batch
        assert sender.wait_sent(3.0)
        for _ in range(200):
            if sender.menus:
                break
            threading.Event().wait(0.01)
        assert lifecycle_spy.calls == ["reap"]
        assert provider.drops == 1
        assert sender.menus == _FILE_BAR  # re-delivered
    finally:
        repl.stop()


def test_a_generic_menu_send_error_restores_the_flag_and_retries() -> None:
    # MN10: a non-socket error at the menu send escapes the two socket handlers and
    # reaches the cycle's outer guard, which restores the batch — menu flag and all
    # — and backs off. The retry re-reads the registry and re-delivers the bar;
    # nothing is dropped, and neither reap nor reconnect runs for a generic failure.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    lifecycle.arrive(_CONN, UNOBSERVED)
    registry = HubMenuRegistry(clients)
    registry.set_menus(_CONN, [Menu(label="File", items=[])])
    repl, sender, provider, lifecycle_spy = _replicator(store, clients, registry)
    sender.arm_failure(RuntimeError("boom"))  # a non-socket error at set_menu
    repl.start()
    try:
        repl.mark_menus()
        assert sender.wait_sent(3.0)
        for _ in range(200):
            if sender.menus:
                break
            threading.Event().wait(0.01)
        assert sender.menus == _FILE_BAR  # re-delivered
        assert lifecycle_spy.calls == []  # generic failure never reaps
        assert provider.drops == 0  # nor reconnects
    finally:
        repl.stop()


class _FakeOwnerFacts:
    """A FrameOwnerFactsReader returning a fixed rows tuple for one frame id."""

    _ownerships: dict[str, FrameOwnership]
    __slots__ = ("_ownerships",)

    def __new__(cls, ownerships: dict[str, FrameOwnership]) -> Self:
        self = super().__new__(cls)
        self._ownerships = ownerships
        return self

    def facts_for_frame(self, frame_id: str) -> FrameOwnership:
        return self._ownerships.get(frame_id, FrameOwnership())


def test_the_resend_carries_the_owner_facts_the_reader_resolves() -> None:
    # The replicator attaches whatever the bound FrameOwnerFactsReader resolves
    # for the scene id -- populated fresh at every send, like the menu bar.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    clients = factory.clients
    lifecycle = factory.lifecycle
    scene = _seed(store, lifecycle, "s1")
    rows = (("Client", "lux"), ("Kind", "agent"))
    repl, sender, _provider, _lifecycle = _replicator(
        store,
        clients,
        owner_facts=_FakeOwnerFacts({"s1": FrameOwnership(rows, "lux (2)")}),
    )
    repl.start()
    try:
        repl.mark_dirty(scene)
        assert sender.wait_sent(2.0)
        assert sender.owner_facts == [rows]
        assert sender.scope_labels == ["lux (2)"]
    finally:
        repl.stop()


def test_an_unowned_scene_sends_none_owner_facts() -> None:
    # The reader reporting no facts for a scene (never resolved, or the
    # dict simply has no entry) sends None -- the display keeps its cache.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    repl, sender, _provider, _lifecycle = _replicator(
        store, clients, owner_facts=_FakeOwnerFacts({})
    )
    repl.start()
    try:
        repl.mark_dirty(scene)
        assert sender.wait_sent(2.0)
        assert sender.owner_facts == [None]
        assert sender.scope_labels == [None]
    finally:
        repl.stop()


def test_the_resend_carries_the_recorded_frame() -> None:
    # A scene shown into a differently-named frame is resent into that frame,
    # never hoisted into a frame named for itself.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    clients = factory.clients
    store = factory.display
    lifecycle = factory.lifecycle
    scene = SceneId("s1")
    lifecycle.arrive(_CONN, UNOBSERVED)
    store.replace_scene(
        Scope.in_process(_CONN), scene, [TextElement(id="s1-root", content="x")]
    )
    store.frames.record(scene, ScenePresentation(frame_id="hello-frame"))
    repl, sender, _provider, _lifecycle = _replicator(store, clients)
    repl.start()
    try:
        repl.mark_dirty(scene)
        assert sender.wait_sent(2.0)
        assert sender.frames == ["hello-frame"]
    finally:
        repl.stop()


def test_the_resend_carries_the_stores_current_value() -> None:
    # The worker snapshots the store at send time, so a mutation that lands
    # before the send is carried, not a stale copy.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    lifecycle = factory.lifecycle
    clients = factory.clients
    store = factory.display
    scene = _seed(store, lifecycle, "s1", content="first")
    store.replace_scene(
        Scope.in_process(_CONN), scene, [TextElement(id="s1-root", content="second")]
    )
    repl, sender, _provider, _lifecycle = _replicator(store, clients)
    repl.start()
    try:
        repl.mark_dirty(scene)
        assert sender.wait_sent(2.0)
        (pushed,) = sender.roots
        assert [e.to_dict()["content"] for e in pushed] == ["second"]
    finally:
        repl.stop()


def test_a_wedged_display_is_reaped_respawned_and_repainted() -> None:
    # P3 / K1 / K2: BlockingIOError → reap (the service unit respawns it), drop
    # the dead fd, re-mark every live scene, and repaint the fresh display.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    repl, sender, provider, lifecycle_spy = _replicator(store, clients)
    sender.arm_failure(BlockingIOError())
    repl.start()
    try:
        repl.mark_dirty(scene)
        # The first send raises, which sets wait_sent before recovery has run;
        # the repaint is its own event, so wait for the repaint itself.
        deadline = time.monotonic() + 5.0
        while sender.shows != ["s1"] and time.monotonic() < deadline:
            time.sleep(0.005)
        assert lifecycle_spy.calls == ["reap"]
        assert provider.drops == 1
        assert sender.shows == ["s1"]
    finally:
        repl.stop()


def test_a_display_that_answers_but_never_drains_is_reaped_by_the_loops_cycles() -> (
    None
):
    """Every iteration of the worker loop ticks stability; that must not forgive it."""
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    scene = _seed(store, factory.lifecycle, "s1")
    repl, sender, provider, lifecycle_spy = _replicator(store, factory.clients)
    provider.stays_serving = True  # it serves every handshake and acks no push
    sender.accepts_nothing = True
    batch = DrainedBatch(frozenset({scene}), shutting=False)

    for _ in range(LATE_VERDICT_LIMIT):
        assert lifecycle_spy.calls == []  # waited out until the last verdict
        sender.arm_failure(BlockingIOError())
        repl._run_cycle(batch)
        repl._tick_stability()

    assert lifecycle_spy.calls == ["reap"]


def test_a_dead_peer_reconnects_without_reaping() -> None:
    # P4 / RC1 / RC3: OSError → drop and reconnect, never reap; re-mark every
    # live scene so the fresh, empty display is repainted.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    repl, sender, provider, lifecycle_spy = _replicator(store, clients)
    sender.arm_failure(OSError("ECONNRESET"))
    repl.start()
    try:
        repl.mark_dirty(scene)
        # The first send raises, which sets wait_sent before recovery has run;
        # the repaint is its own event, so wait for the repaint itself.
        _wait_until(lambda: sender.shows == ["s1"], 5.0)
        assert lifecycle_spy.calls == []  # nothing killed — the peer was already gone
        assert provider.drops == 1
        assert sender.shows == ["s1"]
    finally:
        repl.stop()


def test_a_dial_the_hub_retired_is_reconnected_without_blaming_the_scene() -> None:
    # A reply out of order ended the dial under this send: the
    # display did not die, so no strike, no reap, no isolation; just redial and
    # repaint.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    scene = _seed(store, factory.lifecycle, "s1")
    repl, sender, provider, lifecycle_spy = _replicator(store, factory.clients)
    sender.arm_failure(HubRetiredError("a reply out of order retired the dial"))
    repl.start()
    try:
        repl.mark_dirty(scene)
        assert sender.wait_sent(3.0)
        assert sender.shows == ["s1"]  # repainted after the redial
        assert lifecycle_spy.calls == []
        assert provider.dropped == []  # the dial was already gone
        assert repl._attribution.mode == "batching"
    finally:
        repl.stop()


def test_a_dial_the_display_ended_is_charged_to_the_scene_it_still_owed() -> None:
    # Contrast: the display's own end of the dial is evidence it died, and what it
    # still owed an ack for is what it died holding.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    scene = _seed(store, factory.lifecycle, "s1")
    repl, sender, _provider, _lifecycle = _replicator(store, factory.clients)
    sender.crash_after_render("s1")  # the send lands; the display dies holding it
    repl.start()
    try:
        repl.mark_dirty(scene)
        assert _wait_until(lambda: repl._attribution.mode == "isolating")
    finally:
        repl.stop()


def test_a_failed_send_carries_the_cause_and_the_dial_it_went_out_on() -> None:
    # Nothing is read back from the sender afterwards: the failure names the cause
    # and the dial, which is all recovery drops.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    scene = _seed(store, factory.lifecycle, "s1")
    repl, sender, _provider, _lifecycle = _replicator(store, factory.clients)
    cause = OSError("reset")
    sender.arm_failure(cause)
    batch = DrainedBatch(frozenset({scene}), shutting=False)

    with pytest.raises(BatchSendError) as caught:
        repl._sender.push(batch)

    assert caught.value.cause is cause
    assert caught.value.dial is sender.dial


def test_a_failed_menu_send_with_nothing_in_flight_charges_no_scene() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    scene = _seed(store, factory.lifecycle, "s1")
    repl, sender, _provider, _lifecycle = _replicator(store, factory.clients)
    sender.arm_failure(OSError("reset"))
    batch = DrainedBatch(frozenset({scene}), shutting=False, menus_dirty=True)

    with pytest.raises(BatchSendError):
        repl._sender.push(batch)
    repl._sender.charge_deaths()

    assert deaths_of(sender) == ()  # the display owed nothing: no death
    assert repl._attribution.mode == "batching"


def test_a_recovery_failure_restores_the_batch_and_retries() -> None:
    # A recovery step that itself fails — here ``reap`` cannot kill the wedged
    # display on the first try — must not drop the drained work. The worker puts
    # the batch back, backs off, and the next cycle retries it once the display
    # recovers, so nothing is lost when a kill transiently fails.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    repl, sender, _provider, lifecycle_spy = _replicator(store, clients)
    sender.arm_failure(BlockingIOError())  # first send wedges → reap
    lifecycle_spy.arm_reap_failure(RuntimeError("cannot kill display"))
    repl.start()
    try:
        repl.mark_dirty(scene)
        # The first cycle wedges and its kill raises; the batch is restored
        # and the retry, with a healed display, repaints the scene.
        assert sender.wait_sent(3.0)
        assert sender.shows == ["s1"]
        assert lifecycle_spy.calls == [
            "reap"
        ]  # raised once; the retry's send never wedged
    finally:
        repl.stop()


def test_an_emptied_scene_is_blanked_into_its_frame() -> None:
    # A9: a scene emptied without a clear is pushed with no roots, blanking its
    # frame. That is how a scene an update stripped to nothing, or one a departed
    # session left, disappears from the display rather than lingering. The frame is
    # named distinctly from the scene so a regression that blanked into the default
    # frame (frame_id == scene id) would fail on the frames assertion.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    clients = factory.clients
    store = factory.display
    lifecycle = factory.lifecycle
    scene = SceneId("s1")
    lifecycle.arrive(_CONN, UNOBSERVED)
    store.replace_scene(
        Scope.in_process(_CONN), scene, [TextElement(id="s1-root", content="x")]
    )
    store.frames.record(scene, ScenePresentation(frame_id="hello-frame"))
    store.replace_scene(Scope.in_process(_CONN), scene, ())  # empty the scene
    repl, sender, _provider, _lifecycle = _replicator(store, clients)
    repl.start()
    try:
        repl.mark_dirty(scene)  # the now-empty scene
        assert sender.wait_sent(2.0)
        assert sender.shows == ["s1"]  # pushed to blank the frame
        assert sender.frames == ["hello-frame"]  # into the frame it was shown in
        (pushed,) = sender.roots
        assert pushed == []  # with no roots
    finally:
        repl.stop()


def test_blanking_an_emptied_scene_reclaims_its_presentation() -> None:
    # Once the worker blanks an emptied scene, its presentation is forgotten: the
    # scene is gone from the store and nothing repaints it without a re-show, so
    # the frame map does not grow for the process lifetime. A distinct frame name
    # makes the reclaim observable — presentation_for falls back to the self-framed
    # default (frame_id == scene id) once the recorded frame is dropped.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    clients = factory.clients
    store = factory.display
    lifecycle = factory.lifecycle
    scene = SceneId("s1")
    lifecycle.arrive(_CONN, UNOBSERVED)
    store.replace_scene(
        Scope.in_process(_CONN), scene, [TextElement(id="s1-root", content="x")]
    )
    store.frames.record(scene, ScenePresentation(frame_id="hello-frame"))
    store.replace_scene(Scope.in_process(_CONN), scene, ())  # empty the scene
    repl, sender, _provider, _lifecycle = _replicator(store, clients)
    repl.start()
    try:
        repl.mark_dirty(scene)
        assert sender.wait_sent(2.0)
        assert sender.frames == ["hello-frame"]  # blanked into its own frame first
        for _ in range(200):  # the reclaim runs just after the send returns
            if store.frames.presentation_for(scene).frame_id == "s1":
                break
            threading.Event().wait(0.01)
        assert store.frames.presentation_for(scene).frame_id == "s1"  # reclaimed
    finally:
        repl.stop()


def test_a_failed_blank_is_re_marked_then_retried_and_the_frame_reclaimed() -> None:
    # The full chain for an emptied scene whose blank send fails: the scene has no
    # roots, so it is absent from live_scene_ids; the recovery re-marks it from the
    # batch's own scenes, the retry blanks it into the frame it was shown in, and
    # only then is its presentation reclaimed. Forgetting waits for a delivered
    # blank, so the retry still has the recorded frame to blank into.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    clients = factory.clients
    store = factory.display
    lifecycle = factory.lifecycle
    scene = SceneId("s1")
    lifecycle.arrive(_CONN, UNOBSERVED)
    store.replace_scene(
        Scope.in_process(_CONN), scene, [TextElement(id="s1-root", content="x")]
    )
    store.frames.record(scene, ScenePresentation(frame_id="hello-frame"))
    store.replace_scene(Scope.in_process(_CONN), scene, ())  # empty the scene
    repl, sender, provider, _lifecycle = _replicator(store, clients)
    gate = threading.Event()
    sender.block_next(gate)  # park the worker in the first blank send
    sender.arm_failure(OSError())  # ...which then fails as a dead peer
    repl.start()
    try:
        repl.mark_dirty(scene)
        assert sender.wait_entered(2.0)
        gate.set()  # release → OSError → recovery re-marks the scene from the batch
        for _ in range(300):
            if sender.frames == ["hello-frame"]:
                break
            threading.Event().wait(0.01)
        assert provider.drops == 1  # dead-peer reconnect
        assert sender.frames == ["hello-frame"]  # the retry blanked into the frame
        assert sender.roots == [[]]  # with no roots
        for _ in range(200):
            if store.frames.presentation_for(scene).frame_id == "s1":
                break
            threading.Event().wait(0.01)
        # reclaimed after blank
        assert store.frames.presentation_for(scene).frame_id == "s1"
    finally:
        gate.set()
        repl.stop()


def test_a_reshow_during_the_blank_send_keeps_its_new_presentation() -> None:
    # A re-show that lands during the ~2s blank send installs roots and a fresh
    # frame. The reclaim re-checks rootless under the write lock, so it sees the new
    # roots and skips the forget — the new frame survives, not clobbered by a stale
    # reclaim of the scene the worker thought it had emptied.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    clients = factory.clients
    store = factory.display
    lifecycle = factory.lifecycle
    scene = SceneId("s1")
    lifecycle.arrive(_CONN, UNOBSERVED)
    store.replace_scene(
        Scope.in_process(_CONN), scene, [TextElement(id="s1-root", content="x")]
    )
    store.frames.record(scene, ScenePresentation(frame_id="old-frame"))
    store.replace_scene(
        Scope.in_process(_CONN), scene, ()
    )  # empty it, so the worker will blank it
    repl, sender, _provider, _lifecycle = _replicator(store, clients)
    gate = threading.Event()
    sender.block_next(gate)  # park the worker inside the blank send
    repl.start()
    try:
        repl.mark_dirty(scene)
        assert sender.wait_entered(2.0)  # the worker is inside the blank send
        # A re-show lands mid-send: new roots and a new frame.
        store.show_scene(
            Scope.in_process(_CONN),
            scene,
            [TextElement(id="s1-root", content="y")],
            ScenePresentation(frame_id="new-frame"),
        )
        gate.set()  # release → the clean cycle's reclaim re-checks rootless
        assert sender.wait_sent(2.0)
        # The reclaim runs just after the send; it must skip (the scene has roots),
        # so the new frame holds across the settle window rather than reverting.
        for _ in range(50):
            threading.Event().wait(0.01)
            assert store.frames.presentation_for(scene).frame_id == "new-frame"
    finally:
        gate.set()
        repl.stop()


def test_a_requeued_blank_targets_the_recorded_frame() -> None:
    # Two emptied scenes with distinct frames coalesce in one cycle. One blanks and
    # the other's send fails as a dead peer; recovery re-marks both. Because reclaim
    # is deferred to a clean cycle, the blanked scene's frame is not forgotten
    # mid-cycle, so its retry blanks into the recorded frame — every blank of either
    # scene targets its recorded frame, never the self-framed default.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    clients = factory.clients
    store = factory.display
    lifecycle = factory.lifecycle
    a, b = SceneId("s1"), SceneId("s2")
    lifecycle.arrive(_CONN, UNOBSERVED)
    for sid, frame in ((a, "frame-a"), (b, "frame-b")):
        store.replace_scene(
            Scope.in_process(_CONN), sid, [TextElement(id=f"{sid}-root", content="x")]
        )
        store.frames.record(sid, ScenePresentation(frame_id=frame))
        store.replace_scene(Scope.in_process(_CONN), sid, ())  # empty it
    repl, sender, provider, _lifecycle = _replicator(store, clients)
    sender.fail_on_scene("s2", OSError())  # scene B's blank fails once
    repl.start()
    try:
        repl.mark_dirty(a)
        repl.mark_dirty(b)
        for _ in range(300):
            if {"s1", "s2"} <= set(sender.shows):
                break
            threading.Event().wait(0.01)
        assert provider.drops >= 1  # the dead peer reconnected
        assert {"s1", "s2"} <= set(sender.shows)  # both scenes blanked
        sent = list(zip(sender.shows, sender.frames, strict=False))
        for scene_id, sent_frame in sent:
            expected = "frame-a" if scene_id == "s1" else "frame-b"
            assert sent_frame == expected  # recorded frame, never the default
    finally:
        repl.stop()


def test_a_recovered_cycle_backs_off_and_a_clean_cycle_resets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A send failure that recovery handled still counts as a failure for the
    # backoff: the delay grows, so a display that connects yet refuses every send is
    # throttled rather than looped at the coalesce interval. A genuinely clean cycle
    # resets the delay. Driving one cycle at a time with sleep stubbed keeps this
    # deterministic and instant.
    slept: list[float] = []
    monkeypatch.setattr("punt_lux.hub.replicator.time.sleep", slept.append)
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    repl, sender, _provider, _lifecycle = _replicator(store, clients)
    batch = DrainedBatch(frozenset({scene}), shutting=False)

    sender.arm_failure(OSError())  # the send fails; recovery reconnects
    repl._run_cycle(batch)
    assert slept == [_BASE_BACKOFF_SECONDS]  # a recovered cycle throttles
    assert repl._backoff > _BASE_BACKOFF_SECONDS  # and grows the delay, not resets

    repl._run_cycle(batch)  # a clean cycle now resets the delay
    assert repl._backoff == _BASE_BACKOFF_SECONDS


# -- demand-driven display linkage ------


def test_a_dial_failure_drives_the_disconnected_branch_not_the_wedged_backoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # RuntimeError from ClientProvider.get() means no display was ever
    # connected -- a different condition from a connected display misbehaving.
    # It must never trip the wedged-display backoff (_back_off/time.sleep).
    slept: list[float] = []
    monkeypatch.setattr("punt_lux.hub.replicator.time.sleep", slept.append)
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    repl, _sender, provider, _lifecycle = _replicator(store, clients)
    batch = DrainedBatch(frozenset({scene}), shutting=False)
    provider.arm_unreachable()

    repl._run_cycle(batch)

    assert slept == []  # the wedged-display backoff never fires
    assert provider.reconnect_waits == [2.0]  # the disconnected backoff's base delay
    assert repl._backoff == _BASE_BACKOFF_SECONDS  # the wedged delay is untouched


def test_a_non_dial_runtime_error_never_drives_the_disconnected_branch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A RuntimeError that is NOT DisplayNotConnectedError -- a connected-then-
    # dropped teardown, a listener-thread guard -- must fall through to the
    # outer exception handler (restored, wedged backoff advances), never be
    # misclassified as "never connected" and routed onto the slow backoff.
    slept: list[float] = []
    monkeypatch.setattr("punt_lux.hub.replicator.time.sleep", slept.append)
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    repl, _sender, provider, _lifecycle = _replicator(store, clients)
    batch = DrainedBatch(frozenset({scene}), shutting=False)
    provider.arm_generic_runtime_error()

    repl._run_cycle(batch)

    assert provider.reconnect_waits == []  # the disconnected backoff never fires
    assert slept == [_BASE_BACKOFF_SECONDS]  # the wedged/generic backoff advances


def test_a_shutting_batch_skips_the_disconnected_wait() -> None:
    # I8/shutdown: a shutdown-time flush that finds no display connected must
    # not block on the (up to 120s) disconnected backoff -- mirrors
    # SendRecovery.recover's own early return on batch.shutting, so
    # HubReplicator.stop()'s bounded join is never left waiting behind it.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    repl, _sender, provider, _lifecycle = _replicator(store, clients)
    batch = DrainedBatch(frozenset({scene}), shutting=True)
    provider.arm_unreachable()

    repl._run_cycle(batch)

    assert provider.reconnect_waits == []  # the long wait never ran


def test_content_pushed_while_disconnected_is_held_then_delivered_on_reconnect() -> (
    None
):
    # Nothing is lost while disconnected (I1): the real worker thread restores
    # the batch and, once the display becomes reachable again, delivers it.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    repl, sender, provider, _lifecycle = _replicator(store, clients)
    provider.arm_unreachable()
    repl.start()
    try:
        repl.mark_dirty(scene)
        for _ in range(200):
            if provider.reconnect_waits:
                break
            threading.Event().wait(0.01)
        assert provider.reconnect_waits  # the worker parked in the disconnected wait
        assert sender.shows == []  # nothing sent yet -- held, not lost

        provider.heal_unreachable()  # a display connects
        assert sender.wait_sent(3.0)
        assert sender.shows == ["s1"]  # delivered once reachable
    finally:
        provider.heal_unreachable()
        repl.stop()


def test_the_disconnected_backoff_climbs_from_base_to_cap() -> None:
    # I4: the disconnected backoff is genuinely exponential and reaches its
    # own, higher, slow steady state -- 2s -> 4s -> ... -> 120s (design §6.2).
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    repl, _sender, provider, _lifecycle = _replicator(store, clients)
    batch = DrainedBatch(frozenset({scene}), shutting=False)
    provider.arm_unreachable()

    for _ in range(8):
        repl._run_cycle(batch)

    assert provider.reconnect_waits == [
        2.0,
        4.0,
        8.0,
        16.0,
        32.0,
        64.0,
        120.0,
        120.0,
    ]
    assert repl.disconnected_delay == 120.0


def test_the_disconnected_backoff_resets_on_a_clean_send_not_on_dial_success() -> None:
    # The CRITICAL obligation: the reset fires on a genuinely clean SEND
    # (outcome == "clean"), not merely on the dial succeeding. A dial that
    # succeeds but whose send then fails is "recovered", not "clean", and
    # must leave the climbed disconnected delay untouched.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    registry = HubMenuRegistry(clients)
    repl, sender, provider, _lifecycle = _replicator(store, clients, registry)
    batch = DrainedBatch(frozenset({scene}), shutting=False)

    provider.arm_unreachable()
    repl._run_cycle(batch)
    repl._run_cycle(batch)
    assert repl.disconnected_delay == 8.0  # climbed twice (2.0 -> 4.0 -> 8.0 pending)

    provider.heal_unreachable()  # the dial now succeeds...
    sender.arm_failure(OSError())  # ...but the send itself still fails
    repl._run_cycle(batch)
    assert repl.disconnected_delay == 8.0  # a dial-only success does not reset it

    repl._run_cycle(batch)  # now a genuinely clean send
    assert repl.disconnected_delay == 2.0  # reset back to base


def test_recovery_of_an_emptied_store_repaints_nothing() -> None:
    # K3: a live scene's send fails and triggers recovery; by the time recovery
    # re-marks, the store has been emptied, so live_scene_ids is empty and the
    # fresh display is repainted with nothing.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    lifecycle = factory.lifecycle
    clients = factory.clients
    store = factory.display
    scene = _seed(store, lifecycle, "s1")
    repl, sender, provider, lifecycle_spy = _replicator(store, clients)
    gate = threading.Event()
    sender.block_next(gate)  # park the worker in the send
    sender.arm_failure(BlockingIOError())  # ...then fail when released
    repl.start()
    try:
        repl.mark_dirty(scene)
        assert sender.wait_entered(2.0)  # the worker is provably inside the send
        store.replace_scene(
            Scope.in_process(_CONN), scene, ()
        )  # empty the store before recovery
        gate.set()  # release the send → it raises → recovery runs
        for _ in range(100):
            if lifecycle_spy.calls:
                break
            threading.Event().wait(0.01)
        assert provider.drops == 1
        assert lifecycle_spy.calls == ["reap"]
        assert sender.shows == []  # nothing live to repaint
    finally:
        gate.set()
        repl.stop()


def test_a_mutator_makes_progress_while_the_worker_is_stuck_sending() -> None:
    # P6: the whole point — a mutator completes a full replace while the worker
    # is blocked in a send to a wedged display. The agent path never waits on I/O.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    clients = factory.clients
    store = factory.display
    lifecycle = factory.lifecycle
    scene = _seed(store, lifecycle, "s1")
    other = SceneId("s2")
    repl, sender, _provider, _lifecycle = _replicator(store, clients)
    gate = threading.Event()
    sender.block_next(gate)
    repl.start()
    try:
        repl.mark_dirty(scene)
        # The worker is provably parked inside the gated send — no hopeful sleep.
        assert sender.wait_entered(2.0)

        # A mutator runs to completion while the worker holds the send open.
        done = threading.Event()

        def mutate() -> None:
            lifecycle.arrive(_CONN, UNOBSERVED)
            store.replace_scene(
                Scope.in_process(_CONN), other, [TextElement(id="s2-root", content="y")]
            )
            done.set()

        t = threading.Thread(target=mutate)
        t.start()
        assert done.wait(2.0), "mutator blocked while the worker was sending"
        t.join(timeout=2.0)
    finally:
        gate.set()
        repl.stop()


def test_a_mutation_during_recovery_is_repainted_after_respawn() -> None:
    # K5: a mutation lands while the worker is reaping and respawning a wedged
    # display. The recovery re-marks every live scene, so the fresh display is
    # repainted with the latest state — including the scene added mid-recovery.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    clients = factory.clients
    store = factory.display
    lifecycle = factory.lifecycle
    scene = _seed(store, lifecycle, "s1")
    other = SceneId("s2")
    repl, sender, _provider, _lifecycle = _replicator(store, clients)
    gate = threading.Event()
    sender.block_next(gate)
    sender.arm_failure(BlockingIOError())
    repl.start()
    try:
        repl.mark_dirty(scene)
        assert sender.wait_entered(2.0)  # worker parked in the send to "s1"
        # A new scene is installed while the worker is stuck; the send then
        # fails and recovery re-marks every live scene, both of them.
        lifecycle.arrive(_CONN, UNOBSERVED)
        store.replace_scene(
            Scope.in_process(_CONN), other, [TextElement(id="s2-root", content="y")]
        )
        gate.set()  # release → send raises → reap/ensure/re-mark
        for _ in range(300):
            if set(sender.shows) >= {"s1", "s2"}:
                break
            threading.Event().wait(0.01)
        assert set(sender.shows) == {"s1", "s2"}
    finally:
        gate.set()
        repl.stop()


def test_the_worker_snapshot_waits_for_a_mutation_to_commit() -> None:
    # S2: the torn read. A mutator holds the store write lock and replaces the
    # scene with a new value; the worker's snapshot must not fire mid-mutation.
    # It waits for the write lock to release, then copies the committed value —
    # never a half-updated one. Asserting the pushed value equals the
    # post-mutation value proves the snapshot saw the whole commit, not a tear.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    lifecycle = factory.lifecycle
    clients = factory.clients
    store = factory.display
    scene = _seed(store, lifecycle, "s1", content="before")
    repl, sender, _provider, _lifecycle = _replicator(store, clients)
    repl.start()
    try:
        with store.write_lock():
            repl.mark_dirty(scene)
            # Replace the scene with a new value while the lock is held. The
            # worker woke and drained but cannot snapshot, so nothing is sent.
            store.replace_scene(
                Scope.in_process(_CONN),
                scene,
                [TextElement(id="s1-root", content="after")],
            )
            assert not sender.wait_sent(0.3)
        # The write lock released; the worker snapshots the committed value.
        assert sender.wait_sent(2.0)
        (pushed,) = sender.roots
        assert [e.to_dict()["content"] for e in pushed] == ["after"]
    finally:
        repl.stop()


def test_stop_wakes_a_worker_parked_in_the_disconnected_wait_promptly() -> None:
    # A stop issued while the worker is parked in wait_for_reconnect (which,
    # for a real ClientRegistry, can block up to the 120s disconnected cap)
    # must not be trapped behind it: stop() wakes the provider's own wait, not
    # merely the dirty signal, so the join below returns well under its own
    # timeout instead of surviving past it with a logged warning.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    repl, _sender, provider, _lifecycle = _replicator(store, clients)
    provider.arm_unreachable()
    provider.arm_blocking_reconnect_wait()
    repl.start()
    try:
        repl.mark_dirty(scene)
        for _ in range(200):
            if provider.reconnect_waits:
                break
            threading.Event().wait(0.01)
        assert provider.reconnect_waits  # provably parked in the disconnected wait

        started = time.monotonic()
        repl.stop()
        elapsed = time.monotonic() - started

        assert elapsed < 2.0  # woke on the stop, not the join's 5s timeout
        assert provider.stop_requests >= 1
    finally:
        provider.request_stop()


def test_a_stop_flushes_a_send_in_flight_then_exits() -> None:
    # SH1: a scene marked before the stop is sent before the worker exits — a stop
    # never abandons a send already in flight. The worker is parked mid-send via
    # the gate, so the flush is provably underway when the stop is requested, and
    # the stop runs on its own thread because it joins the worker it is stopping.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    repl, sender, _provider, _lifecycle = _replicator(store, clients)
    gate = threading.Event()
    sender.block_next(gate)
    repl.start()
    repl.mark_dirty(scene)
    assert sender.wait_entered(2.0)  # the worker is inside the send
    stopper = threading.Thread(target=repl.stop)
    stopper.start()
    gate.set()  # release the flush; it completes before the worker exits
    assert sender.wait_sent(2.0)
    stopper.join(2.0)
    assert not stopper.is_alive()  # the stop joined the worker cleanly
    assert sender.shows == ["s1"]


def test_a_fresh_replicator_after_a_stop_starts_idle_and_works() -> None:
    # SH4: luxd restarting is a fresh replicator over the same store — idle, then
    # it sends on the first mark.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    first, _s1, _p1, _l1 = _replicator(store, clients)
    first.start()
    first.stop()

    second, sender, _provider, _lifecycle = _replicator(store, clients)
    second.start()
    try:
        second.mark_dirty(scene)
        assert sender.wait_sent(2.0)
        assert sender.shows == ["s1"]
    finally:
        second.stop()


def test_a_stop_before_start_makes_start_raise() -> None:
    # A stop is terminal even before the worker ran: with no thread to join the
    # stop itself is a clean no-op, but it latches the dirty signal shutting, so a
    # later start would spawn a worker that exits at once and drops every mark. The
    # start must raise loudly, not fail silently.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    clients = factory.clients
    repl, _sender, _provider, _lifecycle = _replicator(store, clients)
    repl.stop()  # no worker to join; latches shutting
    with pytest.raises(RuntimeError, match="was stopped"):
        repl.start()


def test_restarting_a_stopped_replicator_raises() -> None:
    # A6: a replicator that ran and stopped is terminal. Restarting it would
    # spawn a worker whose latched signal makes it exit at once, silently
    # dropping every later mark. The restart must raise, not fail silently.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    clients = factory.clients
    repl, _sender, _provider, _lifecycle = _replicator(store, clients)
    repl.start()
    repl.stop()
    with pytest.raises(RuntimeError, match="was stopped"):
        repl.start()


# -- crash-loop quarantine --------------------


def _wait_until(predicate: Callable[[], bool], timeout: float = 3.0) -> bool:
    """Poll ``predicate`` until true or ``timeout`` elapses; return the last read."""
    deadline = time.monotonic() + timeout
    result = predicate()
    while not result and time.monotonic() < deadline:
        threading.Event().wait(0.01)
        result = predicate()
    return result


def test_a_death_switches_the_replicator_to_isolating_mode() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    scene = _seed(store, lifecycle, "s1")
    repl, sender, _provider, _lifecycle = _replicator(store, clients)
    sender.crash_forever_on("s1")
    repl.start()
    try:
        repl.mark_dirty(scene)
        assert _wait_until(lambda: repl._attribution.mode == "isolating")
    finally:
        repl.stop()


def test_a_deterministic_crasher_is_quarantined_and_never_sent() -> None:
    # The B5 defect this design fixes: a scene that crashes the Display on every
    # render must reach the attribution threshold and stop being replicated —
    # it is never seen in sender.shows at all, since every genuine send attempt
    # raised before recording it.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    lifecycle = factory.lifecycle
    clients = factory.clients
    store = factory.display
    scene = _seed(store, lifecycle, "crasher")
    repl, sender, _provider, _lifecycle = _replicator(store, clients)
    sender.crash_forever_on("crasher")
    repl.start()
    try:
        repl.mark_dirty(scene)
        assert _wait_until(lambda: store.is_quarantined(scene))
        assert "crasher" not in sender.shows
    finally:
        repl.stop()


def test_an_innocent_scene_co_batched_with_a_crasher_is_never_quarantined() -> None:
    # The false-positive guard: "good" shares the first batched death with
    # "bad" (one increment each), isolation then narrows every further death
    # to "bad" alone, so "good" never reaches the threshold. Isolation-mode
    # probe order is unspecified (a frozenset), so "bad" may reach the
    # threshold in as few as two cycles without "good" ever being probed in
    # between — the property under test is only that "good" stays clean, not
    # when it happens to be sent, so the "good in shows" check polls
    # separately, after quarantine has excluded "bad" from later batches.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    lifecycle = factory.lifecycle
    clients = factory.clients
    store = factory.display
    good = _seed(store, lifecycle, "good")
    bad = _seed(store, lifecycle, "bad")
    repl, sender, _provider, _lifecycle = _replicator(store, clients)
    sender.crash_forever_on("bad")
    repl.start()
    try:
        repl.mark_dirty(good)
        repl.mark_dirty(bad)
        assert _wait_until(lambda: store.is_quarantined(bad))
        assert not store.is_quarantined(good)
        assert _wait_until(lambda: "good" in sender.shows)
    finally:
        repl.stop()


def test_a_quarantined_scene_is_dropped_from_a_batch_that_still_carries_it() -> None:
    # Invariant 1, enforced at send time regardless of what got re-marked
    # dirty: once quarantined, the scene is filtered out of every subsequent
    # batch before either send path runs.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    lifecycle = factory.lifecycle
    clients = factory.clients
    store = factory.display
    scene = _seed(store, lifecycle, "crasher")
    repl, sender, _provider, _lifecycle = _replicator(store, clients)
    sender.crash_forever_on("crasher")
    repl.start()
    try:
        repl.mark_dirty(scene)
        assert _wait_until(lambda: store.is_quarantined(scene))
        shows_at_quarantine = len(sender.shows)
        repl.mark_dirty(scene)  # re-mark it directly, bypassing the reconcile hook
        for _ in range(20):
            threading.Event().wait(0.01)
        assert len(sender.shows) == shows_at_quarantine  # never attempted again
    finally:
        repl.stop()


# -- review-round fixes ------------------------------------------------------


def test_isolation_probe_blames_the_scene_whose_render_crashed_not_the_next() -> None:
    # Finding 3: a scene whose SEND succeeds but whose RENDER kills the display
    # surfaces on the next write/probe. Without the intervening probe the death
    # attributes to the next scene sent (innocent). With the probe, isolation
    # blames the scene just sent — the actual culprit.
    #
    # Prime isolation by attributing a batched death first (both scenes advance
    # to tally 1), then in the isolation cycle scene "left" is a deferred
    # crasher: its send succeeds, its probe returns False, and recovery
    # attributes to {"left"} (not {"right"}). Only "left" reaches THRESHOLD=2.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    lifecycle = factory.lifecycle
    clients = factory.clients
    store = factory.display
    left = _seed(store, lifecycle, "left")
    right = _seed(store, lifecycle, "right")
    repl, sender, _provider, _lifecycle = _replicator(store, clients)
    sender.crash_forever_on("both-batched")  # a synthetic first death to prime
    repl._attribution.count_death(frozenset({left, right}))  # both tally=1

    sender.crash_after_render("left")  # its send succeeds; probe will detect
    repl.start()
    try:
        repl.mark_dirty(left)
        repl.mark_dirty(right)
        assert _wait_until(lambda: store.is_quarantined(left))
        assert not store.is_quarantined(right)
    finally:
        repl.stop()


def test_menu_send_failure_does_not_smear_deaths_across_live_scenes() -> None:
    # Finding 5: a menu-caused crash must not blame every live scene. A menu send
    # writes no scene, so the dial it fails on owed none: no scene accrues a death
    # from that crash — the false-positive class isolation was written to prevent
    # stays closed on the menu path.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    lifecycle = factory.lifecycle
    store = factory.display
    clients = factory.clients
    a = _seed(store, lifecycle, "a")
    b = _seed(store, lifecycle, "b")
    registry = HubMenuRegistry(clients)
    registry.set_menus(_CONN, [Menu(label="poison", items=[])])
    repl, sender, _provider, _lifecycle = _replicator(store, clients, registry)
    sender.arm_failure(BlockingIOError())  # set_menu is the first guarded send
    repl.start()
    try:
        repl.mark_menus()
        # Wait until the failed menu send has been healed and sent again.
        assert _wait_until(lambda: sender.menus != [])
        # Neither live scene received a tally from the menu-caused crash,
        # so a single crash of either could not lift it to the threshold now.
        assert repl._attribution.mode == "batching"
        assert not store.is_quarantined(a)
        assert not store.is_quarantined(b)
    finally:
        repl.stop()


def test_isolation_exits_after_stable_interval_without_new_writes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Finding 6: the stability check must fire on the idle tick, not only on
    # the clean-outcome branch of a cycle triggered by a new write. Patch
    # exit_isolation_if_stable on the class (instance attributes are __slots__
    # read-only) with a spy and prove the worker calls it even when no scene
    # or menu ever changes.
    from punt_lux.hub.crash_attribution import CrashAttribution

    called = threading.Event()
    original = CrashAttribution.exit_isolation_if_stable

    def spy(self: CrashAttribution) -> bool:
        called.set()
        return original(self)

    monkeypatch.setattr(CrashAttribution, "exit_isolation_if_stable", spy)
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    clients = factory.clients
    repl, _sender, _provider, _lifecycle = _replicator(store, clients)
    repl.start()
    try:
        # Do not touch any signal — no dirty scene, no menu change.
        assert called.wait(timeout=3.0), "idle tick never fired stability check"
    finally:
        repl.stop()


def test_a_send_in_progress_is_waited_out_by_the_sent_count() -> None:
    """The count never reveals a send whose records are only partly written.

    ``send_scene`` appends to several lists under the sender's lock. A reader that
    indexes them all after seeing the first grow can read past the end of the
    others, so the count takes the same lock.
    """
    sender = _FakeSender()
    counted: list[int] = []

    with sender._lock:  # stand in for a send mid-append
        sender.shows.append("s1")
        reader = threading.Thread(target=lambda: counted.append(sender.sent_count()))
        reader.start()
        reader.join(timeout=0.2)
        assert reader.is_alive(), "the count did not wait for the send in progress"
        sender.frames.append("f")
    reader.join(timeout=2.0)

    assert counted == [1]


def test_a_redial_that_finds_the_display_down_is_the_disconnected_path(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # The send failed because the display died; the heal drops its dial and the
    # redial finds nobody there. That is the display being down, paced as such and
    # logged as such: not a replicator cycle that crashed.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    scene = _seed(store, factory.lifecycle, "s1")
    repl, sender, provider, _lifecycle = _replicator(store, factory.clients)
    sender.arm_failure(OSError("reset"))
    provider.arm_unreachable_after_drop()
    batch = DrainedBatch(frozenset({scene}), shutting=False)

    with caplog.at_level(logging.ERROR):
        repl._run_cycle(batch)

    assert [r for r in caplog.records if r.levelno >= logging.ERROR] == []
    assert provider.reconnect_waits == [2.0]  # the disconnected pacing ran
    assert repl._backoff == _BASE_BACKOFF_SECONDS  # the wedged curve did not advance


def test_a_batch_that_met_a_down_display_after_recovery_is_held_for_the_redial() -> (
    None
):
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    scene = _seed(store, factory.lifecycle, "s1")
    repl, sender, provider, _lifecycle = _replicator(store, factory.clients)
    sender.arm_failure(OSError("reset"))
    provider.arm_unreachable_after_drop()
    batch = DrainedBatch(frozenset({scene}), shutting=False)

    repl._run_cycle(batch)
    provider.heal_unreachable()
    again = repl._signal.wait_and_drain(0.5, idle_tick_seconds=0.5)

    assert scene in again.scenes  # restored, so nothing is lost across the outage


def test_a_failed_isolation_probe_names_the_dial_the_probe_went_out_on() -> None:
    # The probe is a request of its own, pinned to the dial it was made on; when it
    # is not answered, recovery drops that dial, the one that failed to answer.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    scene = _seed(store, factory.lifecycle, "left")
    repl, sender, provider, _lifecycle = _replicator(store, factory.clients)
    repl._attribution.count_death(frozenset())  # isolation mode
    sender.crash_after_render("left")  # the send lands; the probe is never answered

    with pytest.raises(BatchSendError) as caught:
        repl._sender.push(DrainedBatch(frozenset({scene}), shutting=False))

    (death,) = deaths_of(sender)
    assert death.suspects == frozenset({scene})  # what the dial still owed
    assert caught.value.dial is sender.probe_dial
    assert provider.dropped == [sender.probe_dial]  # the unanswering dial, dropped


def test_an_idle_tick_that_raises_is_logged_and_the_worker_keeps_replicating(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # The idle tick charges deaths; a store that refuses one must not end the thread.
    from punt_lux.hub import replicator as replicator_module
    from punt_lux.hub.batch_sender import BatchSender

    monkeypatch.setattr(replicator_module, "_STABILITY_TICK_SECONDS", 0.02)
    calls: list[int] = []

    def refusing_once(self: BatchSender) -> None:
        calls.append(1)
        if len(calls) == 1:
            msg = "the store refused"
            raise RuntimeError(msg)

    monkeypatch.setattr(BatchSender, "charge_deaths", refusing_once)
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    repl, _sender, _provider, _lifecycle = _replicator(factory.display, factory.clients)
    repl.start()
    try:
        with caplog.at_level(logging.ERROR):
            assert _wait_until(lambda: len(calls) >= 3)
        assert repl._thread is not None
        assert repl._thread.is_alive()
        assert "idle tick failed" in caplog.text
    finally:
        repl.stop()


def test_a_scene_a_recorded_death_takes_to_the_threshold_is_not_sent_by_that_push() -> (
    None
):
    # Queued at discovery, charged first at the next push: the charge must come before
    # the batch is filtered, or the scene its own death quarantines goes out once more.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    scene = _seed(store, factory.lifecycle, "s1")
    repl, sender, _provider, _lifecycle = _replicator(store, factory.clients)
    repl._attribution.count_death(frozenset({scene}))  # one strike already
    sender._unacked = {"s1"}
    sender.die()  # the second death, on record and not yet charged

    repl._sender.push(DrainedBatch(frozenset({scene}), shutting=False))

    assert store.is_quarantined(scene)
    assert sender.shows == []
