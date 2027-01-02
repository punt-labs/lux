"""Shared test fixtures for punt-lux."""

from __future__ import annotations

import os
import socket
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self, cast

import pytest

from punt_lux.display.markdown_host import MarkdownHost
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.theme.scale import Scale
from punt_lux.hub.suspect_book import SuspectBook
from punt_lux.wire.model.element_factory import JsonElementFactory
from punt_lux.wire.model.machine_name import MachineName
from punt_lux.wire.model.renderers.raising import RaisingRendererFactory
from tests.link_access import forget_handed_queues, recording_hand_over
from tests.stray_guard import StrayGuard
from tests.tmp_guard import TmpGuard

if TYPE_CHECKING:
    from collections.abc import Generator

    from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory


@pytest.fixture(scope="session", autouse=True)
def private_tmpdir(
    tmp_path_factory: pytest.TempPathFactory,
) -> Generator[Path]:
    """Run the session in its own TMPDIR, and fail if a ``lux-*`` dir outlives it.

    Every per-test directory is removed by :func:`per_test_tmpdir`; what is left
    here was made outside a test's window (a module- or session-scoped fixture)
    and nothing else will remove it.
    """
    with (
        # macOS caps a Unix socket path at 104 bytes and its default TMPDIR uses
        # 49 of them, so the session root sits directly under the short /tmp.
        tempfile.TemporaryDirectory(
            prefix="lux-run-", dir=Path("/tmp").resolve()
        ) as run,
        pytest.MonkeyPatch.context() as patch,
    ):
        patch.setenv("TMPDIR", run)
        # The display's default socket is $LUX_SOCKET, else under $XDG_RUNTIME_DIR;
        # a test that dials it must reach the session's private root, never the
        # user's own display.
        patch.setenv("LUX_SOCKET", f"{run}/display.sock")
        patch.setenv("XDG_RUNTIME_DIR", run)
        (Path(run) / "home").mkdir(mode=0o700)
        launchctl = Path(run) / "bin/launchctl"
        launchctl.parent.mkdir()
        launchctl.write_text("#!/bin/sh\nexit 113\n")
        launchctl.chmod(0o755)
        patch.setattr(tempfile, "tempdir", run)
        # pytest picks its base temp lazily from the first test's TMPDIR; fix
        # it here so it lives for the session rather than for one test.
        tmp_path_factory.getbasetemp()
        yield Path(run)
        # Before the temp tree is removed: a child or thread that outlived its
        # test could still be writing into it.
        StrayGuard().assert_clean()
        TmpGuard(Path(run)).assert_clean()


@pytest.fixture(autouse=True)
def private_home(
    private_tmpdir: Path,
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
) -> Path:
    """Give each test a private HOME and launchctl, except for end-to-end tests.

    Lux's durable log and per-user records live under ``Path.home()``; a test
    that configures logging or resolves them must never reach the user's own
    home, where its fake displays would read as real ones. The stand-in launchctl
    knows no service: launchd finds jobs by label, not by HOME, so the real one
    could stop the user's own Hub or Display. End-to-end tests install real
    services that launchd starts with the real HOME, so they keep both.
    """
    if request.node.get_closest_marker("e2e") is not None:
        return Path.home()
    home = private_tmpdir / "home"
    monkeypatch.setenv("HOME", str(home))
    path = f"{private_tmpdir / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}"
    monkeypatch.setenv("PATH", path)
    return home


@pytest.fixture(autouse=True)
def per_test_tmpdir(
    private_tmpdir: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[Path]:
    """Give each test its own TMPDIR, removed when the test ends.

    Unix socket paths must stay short, so tests make their directories with
    ``tempfile.mkdtemp(prefix="lux-")`` rather than ``tmp_path``; pointing the
    temp root at a per-test directory lets every such call be cleaned up here
    instead of in ~60 call sites.
    """
    with tempfile.TemporaryDirectory(dir=private_tmpdir, prefix="lux-t-") as per_test:
        monkeypatch.setenv("TMPDIR", per_test)
        monkeypatch.setattr(tempfile, "tempdir", per_test)
        yield Path(per_test)


@pytest.fixture(autouse=True)
def quick_host_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    """Answer ``getfqdn`` without DNS, which can stall for 30 seconds or more.

    A module that tests the lookup itself overrides this fixture.
    """
    monkeypatch.setattr(socket, "getfqdn", lambda name="": name or socket.gethostname())


@pytest.fixture(autouse=True)
def fresh_room_connection() -> Generator[None]:
    """Isolate Display authority and client leases on the shared test Hub."""
    from punt_lux.hub.hub_store_factory import hub_clients, hub_display, hub_lifecycle

    hub_display.rooms.connected("")
    previous = set(hub_clients.live_sessions())
    try:
        yield
    finally:
        for connection in hub_clients.live_sessions().keys() - previous:
            hub_lifecycle.depart(connection)


@pytest.fixture(autouse=True)
def fresh_machine_name() -> Generator[None]:
    """Give each test its own lookup: a process holds the first name it gets."""
    MachineName.forget()
    yield
    MachineName.forget()


@pytest.fixture(autouse=True)
def unscaled_interface() -> Generator[None]:
    """Run each test at scale 1: the scale is the process's, so it would outlive it."""
    with Scale.at(1.0):
        yield


class _TestRecordingSink:
    """Publish sink that records every ``(topic, payload)`` for assertions.

    Tests that need to assert no-publish (or to inspect what was
    published during decode) construct one of these and read
    ``self.calls``. Lives in ``tests/`` because production code has no
    business knowing about recording sinks.
    """

    __slots__ = ("calls",)

    calls: list[tuple[str, Mapping[str, object]]]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.calls = []
        return self

    def __call__(self, topic: str, payload: Mapping[str, object]) -> None:
        """Record the publish — tests assert on ``self.calls``."""
        self.calls.append((topic, payload))


@pytest.fixture(autouse=True)
def remember_handed_death_queues(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[None]:
    """Let a test read the one queue of deaths production hands to its charger."""
    monkeypatch.setattr(
        SuspectBook, "hand_over", recording_hand_over(SuspectBook.hand_over)
    )
    yield
    forget_handed_queues()


def _build_test_factory(sink: _TestRecordingSink | None = None) -> JsonElementFactory:
    """Build a :class:`JsonElementFactory` wired with a recording sink."""

    def _no_op_emit(_msg: object) -> None:
        """Emit channel that drops events — tests don't assert against it."""

    return JsonElementFactory(
        renderer_factory=RaisingRendererFactory(),
        emit=_no_op_emit,
        publish_sink=cast("Any", sink or _TestRecordingSink()),
    )


@pytest.fixture
def element_factory() -> JsonElementFactory:
    """Return a :class:`JsonElementFactory` wired with a recording sink."""
    return _build_test_factory()


@pytest.fixture
def recording_sink() -> _TestRecordingSink:
    """Return a fresh :class:`_TestRecordingSink` for direct construction."""
    return _TestRecordingSink()


@pytest.fixture
def real_imgui_factory() -> ImGuiRendererFactory:
    """Return the production ``ImGuiRendererFactory`` — real, not a stand-in.

    Used by the DI-rebind tests to assert a display-tier element resolves a
    real renderer where the fail-loud sentinel would raise. Display imports are
    local so importing this conftest never requires the display extra.
    """
    from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
    from punt_lux.display.replica.popup_ledger import PopupLedger
    from punt_lux.display.replica.widget_state import WidgetState
    from punt_lux.display.texture_cache import TextureCache

    def _no_emit(_msg: object) -> None:
        """Display-tier no-op emit (matches production wiring)."""

    return ImGuiRendererFactory(
        widget_state=WidgetState(TableStates()),
        popups=PopupLedger(),
        texture_cache=TextureCache(),
        emit=_no_emit,
        markdown_host=MarkdownHost.detached(),
    )


# ---------------------------------------------------------------------------
# Sample scene data
# ---------------------------------------------------------------------------


@pytest.fixture
def simple_scene() -> dict[str, object]:
    """Minimal valid scene with one text element."""
    return {
        "type": "scene",
        "id": "test-scene-001",
        "layout": "rows",
        "elements": [
            {
                "kind": "text",
                "id": "txt-hello",
                "content": "Hello from Lux",
                "style": "heading",
            },
        ],
    }


@pytest.fixture
def interactive_scene() -> dict[str, object]:
    """Scene with interactive controls that generate events."""
    return {
        "type": "scene",
        "id": "test-scene-002",
        "layout": "rows",
        "elements": [
            {
                "kind": "text",
                "id": "title",
                "content": "Test Panel",
                "style": "heading",
            },
            {
                "kind": "slider",
                "id": "slider-temp",
                "label": "Temperature",
                "value": 50.0,
                "min": 0.0,
                "max": 100.0,
            },
            {
                "kind": "checkbox",
                "id": "chk-enable",
                "label": "Enable",
                "value": True,
            },
            {
                "kind": "button",
                "id": "btn-submit",
                "label": "Submit",
                "action": "submit",
            },
        ],
    }


@pytest.fixture
def image_scene(tmp_path: Path) -> dict[str, object]:
    """Scene with an image element pointing to a temp file."""
    img_path = tmp_path / "test.png"
    # 1x1 white PNG (minimal valid PNG)
    img_path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx"
        b"\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00"
        b"\x00\x00\x00IEND\xaeB`\x82"
    )
    return {
        "type": "scene",
        "id": "test-scene-img",
        "layout": "single",
        "elements": [
            {
                "kind": "image",
                "id": "img-test",
                "path": str(img_path),
                "alt": "Test image",
                "width": 100,
                "height": 100,
            },
            {
                "kind": "button",
                "id": "btn-approve",
                "label": "Approve",
                "action": "approve",
            },
        ],
    }


# ---------------------------------------------------------------------------
# Socket fixtures for integration tests
# ---------------------------------------------------------------------------


@pytest.fixture
def socket_pair() -> Generator[tuple[socket.socket, socket.socket]]:
    """Create a connected Unix domain socket pair for testing IPC."""
    with tempfile.TemporaryDirectory() as tmpdir:
        sock_path = Path(tmpdir) / "test.sock"
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(sock_path))
        server.listen(1)

        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect(str(sock_path))
        conn, _ = server.accept()

        try:
            yield client, conn
        finally:
            client.close()
            conn.close()
            server.close()
