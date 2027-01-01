"""Drive persisted mesh controls through the CLI and a private Hub process."""

from __future__ import annotations

import ssl
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from punt_lux.cli.__main__ import app
from punt_lux.display.connection.mesh_membership import MeshMembership
from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.display_log import DisplayLog
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.hub.mesh.roster_handoff import RosterHandoff
from tests.display._mtls_harness import LoopbackListener, MtlsMaterial
from tests.display.connection.connection_harness import ServedDisplay
from tests.pty.restart_rig import HubProcess, Sandbox, wait_until


def _cli(*args: str) -> str:
    result = subprocess.run(
        [str(Path(sys.executable).with_name("lux")), "hub", "mesh", *args],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def _withdraw_with_unwritable_state(directory: Path) -> None:
    """Refuse both atomic replacements in the isolated Hub until the retry."""
    marker = directory / "fail-renames"
    marker.touch()
    try:
        for action in ("off", "status"):
            result = subprocess.run(
                [str(Path(sys.executable).with_name("lux")), "hub", "mesh", action],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            assert result.returncode == 1, result.stdout
            assert "Room sharing off" in result.stderr
            assert "restart may restore the previous choice" in result.stderr
            assert "Retrying automatically" in result.stderr
    finally:
        marker.unlink()


@pytest.mark.integration
def test_persist_mesh_on_and_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    RoomsFile.at_home().write({"layout_id": "layout"})
    display_root = RoomsFile.at_home().path.parent
    material = MtlsMaterial(tmp_path)
    ca = material.ca
    anchor = tmp_path / "ca.pem"
    anchor.write_bytes(ca.certificate_pem())
    server = ca.trust_anchor().build_ssl_context()
    server.load_cert_chain(*material.write_pair(*ca.issue_leaf("localhost")))
    listener = LoopbackListener.serving(server)
    context = ca.trust_anchor().build_ssl_context(ssl.Purpose.SERVER_AUTH)
    authority = RosterHandoff.authority(context, "localhost")
    cert, key = material.write_pair(*ca.issue_leaf("local.example"))
    sandbox = Sandbox()
    directory = sandbox.home / ".punt-labs" / "lux"
    (sandbox.home / "sitecustomize.py").write_text(
        "import socket, sys\n"
        "from pathlib import Path\n"
        "socket.getfqdn = lambda name='': name or 'local.example'\n"
        "def refuse(event, args):\n"
        "    if event == 'os.rename':\n"
        "        target = Path(args[1])\n"
        "        if target.name.startswith(('withdraw-', 'consent-')):\n"
        "            if (target.parent / 'fail-renames').exists():\n"
        "                raise PermissionError('read-only test store')\n"
        "sys.addaudithook(refuse)\n",
        encoding="utf-8",
    )
    env = {
        "PYTHONPATH": str(sandbox.home),
        "LUX_DISPLAY_TLS_HOST": "localhost",
        "LUX_DISPLAY_TLS_PORT": str(listener.port),
        "LUX_DISPLAY_TLS_CA": str(anchor),
        "LUX_DISPLAY_TLS_CERT": str(cert),
        "LUX_DISPLAY_TLS_KEY": str(key),
        "XDG_RUNTIME_DIR": str(sandbox.home),
        "DISPLAY": ":197",
    }
    handoff = RosterHandoff(directory, authority)
    try:
        with ServedDisplay(PeerHandler.standard(DisplayLog()), cross_host=listener):
            monkeypatch.setenv("HOME", str(sandbox.home))
            first = HubProcess(sandbox, env)
            try:
                first.wait_listening()
                assert "off" in _cli("status")
                bad = CliRunner().invoke(
                    app,
                    [
                        "hub",
                        "mesh",
                        "on",
                        "--layout",
                        "layout",
                        "--host",
                        "8.8.8.8",
                        "--port",
                        "9456",
                    ],
                )
                assert bad.exit_code != 0 and "private" in bad.output
                assert "off" in _cli("status")
                assert "on" in _cli(
                    "on", "--layout", "layout", "--host", "127.0.0.1", "--port", "9456"
                )
                assert wait_until(lambda: handoff.current("layout") is not None, 10)
                assert "9456" in _cli("status")
            finally:
                first.stop()
            second = HubProcess(sandbox, env)
            try:
                second.wait_listening()
                assert "9456" in _cli("status")
                _withdraw_with_unwritable_state(directory)
                assert wait_until(lambda: handoff.current("layout") is None, 15)
                assert wait_until(
                    lambda: MeshMembership(display_root, "layout").revision == 2, 10
                )
                assert "off" in _cli("status")
            finally:
                second.stop()
        third = HubProcess(sandbox, env)
        try:
            third.wait_listening()
            assert "off" in _cli("status")
            assert "awaiting introductions" in _cli(
                "on", "--layout", "layout", "--host", "127.0.0.1", "--port", "9456"
            )
            assert "off" in _cli("off")
            assert handoff.current("layout") is None
        finally:
            third.stop()
    finally:
        sandbox.remove()
