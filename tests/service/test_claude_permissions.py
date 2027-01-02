"""Tests for ``ProjectPermissions``: lux's permission rules, repo-level only."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from punt_lux.service.claude_permissions import PermissionChange, ProjectPermissions
from punt_lux.service.permission_rules import LUX_RULES

_ALLOW = LUX_RULES["allow"]
_ASK = LUX_RULES["ask"]
_ALL = (*_ALLOW, *_ASK)


def _settings(root: Path) -> Path:
    return root / ".claude" / "settings.json"


def _write(root: Path, data: object) -> None:
    path = _settings(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def _allow(root: Path) -> list[str]:
    data = json.loads(_settings(root).read_text())
    allow: list[str] = data["permissions"]["allow"]
    return allow


class TestGrant:
    def test_creates_settings_with_every_rule(self, tmp_path: Path) -> None:
        change = ProjectPermissions(tmp_path).grant()
        assert change == PermissionChange(changed=_ALL)
        assert _allow(tmp_path) == sorted(_ALLOW)

    def test_keeps_other_settings_and_rules(self, tmp_path: Path) -> None:
        _write(tmp_path, {"env": {"A": "1"}, "permissions": {"allow": ["Read"]}})
        ProjectPermissions(tmp_path).grant()
        data = json.loads(_settings(tmp_path).read_text())
        assert data["env"] == {"A": "1"}
        assert data["permissions"]["allow"] == sorted(["Read", *_ALLOW])

    def test_adds_only_missing_rules(self, tmp_path: Path) -> None:
        _write(tmp_path, {"permissions": {"allow": [_ALL[0]]}})
        change = ProjectPermissions(tmp_path).grant()
        assert change.changed == _ALL[1:]

    def test_noop_does_not_rewrite(self, tmp_path: Path) -> None:
        ProjectPermissions(tmp_path).grant()
        before = _settings(tmp_path).stat().st_mtime_ns
        assert ProjectPermissions(tmp_path).grant() == PermissionChange()
        assert _settings(tmp_path).stat().st_mtime_ns == before

    def test_never_grants_dev_rules(self, tmp_path: Path) -> None:
        ProjectPermissions(tmp_path).grant()
        assert not [rule for rule in _allow(tmp_path) if "lux-dev" in rule]

    @pytest.mark.parametrize(
        ("content", "reason"),
        [
            ("{not json", "not valid JSON"),
            ("[]", "not a JSON object"),
            ('{"permissions": []}', "'permissions' is not an object"),
            ('{"permissions": {"allow": "x"}}', "'permissions.allow' is not a list"),
        ],
    )
    def test_refuses_malformed_settings(
        self, tmp_path: Path, content: str, reason: str
    ) -> None:
        _settings(tmp_path).parent.mkdir()
        _settings(tmp_path).write_text(content)
        change = ProjectPermissions(tmp_path).grant()
        assert reason in change.error
        assert _settings(tmp_path).read_text() == content

    def test_preserves_symlinked_settings_file(self, tmp_path: Path) -> None:
        target = tmp_path / "elsewhere.json"
        target.write_text("{}")
        (tmp_path / ".claude").mkdir()
        _settings(tmp_path).symlink_to(target)
        change = ProjectPermissions(tmp_path).grant()
        assert not change.error
        assert _settings(tmp_path).is_symlink()
        assert json.loads(target.read_text())["permissions"]["allow"] == sorted(_ALLOW)

    def test_preserves_symlinked_claude_dir(self, tmp_path: Path) -> None:
        outside = tmp_path / "outside"
        outside.mkdir()
        repo = tmp_path / "repo"
        repo.mkdir()
        (repo / ".claude").symlink_to(outside)
        change = ProjectPermissions(repo).grant()
        assert not change.error
        assert (repo / ".claude").is_symlink()
        assert (outside / "settings.json").is_file()

    def test_refuses_home_directory(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("HOME", str(tmp_path))
        change = ProjectPermissions(tmp_path).grant()
        assert "home directory" in change.error
        assert not (tmp_path / ".claude").exists()

    def test_lines_report_each_rule(self, tmp_path: Path) -> None:
        lines = ProjectPermissions(tmp_path).grant().lines("added to")
        assert len(lines) == 1
        assert all(rule in lines[0] for rule in _ALL)


class TestErrorsNameTheFile:
    @pytest.mark.parametrize(
        ("content", "reason"),
        [
            ("{", "is not valid JSON"),
            ("[]", "is not a JSON object"),
            ('{"permissions": []}', "'permissions' is not an object"),
            ('{"permissions": {"ask": "x"}}', "'permissions.ask' is not a list"),
        ],
    )
    def test_local_scope_error_names_the_local_file(
        self, tmp_path: Path, content: str, reason: str
    ) -> None:
        local = tmp_path / ".claude" / "settings.local.json"
        local.parent.mkdir()
        local.write_text(content)
        change = ProjectPermissions(tmp_path, "local").grant()
        assert ".claude/settings.local.json" in change.error
        assert reason in change.error

    def test_project_scope_error_names_the_project_file(self, tmp_path: Path) -> None:
        _write(tmp_path, [])
        change = ProjectPermissions(tmp_path).grant()
        assert change.error.startswith(".claude/settings.json is not")


class TestRevoke:
    def test_removes_exactly_lux_rules(self, tmp_path: Path) -> None:
        _write(
            tmp_path,
            {"permissions": {"allow": ["Read", *_ALLOW, "Bash(x)"], "ask": list(_ASK)}},
        )
        change = ProjectPermissions(tmp_path).revoke()
        assert change.changed == _ALL
        assert _allow(tmp_path) == ["Read", "Bash(x)"]

    def test_absent_settings_creates_nothing(self, tmp_path: Path) -> None:
        assert ProjectPermissions(tmp_path).revoke() == PermissionChange()
        assert not (tmp_path / ".claude").exists()

    def test_lines_empty_when_unchanged(self, tmp_path: Path) -> None:
        assert ProjectPermissions(tmp_path).revoke().lines("removed from") == []


class TestHardening:
    def test_refuses_invalid_utf8(self, tmp_path: Path) -> None:
        _settings(tmp_path).parent.mkdir()
        _settings(tmp_path).write_bytes(b"\xff\xfe{}")
        change = ProjectPermissions(tmp_path).grant()
        assert "not valid UTF-8" in change.error

    def test_does_not_follow_symlinked_lock(self, tmp_path: Path) -> None:
        victim = tmp_path / "victim.txt"
        victim.write_text("keep me")
        (tmp_path / ".claude").mkdir()
        (tmp_path / ".claude" / ".settings.json.punt-import.lock").symlink_to(victim)
        change = ProjectPermissions(tmp_path).grant()
        assert change.error
        assert victim.read_text() == "keep me"

    def test_accepts_a_string_root(self, tmp_path: Path) -> None:
        assert ProjectPermissions(str(tmp_path)).grant().changed == _ALL


class TestReport:
    def test_refusal_is_reported_even_when_quiet_and_exits(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        _settings(tmp_path).parent.mkdir()
        _settings(tmp_path).write_text("{not json")
        with pytest.raises(SystemExit) as exc:
            ProjectPermissions(tmp_path).report(add=True, quiet=True)
        assert exc.value.code == 1
        assert "Permissions not changed" in capsys.readouterr().err

    def test_quiet_success_prints_nothing(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        ProjectPermissions(tmp_path).report(add=True, quiet=True)
        assert capsys.readouterr().err == ""
        assert _allow(tmp_path) == sorted(_ALLOW)


def test_each_surface_is_allowed_broadly() -> None:
    assert _ALLOW == ("Bash(lux:*)", "mcp__plugin_lux_lux__*", "Skill(lux:*)")


@pytest.mark.parametrize("add", [True, False])
def test_legacy_flag_rule_is_stripped(tmp_path: Path, *, add: bool) -> None:
    settings = tmp_path / ".claude" / "settings.json"
    settings.parent.mkdir()
    ask = ["Bash(ls:*)", "Bash(lux -*)"]
    settings.write_text(json.dumps({"permissions": {"ask": ask}}))
    perms = ProjectPermissions(tmp_path)
    change = perms.grant() if add else perms.revoke()
    assert "Bash(lux -*)" in change.retired
    kept = json.loads(settings.read_text())["permissions"]["ask"]
    assert kept == sorted(["Bash(ls:*)", *(_ASK if add else ())])


_RETIRED_SERVICE_RULES = tuple(
    f"Bash(lux {group} {verb}:*)"
    for group in ("hub", "display")
    for verb in ("start", "stop", "restart", "doctor")
)


@pytest.mark.parametrize("add", [True, False])
def test_retired_service_rules_are_stripped(tmp_path: Path, *, add: bool) -> None:
    _write(
        tmp_path,
        {"permissions": {"ask": ["Bash(ls:*)", *_RETIRED_SERVICE_RULES]}},
    )
    perms = ProjectPermissions(tmp_path)
    change = perms.grant() if add else perms.revoke()
    assert set(_RETIRED_SERVICE_RULES) <= set(change.retired)
    kept = json.loads(_settings(tmp_path).read_text())["permissions"]["ask"]
    assert set(kept) == {"Bash(ls:*)", *(_ASK if add else ())}


@pytest.mark.parametrize("add", [True, False])
def test_retired_rules_are_reported_as_removed(tmp_path: Path, *, add: bool) -> None:
    _write(tmp_path, {"permissions": {"ask": list(_RETIRED_SERVICE_RULES)}})
    perms = ProjectPermissions(tmp_path)
    change = perms.grant() if add else perms.revoke()
    removed = [
        line
        for line in change.lines("added to" if add else "removed from")
        if line.startswith("Permissions removed from .claude/settings.json:")
    ]
    assert len(removed) == 1
    assert all(rule in removed[0] for rule in _RETIRED_SERVICE_RULES)


def test_second_grant_after_retiring_reports_no_change(tmp_path: Path) -> None:
    _write(tmp_path, {"permissions": {"ask": list(_RETIRED_SERVICE_RULES)}})
    ProjectPermissions(tmp_path).grant()
    before = _settings(tmp_path).read_bytes()
    second = ProjectPermissions(tmp_path).grant()
    assert second == PermissionChange()
    assert second.lines("added to") == []
    assert _settings(tmp_path).read_bytes() == before


def test_ask_set_is_exactly_the_install_commands() -> None:
    assert set(_ASK) == {
        "Bash(lux install:*)",
        "Bash(lux uninstall:*)",
        "Bash(lux hook:*)",
        "Bash(lux hub install:*)",
        "Bash(lux hub uninstall:*)",
        "Bash(lux display install:*)",
        "Bash(lux display uninstall:*)",
        "Bash(lux display serve:*)",
    }


_RETIRED_SWITCH_RULES = (
    "Bash(lux enable:*)",
    "Bash(lux disable:*)",
    "mcp__plugin_lux_lux__enablement",
)


@pytest.mark.parametrize("add", [True, False])
def test_turning_lux_on_or_off_strips_its_old_prompts(
    tmp_path: Path, *, add: bool
) -> None:
    _write(tmp_path, {"permissions": {"ask": ["Bash(ls:*)", *_RETIRED_SWITCH_RULES]}})
    perms = ProjectPermissions(tmp_path)
    change = perms.grant() if add else perms.revoke()
    assert set(change.retired) == set(_RETIRED_SWITCH_RULES)
    kept = json.loads(_settings(tmp_path).read_text())["permissions"]["ask"]
    assert set(kept) == {"Bash(ls:*)", *(_ASK if add else ())}


@pytest.mark.parametrize("verb", ["start", "stop", "restart", "doctor"])
def test_service_lifecycle_commands_do_not_ask(verb: str) -> None:
    assert [rule for rule in _ASK if f" {verb}:" in rule] == []


def test_no_flag_catch_all_asks() -> None:
    assert "Bash(lux -*)" not in _ASK
    assert "Bash(lux scene:*)" not in _ASK


def test_revoke_never_creates_an_absent_tier(tmp_path: Path) -> None:
    _write(tmp_path, {"permissions": {"allow": ["Read", *_ALLOW]}})
    ProjectPermissions(tmp_path).revoke()
    assert json.loads(_settings(tmp_path).read_text()) == {
        "permissions": {"allow": ["Read"]}
    }


def test_refuses_an_ask_tier_that_is_not_a_list(tmp_path: Path) -> None:
    _write(tmp_path, {"permissions": {"ask": "x"}})
    change = ProjectPermissions(tmp_path).grant()
    assert "permissions.ask" in change.error
    assert json.loads(_settings(tmp_path).read_text()) == {"permissions": {"ask": "x"}}
