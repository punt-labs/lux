"""Exercise the report CLI and local receipts without a running Hub."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from punt_lux.cli.__main__ import app
from punt_lux.client.rest_transport import HttpResponse
from punt_lux.hub.publications import Publications, ReportDeniedError
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.wire.operations import SceneShown

if TYPE_CHECKING:
    from pathlib import Path

    from typer.testing import Result

    from punt_lux.client.rest_http_call import HttpCall


@dataclass
class ReportCLI:
    """Route only report POSTs to a private store and check both output streams."""

    source: Path
    store: Publications
    lose_reply: bool = False

    def request(self, call: HttpCall) -> HttpResponse:
        assert (call.method, call.path) == ("POST", "/reports")
        assert call.body is not None
        try:
            receipt = self.store.publish(json.loads(call.body))
        except ReportDeniedError:
            return HttpResponse(status=403, body=b"{}")
        except ValueError:
            return HttpResponse(status=422, body=b"{}")
        if self.lose_reply:
            self.lose_reply = False
            raise ConnectionError(str(receipt))
        return HttpResponse(status=200, body=json.dumps(receipt).encode())

    def run(self, command: str = "show", *flags: str) -> Result:
        args = ["scene", command, "daily", "--from", str(self.source), *flags]
        with (
            patch("punt_lux.client.report_job.LoopbackTransport", return_value=self),
            patch("punt_lux.cli.scene.connect_client") as connect,
        ):
            result = CliRunner().invoke(app, args)
            connect.assert_not_called()
        return result

    def accepted(self, command: str = "show", *flags: str) -> None:
        result = self.run(command, *flags)
        assert result.exit_code == 0, result.output
        assert result.stderr == ""
        if "--quiet" in flags:
            assert result.stdout == ""
        elif "--json" in flags:
            assert json.loads(result.stdout) == {"kind": "ok"}
        else:
            assert result.stdout == "Report accepted\n"

    def refused(self, command: str = "show", *, denied: bool = False) -> None:
        result = self.run(command)
        assert result.exit_code == 1
        assert result.stdout == ""
        expected = (
            "Report unavailable. Use lux scene resubmit after closure."
            if denied
            else "Report failed. Check Hub availability and passive elements."
        )
        assert result.stderr == expected + "\n"

    def credential(self, directory_name: str = "report-jobs") -> Path:
        directory = HubPaths().dir / directory_name
        (path,) = (p for p in directory.iterdir() if not p.suffix)
        return path


@pytest.fixture
def cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ReportCLI:
    monkeypatch.setenv("HOME", str(tmp_path))
    for key in ("LUX_TERM_SESSION", "TMUX", "LUX_REPORT_PROFILE"):
        monkeypatch.delenv(key, raising=False)
    paths = HubPaths()
    paths.prepare()
    paths.port_path.write_text("8430")
    source = tmp_path / "daily.json"
    source.write_text('{"elements":[{"kind":"text","content":"private total"}]}')
    return ReportCLI(source, Publications(paths.dir))


@pytest.mark.parametrize("flags", [(), ("--json",), ("--quiet",)])
def test_closed_report_requires_explicit_resubmit(
    cli: ReportCLI, flags: tuple[str, ...]
) -> None:
    cli.accepted("show", *flags)
    (first,) = cli.store.live()
    cli.store.revoke(first.frame)
    cli.refused(denied=True)
    assert not cli.store.live()
    cli.accepted("resubmit", *flags)
    (replacement,) = cli.store.live()
    assert replacement.frame != first.frame
    cli.accepted()
    assert [r.frame for r in cli.store.live()] == [replacement.frame]


def test_refresh_renews_for_72_hours_then_requires_resubmit(cli: ReportCLI) -> None:
    hour = 3600
    now = 0.0
    cli.store = Publications(cli.store.root, now=lambda: now)
    cli.accepted()
    (first,) = cli.store.live()
    assert first.deadline == 72 * hour
    now += 24 * hour
    cli.accepted()
    (updated,) = cli.store.live()
    assert updated.frame == first.frame
    assert updated.deadline == 96 * hour
    now = updated.deadline
    cli.refused(denied=True)
    assert not cli.store.live()
    cli.accepted("resubmit")
    (replacement,) = cli.store.live()
    assert replacement.frame != first.frame


def test_lost_reply_recovers_latest_body_per_profile(
    cli: ReportCLI, monkeypatch: pytest.MonkeyPatch
) -> None:
    cli.lose_reply = True
    cli.refused()
    (first,) = cli.store.live()
    cli.source.write_text('{"elements":[{"kind":"text","content":"updated"}]}')
    cli.accepted()
    (updated,) = cli.store.live()
    assert updated.frame == first.frame
    assert "updated" in updated.body
    monkeypatch.setenv("LUX_REPORT_PROFILE", "another-job")
    cli.accepted()
    assert len(cli.store.live()) == 2


def test_lost_receipt_without_recovery_proof_refuses_show(cli: ReportCLI) -> None:
    cli.accepted()
    (first,) = cli.store.live()
    receipt = cli.credential()
    journal = HubPaths().dir / "report-journal" / receipt.name
    if journal.exists():
        journal.rename(cli.source.with_suffix(".journal"))
    receipt.rename(cli.source.with_suffix(".lost"))
    cli.source.write_text('{"elements":[{"kind":"text","content":"new"}]}')
    cli.refused(denied=True)
    assert cli.store.live() == [first]


def test_journal_recovers_missing_receipt_for_same_report(cli: ReportCLI) -> None:
    cli.accepted()
    (first,) = cli.store.live()
    receipt = cli.credential()
    saved = receipt.read_bytes()
    receipt.rename(cli.source.with_suffix(".lost"))
    cli.source.write_text('{"elements":[{"kind":"text","content":"new"}]}')
    cli.accepted()
    (updated,) = cli.store.live()
    assert updated.frame == first.frame
    assert "new" in updated.body
    assert receipt.read_bytes() == saved


def test_invalid_token_cannot_replace_or_recreate_on_show(cli: ReportCLI) -> None:
    cli.accepted()
    before = cli.store.live()
    path = cli.credential("report-journal")
    receipt = json.loads(path.read_bytes())
    receipt["token"] = "0" * 64
    path.write_text(json.dumps(receipt))
    cli.refused(denied=True)
    assert cli.store.live() == before


def test_damaged_journal_does_not_authorize_resubmission(cli: ReportCLI) -> None:
    cli.accepted()
    before = cli.store.live()
    cli.credential("report-journal").write_text("private broken receipt")
    cli.refused("resubmit")
    assert cli.store.live() == before


def test_presentation_override_has_no_scene_fallback(cli: ReportCLI) -> None:
    cli.source.write_text(
        '{"title":"override","elements":[{"kind":"text","content":"private"}]}'
    )
    result = cli.run()
    assert result.exit_code == 1
    assert result.stdout == ""
    assert result.stderr == (
        "Outside reports accept only elements. Remove presentation fields.\n"
    )
    assert not cli.store.live()


def test_interactive_action_has_no_scene_fallback(cli: ReportCLI) -> None:
    cli.source.write_text('{"elements":[{"kind":"button","label":"private action"}]}')
    cli.refused()
    assert not cli.store.live()


@pytest.mark.parametrize("command", ["show", "resubmit"])
def test_invalid_file_stops_before_publication(cli: ReportCLI, command: str) -> None:
    cli.source.write_text('{"elements":"private content"')
    result = cli.run(command)
    assert result.exit_code == 2
    assert "invalid JSON" in result.stderr
    assert "private content" not in result.output
    assert not cli.store.live()


def test_missing_hub(cli: ReportCLI) -> None:
    HubPaths().port_path.rename(cli.source.with_suffix(".offline"))
    cli.refused()
    assert not cli.store.live()


def test_terminal_file_uses_scene_unless_in_tmux(
    cli: ReportCLI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LUX_TERM_SESSION", "0a1b2c3d.1")
    with (
        patch("punt_lux.cli.scene.connect_client") as connect,
        patch("punt_lux.client.report_job.LoopbackTransport") as transport,
    ):
        connect.return_value.render.return_value = SceneShown(scene_id="daily")
        args = ["scene", "show", "daily", "--from", str(cli.source)]
        result = CliRunner().invoke(app, args)
        transport.assert_not_called()
        assert result.exit_code == 0, result.output
        assert "shown:daily" in result.stdout
        connect.return_value.render.assert_called_once()
    assert not cli.store.live()
    monkeypatch.setenv("TMUX", "private,1,0")
    cli.accepted()
    assert len(cli.store.live()) == 1
