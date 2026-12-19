"""End-to-end tests: full display server + client lifecycle.

These tests start the actual display server as a subprocess and exercise
the full protocol path.  They require a GPU-capable environment (ImGui).

Run with: uv run pytest -m e2e
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

from punt_lux.hub.display_link import DisplayLink
from punt_lux.wire.model import ButtonElement, RemoteEventHandlerInvocation, TextElement
from punt_lux.wire.model.scene_presentation import ScenePresentation
from tests.link_access import generation_of, shown


def _short_sock_path() -> tuple[str, Path]:
    """Create a short temp dir + socket path (Unix sockets have ~104 char limit)."""
    d = tempfile.mkdtemp(prefix="lux-")
    return d, Path(d) / "d.sock"


def _wait_for_socket(
    sock_path: Path,
    proc: subprocess.Popen[bytes],
    timeout: float = 10.0,
) -> None:
    """Poll until the socket file appears, the process exits, or timeout."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if sock_path.exists():
            return
        rc = proc.poll()
        if rc is not None:
            stderr = proc.stderr.read().decode(errors="replace") if proc.stderr else ""
            msg = f"Display server exited with code {rc} before creating socket"
            if stderr:
                msg += f": {stderr[:500]}"
            raise RuntimeError(msg)
        time.sleep(0.1)
    msg = f"Display server did not create socket at {sock_path} within {timeout}s"
    raise TimeoutError(msg)


def _terminate(proc: subprocess.Popen[bytes]) -> None:
    """Terminate a subprocess, escalating to kill if needed."""
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


@pytest.mark.e2e
@pytest.mark.gui
class TestWalkingSkeleton:
    """Walking skeleton: display subprocess + client round-trip + interaction."""

    def test_scene_ack_and_ping(self) -> None:
        """Start display, connect, send scene with image+buttons, ping, shutdown."""
        short_dir, sock_path = _short_sock_path()
        # Create a minimal PNG for the image element
        img_path = Path(short_dir) / "test.png"
        img_path.write_bytes(
            b"\x89PNG\r\n\x1a\n"
            b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx"
            b"\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00"
            b"\x00\x00\x00IEND\xaeB`\x82"
        )

        proc = subprocess.Popen(
            [
                sys.executable,
                "-P",
                "-m",
                "punt_lux.cli",
                "display",
                "serve",
                "--socket",
                str(sock_path),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        try:
            _wait_for_socket(sock_path, proc)

            with DisplayLink.to_socket(
                sock_path,
                name="e2e-hub",
                kind="hub",
                auto_spawn=False,
                connect_timeout=5.0,
            ) as client:
                assert client.is_connected
                assert generation_of(client).ready is not None

                # Send scene with image + 2 buttons
                from punt_lux.wire.model import ImageElement

                acked = shown(
                    client,
                    "e2e-scene-1",
                    elements=[
                        ImageElement(
                            id="img1",
                            path=str(img_path),
                            alt="Test image",
                            width=100,
                            height=100,
                        ),
                        ButtonElement(id="btn-ok", label="OK", action="ok"),
                        ButtonElement(id="btn-cancel", label="Cancel", action="cancel"),
                    ],
                    presentation=ScenePresentation(
                        frame_id="e2e-scene-1", title="E2E Test"
                    ),
                )
                assert acked

                # Verify bidirectional communication with ping
                pong = client.desk.asks().ping()
                assert pong is not None
                assert pong.ts is not None
        finally:
            _terminate(proc)
            shutil.rmtree(short_dir, ignore_errors=True)

    def test_button_interaction_via_auto_click(self) -> None:
        """Display with --test-auto-click fires interaction events for buttons."""
        short_dir, sock_path = _short_sock_path()

        proc = subprocess.Popen(
            [
                sys.executable,
                "-P",
                "-m",
                "punt_lux.cli",
                "display",
                "serve",
                "--socket",
                str(sock_path),
                "--test-auto-click",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        try:
            _wait_for_socket(sock_path, proc)

            client = DisplayLink.to_socket(
                sock_path,
                name="e2e-hub",
                kind="hub",
                auto_spawn=False,
                connect_timeout=5.0,
            )
            events: list[RemoteEventHandlerInvocation] = []
            done = threading.Event()

            def _on_click(msg: RemoteEventHandlerInvocation) -> None:
                events.append(msg)
                if len(events) == 2:
                    done.set()

            client.events.set_fallback_handler(_on_click)
            try:
                client.connect()
                client.connect(listen=True)
                acked = shown(
                    client,
                    "e2e-click-test",
                    elements=[
                        TextElement(id="t1", content="Click test"),
                        ButtonElement(id="btn-a", label="Alpha", action="alpha"),
                        ButtonElement(id="btn-b", label="Beta", action="beta"),
                    ],
                )
                assert acked

                assert done.wait(timeout=10.0), "Expected 2 interaction events"
                actions = {e.action for e in events}
                assert actions == {"alpha", "beta"}
                assert all(e.value is True for e in events)
            finally:
                client.close()
        finally:
            _terminate(proc)
            shutil.rmtree(short_dir, ignore_errors=True)


@pytest.mark.e2e
def test_image_scene_fixture_path(image_scene: dict[str, object]) -> None:
    """Image scene fixture creates a valid PNG file."""
    elements = image_scene["elements"]
    assert isinstance(elements, list)
    img_element = elements[0]
    assert isinstance(img_element, dict)
    assert img_element["kind"] == "image"
    path = Path(str(img_element["path"]))
    assert path.exists()
    # Verify PNG magic bytes
    assert path.read_bytes()[:4] == b"\x89PNG"
