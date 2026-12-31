"""Enroll through disposable SSH, then connect directly using the issued trust."""

from __future__ import annotations

import getpass
import os
import shutil
import socket
import subprocess
import sys
from collections.abc import Iterator
from contextlib import ExitStack
from pathlib import Path

import pytest

from punt_lux.wire.model import PingMessage, recv_message, send_message
from punt_lux.wire.model.messages.wire_vocabulary import CLIENT_VOCABULARY
from tests.trust.test_remote_host_acceptance import (
    _BINARY,
    _LOCAL,
    _LOCAL_HUB,
    _REMOTE,
    _REMOTE_HUB,
    _assert_trust_stays_local,
    _connect,
    _display,
    _settings,
    _shared_port,
    _trust,
)
from tests.wire.model.display_double import until

_SSHD = Path("/usr/sbin/sshd")


class DisposableSSH:
    def __init__(self, directory: Path, ssh_keygen: str) -> None:
        host_key = directory / "host_key"
        self.identity = directory / "client_key"
        for key in (host_key, self.identity):
            subprocess.run(
                [ssh_keygen, "-q", "-t", "ed25519", "-N", "", "-f", str(key)],
                check=True,
                timeout=10,
            )
        authorized_keys = directory / "authorized_keys"
        authorized_keys.write_bytes(self.identity.with_suffix(".pub").read_bytes())
        self.user = getpass.getuser()
        with socket.socket() as reservation:
            reservation.bind((_REMOTE, 0))
            self.port = int(reservation.getsockname()[1])
        config = directory / "sshd_config"
        config.write_text(
            f'ListenAddress {_REMOTE}\nPort {self.port}\nHostKey "{host_key}"\n'
            f'AuthorizedKeysFile "{authorized_keys}"\nPidFile "{directory / "pid"}"\n'
            f"AllowUsers {self.user}\nStrictModes no\nUsePAM no\n"
            "PasswordAuthentication no\nKbdInteractiveAuthentication no\n"
            "DisableForwarding yes\nPermitUserEnvironment no\nPermitUserRC no\n",
            encoding="utf-8",
        )
        self.log = directory / "sshd.log"
        self.process = subprocess.Popen(
            [str(_SSHD), "-D", "-E", str(self.log), "-f", str(config)],
            stdin=subprocess.DEVNULL,
        )

    def ready(self) -> bool:
        if self.process.poll() is not None:
            pytest.fail(f"disposable sshd exited: {self.log.read_text()}")
        try:
            with socket.create_connection((_REMOTE, self.port), timeout=0.2):
                return True
        except ConnectionRefusedError:
            return False

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=5)

    def enroll(
        self, host_a_dir: Path, host_b_dir: Path, port: int, answer: str
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                str(_BINARY),
                "accept",
                "--dir",
                str(host_a_dir),
                "--host",
                _REMOTE,
                "--port",
                str(port),
                "--enroll-port",
                "0",
                "--ssh",
                f"{self.user}@{_REMOTE}",
                "--remote-bin",
                str(_BINARY),
                "--remote-dir",
                str(host_b_dir),
                "--remote-host",
                _REMOTE_HUB,
                "--ssh-config",
                "/dev/null",
                "--ssh-option",
                f"Port={self.port}",
                "--ssh-option",
                f"IdentityFile={self.identity}",
                "--ssh-option",
                "IdentitiesOnly=yes",
                "--ssh-option",
                "StrictHostKeyChecking=no",
                "--ssh-option",
                "UserKnownHostsFile=/dev/null",
                "--ssh-option",
                "BatchMode=yes",
            ],
            input=answer,
            text=True,
            capture_output=True,
            timeout=15,
            check=False,
        )


@pytest.fixture
def disposable_ssh(tmp_path: Path) -> Iterator[DisposableSSH]:
    if not sys.platform.startswith("linux"):
        pytest.skip("PL-2879 exercises disposable OpenSSH on hosted Linux")
    if not _BINARY.exists():
        pytest.skip("run make go-build to exercise PL-2879 SSH enrollment")
    ssh_keygen = shutil.which("ssh-keygen")
    if not _SSHD.is_file() or ssh_keygen is None:
        pytest.skip("PL-2879 requires an installed OpenSSH server and ssh-keygen")
    ssh = DisposableSSH(tmp_path, ssh_keygen)
    try:
        assert until(ssh.ready, timeout=5), "disposable sshd did not listen"
        yield ssh
    finally:
        ssh.stop()


def test_ssh_enrollment_then_direct_mtls(
    disposable_ssh: DisposableSSH, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    port = _shared_port()
    for name in os.environ.copy():
        if name.startswith("LUX_DISPLAY_TLS_"):
            monkeypatch.delenv(name)
    display = tmp_path / "display"
    hub = tmp_path / "hub's trust"
    _trust("local", "--dir", str(display), "--host", _LOCAL_HUB, "--port", str(port))
    with ExitStack() as live:
        listener = _display(live, monkeypatch, display)
        local_settings = _settings(monkeypatch, display, "hub")
        local, peer = _connect(live, listener, local_settings, _LOCAL_HUB, _LOCAL)
        result = disposable_ssh.enroll(display, hub, port, "y\n")
        assert result.returncode == 0, result.stderr
        assert result.stderr.count(f"Approve Hub {_REMOTE_HUB} (sha256:") == 1
        assert "LUX_TRUST_TOKEN=" not in result.stderr
        assert "Run on the remote Hub" not in result.stderr
        _assert_trust_stays_local(display, hub)
        disposable_ssh.stop()
        with socket.socket() as probe:
            probe.settimeout(1)
            with pytest.raises(ConnectionRefusedError):
                probe.connect((_REMOTE, disposable_ssh.port))

        def remote_bound() -> bool:
            listener.accept_pending()
            try:
                with socket.create_connection((_REMOTE, port), timeout=0.2):
                    return True
            except ConnectionRefusedError:
                return False

        assert until(remote_bound, timeout=5), (
            "the Display did not bind its remote port"
        )
        remote_settings = _settings(monkeypatch, hub, "hub")
        remote, remote_peer = _connect(
            live, listener, remote_settings, _REMOTE_HUB, _REMOTE
        )
        ping = PingMessage(ts=1.0)
        for connection, accepted in ((local, peer), (remote, remote_peer)):
            send_message(connection, ping)
            assert recv_message(accepted, CLIENT_VOCABULARY) == ping


def test_ssh_enrollment_rejection_does_not_install_trust(
    disposable_ssh: DisposableSSH, tmp_path: Path
) -> None:
    display, hub = tmp_path / "display", tmp_path / "hub"
    port = _shared_port()
    _trust("local", "--dir", str(display), "--host", _LOCAL_HUB, "--port", str(port))
    result = disposable_ssh.enroll(display, hub, port, "n\n")
    assert result.returncode != 0
    assert result.stderr.count(f"Approve Hub {_REMOTE_HUB} (sha256:") == 1
    assert "hub enrollment not approved" in result.stderr
    for name in ("hub.key", "hub.pem", "display.json"):
        assert not (hub / name).exists()
