"""Exercise Lux repository enablement against the real git index and worktree."""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastmcp import Client
from typer.testing import CliRunner

from punt_lux.cli.__main__ import app
from punt_lux.kernel.checkout import PERSONAL, SHARED, Checkout, Scope
from punt_lux.service.activation_file import ActivationFile
from punt_lux.service.claude_import import ClaudeImport
from punt_lux.service.display_mode_store import DisplayModeStore
from punt_lux.service.display_preference import DEFAULT_CONFIG_PATH, LEGACY_CONFIG_PATH
from punt_lux.service.enablement import Action, Enablement
from punt_lux.tools import mcp
from punt_lux.wire.operations import DisplayModeState

ROOT = Path(__file__).resolve().parents[2]


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        [
            shutil.which("git") or "/usr/bin/git",
            "-C",
            str(root),
            "-c",
            "user.name=Lux Test",
            "-c",
            "user.email=lux@example.test",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def named_plugin_hook(tmp_path_factory: pytest.TempPathFactory, name: str) -> Path:
    """Return the session-start hook of a plugin copy whose manifest says ``name``.

    The hook deploys commands only under the released name, and the repository
    holds the dev name between releases and the released name on a release
    tag, so a test that runs the hook names the state it means.
    """
    plugin = tmp_path_factory.mktemp(f"plugin-{name}") / "plugin"
    shutil.copytree(ROOT / "plugin", plugin)
    manifest = plugin / ".claude-plugin/plugin.json"
    data = json.loads(manifest.read_text())
    data["name"] = name
    manifest.write_text(json.dumps(data, indent=2) + "\n")
    return plugin / "hooks/session-start.sh"


@pytest.fixture
def released_hook(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return named_plugin_hook(tmp_path_factory, "lux")


@pytest.fixture
def dev_hook(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return named_plugin_hook(tmp_path_factory, "lux-dev")


@pytest.fixture
def checkout(tmp_path: Path) -> Checkout:
    git(tmp_path, "init", "--quiet")
    (tmp_path / ".gitignore").write_bytes((ROOT / ".gitignore").read_bytes())
    git(tmp_path, "add", ".gitignore")
    git(tmp_path, "commit", "-qm", "baseline")
    return Checkout(tmp_path)


def test_dev_plugin_deploys_no_commands(
    checkout: Checkout,
    dev_hook: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    monkeypatch.chdir(checkout.root)
    home = tmp_path_factory.mktemp("lux-fake-home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", f"{Path(sys.executable).parent}:/usr/bin:/bin")
    run = subprocess.run(
        [
            shutil.which("bash") or "/bin/bash",
            str(dev_hook),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert run.stdout == run.stderr == ""
    assert not (home / ".claude/commands").exists()
    assert git(checkout.root, "status", "--porcelain") == ""


def test_default_scope_and_both_startup_states_are_clean(
    checkout: Checkout,
    released_hook: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    monkeypatch.chdir(checkout.root)
    home = tmp_path_factory.mktemp("lux-fake-home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", f"{Path(sys.executable).parent}:/usr/bin:/bin")
    cli = CliRunner()
    off = subprocess.run(
        [
            shutil.which("bash") or "/bin/bash",
            str(released_hook),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert off.stdout == off.stderr == ""
    alias = home / ".claude/commands/lux.md"
    assert alias.read_bytes() == (ROOT / "plugin/commands/lux.md").read_bytes()
    assert list(alias.parent.iterdir()) == [alias]
    assert git(checkout.root, "status", "--porcelain") == ""
    for command in ("enable", "enable", "disable", "disable"):
        result = cli.invoke(app, [command])
        assert result.exit_code == 0, result.output
        assert (checkout.root / PERSONAL / "enabled").exists() == (command == "enable")
        assert (checkout.root / ".claude/settings.local.json").is_file()
        assert not (checkout.root / ".claude/settings.json").exists()
        assert git(checkout.root, "status", "--porcelain") == ""
    result = cli.invoke(app, ["enable", "--scope", "project"])
    assert result.exit_code == 0, result.output
    assert checkout.state().deciding_file == checkout.root / SHARED / "enabled"
    git(checkout.root, "add", "CLAUDE.md", ".claude/settings.json", str(SHARED))
    git(checkout.root, "commit", "-qm", "shared enablement")
    subprocess.run(
        [
            shutil.which("bash") or "/bin/bash",
            str(released_hook),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert git(checkout.root, "status", "--porcelain") == ""
    for command in ("enable", "disable", "disable", "enable", "enable"):
        result = cli.invoke(app, [command, "--scope", "project"])
        assert result.exit_code == 0, result.output
        if command == "enable":
            assert git(checkout.root, "status", "--porcelain") == ""
    for command in ("disable", "disable", "enable", "enable"):
        result = cli.invoke(app, [command])
        assert result.exit_code == 0, result.output
        assert checkout.state().enabled == (command == "enable")
        assert (checkout.root / PERSONAL / "disabled").exists() == (
            command == "disable"
        )
        assert not (checkout.root / PERSONAL / "enabled").exists()
        assert git(checkout.root, "status", "--porcelain") == ""


@pytest.mark.parametrize(
    ("markers", "enabled", "deciding"),
    [
        ((), False, SHARED / "enabled"),
        ((SHARED / "enabled",), True, SHARED / "enabled"),
        ((PERSONAL / "enabled",), True, PERSONAL / "enabled"),
        ((SHARED / "enabled", PERSONAL / "disabled"), False, PERSONAL / "disabled"),
        ((SHARED / "opt-out",), False, SHARED / "opt-out"),
        (
            (PERSONAL / "enabled", SHARED / "opt-out", PERSONAL / "disabled"),
            False,
            SHARED / "opt-out",
        ),
    ],
)
def test_effective_state(
    checkout: Checkout, markers: tuple[Path, ...], enabled: bool, deciding: Path
) -> None:
    for marker in markers:
        path = checkout.root / marker
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    result = checkout.state()
    assert result.enabled is enabled
    assert result.deciding_file == checkout.root / deciding


def test_pinned_guide_refresh_and_protected_paths(checkout: Checkout) -> None:
    update = Enablement(checkout, "project")
    update.apply("enable")
    guide = checkout.root / SHARED / "CLAUDE.md"
    guide.write_text("Version previously deposited\n")
    config = checkout.root / SHARED / "config.yaml"
    config.write_text("repository-owned\n")
    update.apply("enable")
    assert guide.read_text() == "Version previously deposited\n"
    update.apply("enable", refresh=True)
    assert (
        guide.read_bytes() == (ROOT / "src/punt_lux/service/lux-guide.md").read_bytes()
    )
    assert config.read_text() == "repository-owned\n"
    manifest = guide.with_name(".vendored-manifest")
    manifest.write_text("[]\n")
    with pytest.raises(ValueError, match="occupied"):
        update.apply("enable", refresh=True)
    update.apply("disable")
    assert guide.exists()


def test_local_refresh_updates_pinned_guide_when_project_enabled(
    checkout: Checkout,
) -> None:
    local = Enablement(checkout, "local")
    local.apply("enable")
    Enablement(checkout, "project").apply("enable")
    guide = checkout.root / PERSONAL / "CLAUDE.md"
    shared_guide = checkout.root / SHARED / "CLAUDE.md"
    guide.write_text("Pinned local version\n")
    shared_guide.write_text("Pinned project version\n")
    local.apply("enable")
    assert guide.read_text() == "Pinned local version\n"
    state = local.apply("enable", refresh=True)
    assert (
        guide.read_bytes() == (ROOT / "src/punt_lux/service/lux-guide.md").read_bytes()
    )
    assert shared_guide.read_text() == "Pinned project version\n"
    assert state.deciding_file == checkout.root / SHARED / "enabled"
    assert (checkout.root / PERSONAL / "enabled").exists()
    assert (checkout.root / "CLAUDE.local.md").read_bytes()


def test_inherited_local_enable_removes_retired_rules_from_local_settings_only(
    checkout: Checkout,
) -> None:
    Enablement(checkout, "project").apply("enable")
    tracked = checkout.root / ".claude/settings.json"
    tracked_before = tracked.read_bytes()
    retired = [
        f"Bash(lux {group} {verb}:*)"
        for group in ("hub", "display")
        for verb in ("start", "stop", "restart", "doctor")
    ]
    local = checkout.root / ".claude/settings.local.json"
    local.write_text(json.dumps({"permissions": {"ask": ["Bash(ls:*)", *retired]}}))
    state = Enablement(checkout, "local").apply("enable")
    assert json.loads(local.read_text()) == {"permissions": {"ask": ["Bash(ls:*)"]}}
    assert tracked.read_bytes() == tracked_before
    assert state.notice is not None
    assert all(rule in state.notice for rule in retired)


def test_inherited_local_refresh_notice_follows_the_removal_line(
    checkout: Checkout,
) -> None:
    Enablement(checkout, "project").apply("enable")
    local = checkout.root / ".claude/settings.local.json"
    local.write_text(json.dumps({"permissions": {"ask": ["Bash(lux hub stop:*)"]}}))
    state = Enablement(checkout, "local").apply("enable", refresh=True)
    assert state.notice is not None
    removal, refresh = state.notice.splitlines()
    assert removal.startswith("Permissions removed from .claude/settings.local.json:")
    assert refresh == "No active local Lux guide to refresh; guide files unchanged."


_SWITCH_RULES = (
    "Bash(lux enable:*)",
    "Bash(lux disable:*)",
    "mcp__plugin_lux_lux__enablement",
)


def _old_prompts(path: Path) -> None:
    path.parent.mkdir(exist_ok=True)
    ask = ["Bash(ls:*)", *_SWITCH_RULES]
    path.write_text(json.dumps({"permissions": {"ask": ask}}))


def _asks(path: Path) -> set[str]:
    return set(json.loads(path.read_text())["permissions"].get("ask", []))


@pytest.mark.parametrize("action", ["enable", "disable"])
@pytest.mark.parametrize("project_enabled", [False, True])
def test_personal_switch_removes_old_prompts_from_local_settings_only(
    checkout: Checkout, action: Action, *, project_enabled: bool
) -> None:
    if project_enabled:
        Enablement(checkout, "project").apply("enable")
    shared = checkout.root / ".claude/settings.json"
    _old_prompts(shared)
    shared_before = shared.read_bytes()
    local = checkout.root / ".claude/settings.local.json"
    _old_prompts(local)
    state = Enablement(checkout, "local").apply(action)
    assert _asks(local).isdisjoint(_SWITCH_RULES)
    assert "Bash(ls:*)" in _asks(local)
    assert shared.read_bytes() == shared_before
    assert state.notice is not None
    assert all(rule in state.notice for rule in _SWITCH_RULES)


@pytest.mark.parametrize("action", ["enable", "disable"])
def test_project_switch_removes_old_prompts_from_shared_settings_only(
    checkout: Checkout, action: Action
) -> None:
    local = checkout.root / ".claude/settings.local.json"
    _old_prompts(local)
    local_before = local.read_bytes()
    shared = checkout.root / ".claude/settings.json"
    _old_prompts(shared)
    state = Enablement(checkout, "project").apply(action)
    assert _asks(shared).isdisjoint(_SWITCH_RULES)
    assert "Bash(ls:*)" in _asks(shared)
    assert local.read_bytes() == local_before
    assert state.notice is not None
    assert all(rule in state.notice for rule in _SWITCH_RULES)


@pytest.mark.parametrize("action", ["enable", "disable"])
def test_failed_switch_restores_the_old_prompts(
    checkout: Checkout, monkeypatch: pytest.MonkeyPatch, action: Action
) -> None:
    update = Enablement(checkout, "project")
    if action == "disable":
        update.apply("enable")
    settings = checkout.root / ".claude/settings.json"
    _old_prompts(settings)
    before = settings.read_bytes()
    marker = checkout.root / SHARED / "enabled"
    asks_at_failure: list[set[str]] = []
    write, unlink = ActivationFile.write, Path.unlink

    def fail() -> None:
        asks_at_failure.append(_asks(settings))
        msg = "simulated marker failure"
        raise OSError(msg)

    def fail_marker_write(file: ActivationFile, data: bytes) -> None:
        if file.path == marker:
            fail()
        write(file, data)

    def fail_marker_unlink(path: Path, missing_ok: bool = False) -> None:
        if path == marker:
            fail()
        unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(ActivationFile, "write", fail_marker_write)
    monkeypatch.setattr(Path, "unlink", fail_marker_unlink)
    with pytest.raises(OSError, match="marker failure"):
        update.apply(action)
    assert asks_at_failure[0].isdisjoint(_SWITCH_RULES)
    assert settings.read_bytes() == before


@pytest.fixture
def lock_unignored_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Checkout:
    """A checkout whose .gitignore leaves the settings lock file visible.

    Global and system git config are ignored so a developer's own excludes file
    cannot hide the lock file from the privacy check.
    """
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    git(tmp_path, "init", "--quiet")
    (tmp_path / ".gitignore").write_text(
        ".claude/settings.local.json\nCLAUDE.local.md\n.punt-labs/local/\n"
    )
    git(tmp_path, "add", ".gitignore")
    git(tmp_path, "commit", "-qm", "baseline")
    return Checkout(tmp_path)


def test_inherited_local_enable_with_nothing_to_strip_needs_no_private_lock(
    lock_unignored_checkout: Checkout,
) -> None:
    Enablement(lock_unignored_checkout, "project").apply("enable")
    state = Enablement(lock_unignored_checkout, "local").apply("enable")
    assert state.enabled
    assert state.notice is None


def test_inherited_local_enable_with_clean_settings_leaves_git_status_unchanged(
    lock_unignored_checkout: Checkout,
) -> None:
    root = lock_unignored_checkout.root
    Enablement(lock_unignored_checkout, "project").apply("enable")
    local = root / ".claude/settings.local.json"
    local.write_text(json.dumps({"permissions": {"ask": ["Bash(ls:*)"]}}))
    before = git(root, "status", "--porcelain", "--untracked-files=all")
    Enablement(lock_unignored_checkout, "local").apply("enable")
    assert git(root, "status", "--porcelain", "--untracked-files=all") == before
    assert not (root / ".claude/.settings.local.json.punt-import.lock").exists()


def test_inherited_local_enable_with_clean_settings_works_in_a_read_only_claude_dir(
    lock_unignored_checkout: Checkout,
) -> None:
    claude = lock_unignored_checkout.root / ".claude"
    Enablement(lock_unignored_checkout, "project").apply("enable")
    (claude / "settings.local.json").write_text("{}")
    claude.chmod(0o555)
    try:
        state = Enablement(lock_unignored_checkout, "local").apply("enable")
    finally:
        claude.chmod(0o755)
    assert state.enabled


def test_refused_strip_leaves_no_lock_file(
    lock_unignored_checkout: Checkout,
) -> None:
    root = lock_unignored_checkout.root
    Enablement(lock_unignored_checkout, "project").apply("enable")
    (root / ".claude/settings.local.json").write_text(
        json.dumps({"permissions": {"ask": ["Bash(lux hub stop:*)"]}})
    )
    with pytest.raises(ValueError, match="ignored and untracked"):
        Enablement(lock_unignored_checkout, "local").apply("enable")
    assert not (root / ".claude/.settings.local.json.punt-import.lock").exists()


def test_inherited_local_enable_names_a_malformed_local_settings_file(
    checkout: Checkout,
) -> None:
    Enablement(checkout, "project").apply("enable")
    (checkout.root / ".claude/settings.local.json").write_text("{")
    with pytest.raises(
        ValueError, match=r"\.claude/settings\.local\.json is not valid"
    ):
        Enablement(checkout, "local").apply("enable")


def test_inherited_local_enable_refuses_to_strip_when_the_lock_is_not_private(
    lock_unignored_checkout: Checkout,
) -> None:
    Enablement(lock_unignored_checkout, "project").apply("enable")
    local = lock_unignored_checkout.root / ".claude/settings.local.json"
    original = json.dumps({"permissions": {"ask": ["Bash(lux hub stop:*)"]}})
    local.write_text(original)
    with pytest.raises(ValueError, match="ignored and untracked"):
        Enablement(lock_unignored_checkout, "local").apply("enable")
    assert local.read_text() == original


def test_inherited_local_enable_holds_the_settings_lock_for_the_whole_batch(
    checkout: Checkout, monkeypatch: pytest.MonkeyPatch
) -> None:
    Enablement(checkout, "project").apply("enable")
    local = ActivationFile(checkout.root / ".claude/settings.local.json")
    local.path.write_text(
        json.dumps({"permissions": {"ask": ["Bash(lux hub stop:*)"]}})
    )
    held: list[bool] = []

    def probe(_self: object) -> None:
        with local.lock_path.open("w") as other:
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                held.append(True)
            else:
                held.append(False)

    monkeypatch.setattr("punt_lux.service.enablement._ActivationMarkers.unmute", probe)
    Enablement(checkout, "local").apply("enable")
    assert held == [True]


def test_inherited_local_enable_without_local_settings_creates_none(
    checkout: Checkout,
) -> None:
    Enablement(checkout, "project").apply("enable")
    Enablement(checkout, "local").apply("enable")
    assert not (checkout.root / ".claude/settings.local.json").exists()


@pytest.mark.parametrize("previously_enabled", [False, True])
def test_local_refresh_skips_when_no_local_guide_is_imported(
    checkout: Checkout, monkeypatch: pytest.MonkeyPatch, previously_enabled: bool
) -> None:
    local = Enablement(checkout, "local")
    if previously_enabled:
        local.apply("enable")
        local.apply("disable")
    Enablement(checkout, "project").apply("enable")
    directory = checkout.root / PERSONAL
    before = {p: p.read_bytes() for p in directory.rglob("*") if p.is_file()}
    monkeypatch.chdir(checkout.root)
    result = CliRunner().invoke(app, ["enable", "--scope", "local", "--refresh"])
    assert result.exit_code == 0
    assert (
        "No active local Lux guide to refresh; guide files unchanged." in result.output
    )
    after = {p: p.read_bytes() for p in directory.rglob("*") if p.is_file()}
    assert before == after


def test_local_enable_with_skipped_refresh_clears_disabled_marker(
    checkout: Checkout, monkeypatch: pytest.MonkeyPatch
) -> None:
    Enablement(checkout, "project").apply("enable")
    Enablement(checkout, "local").apply("disable")
    marker = checkout.root / PERSONAL / "disabled"
    assert marker.is_file()
    monkeypatch.chdir(checkout.root)
    result = CliRunner().invoke(app, ["enable", "--scope", "local", "--refresh"])
    assert result.exit_code == 0
    assert "Lux repo integration: enabled" in result.output
    assert "No active local Lux guide to refresh" in result.output
    assert not marker.exists()
    assert not (marker.parent / "CLAUDE.md").exists()
    assert not (marker.parent / ".vendored-manifest").exists()


def test_skipped_local_refresh_is_reported_as_json(
    checkout: Checkout, monkeypatch: pytest.MonkeyPatch
) -> None:
    Enablement(checkout, "project").apply("enable")
    monkeypatch.chdir(checkout.root)
    result = CliRunner().invoke(
        app, ["enable", "--scope", "local", "--refresh", "--json"]
    )
    assert result.exit_code == 0
    notice = "No active local Lux guide to refresh; guide files unchanged."
    assert json.loads(result.output) == {
        "enabled": True,
        "deciding_file": str(checkout.root / SHARED / "enabled"),
        "notice": notice,
    }


def test_json_report_carries_removed_permissions_in_notice(
    checkout: Checkout, monkeypatch: pytest.MonkeyPatch
) -> None:
    Enablement(checkout, "project").apply("enable")
    local = checkout.root / ".claude/settings.local.json"
    local.write_text(json.dumps({"permissions": {"ask": ["Bash(lux hub stop:*)"]}}))
    monkeypatch.chdir(checkout.root)
    result = CliRunner().invoke(app, ["enable", "--scope", "local", "--json"])
    assert result.exit_code == 0
    report = json.loads(result.output)
    assert "refresh_notice" not in report
    assert report["notice"].startswith(
        "Permissions removed from .claude/settings.local.json:"
    )


def test_opt_out_refusal_leaves_both_scopes_untouched(checkout: Checkout) -> None:
    update = Enablement(checkout, "project")
    marker = checkout.root / SHARED / "opt-out"
    assert update.apply("disable", opt_out=True).deciding_file == marker
    scopes: tuple[Scope, ...] = ("project", "local")
    for scope in scopes:
        with pytest.raises(ValueError, match="opt-out"):
            Enablement(checkout, scope).apply("enable")
    assert list(marker.parent.iterdir()) == [marker]
    assert not (checkout.root / ".claude").exists()
    assert update.apply("enable", clear_opt_out=True).enabled
    assert not marker.exists()


def test_personal_write_refuses_tracked_and_symlinked_hosts(checkout: Checkout) -> None:
    host = checkout.root / "CLAUDE.local.md"
    target = checkout.root / "CLAUDE.md"
    target.write_text("shared\n")
    host.symlink_to(target)
    edit = Enablement(checkout, "local")
    with pytest.raises(ValueError, match="ignored and untracked"):
        edit.apply("enable")
    assert target.read_text() == "shared\n"
    host.unlink()
    host.write_text("tracked by mistake\n")
    git(checkout.root, "add", "-f", host.name)
    with pytest.raises(ValueError, match="ignored and untracked"):
        edit.apply("enable")
    assert host.read_text() == "tracked by mistake\n"


def test_opencode_activation_migrates_the_existing_display_preference(
    checkout: Checkout,
) -> None:
    legacy = checkout.root / LEGACY_CONFIG_PATH
    legacy.parent.mkdir()
    original = '---\ndisplay: "y"\n---\n'
    legacy.write_text(original)
    Enablement(checkout, "local", "opencode").apply("enable")
    assert (checkout.root / DEFAULT_CONFIG_PATH).is_file()
    assert legacy.read_text() == original


def test_display_migrates_to_local_and_worktree_writes_main_checkout(
    checkout: Checkout, tmp_path_factory: pytest.TempPathFactory
) -> None:
    git(
        checkout.root,
        "worktree",
        "add",
        "--detach",
        str(tmp_path_factory.mktemp("lux-linked")),
    )
    linked = next(
        Path(line.removeprefix("worktree "))
        for line in git(checkout.root, "worktree", "list", "--porcelain").splitlines()[
            1:
        ]
        if line.startswith("worktree ")
    )
    legacy = checkout.root / LEGACY_CONFIG_PATH
    legacy.parent.mkdir()
    original = '---\ndisplay: "y"\n---\n'
    legacy.write_text(original)
    # The canonical .gitignore ignores the legacy path; old checkouts tracked it.
    git(checkout.root, "add", "-f", str(LEGACY_CONFIG_PATH))
    git(checkout.root, "commit", "-qm", "old display mode")
    nested = linked / "nested"
    nested.mkdir()
    mode = DisplayModeStore(str(nested)).read()
    assert mode == DisplayModeState(mode="on")
    Enablement(Checkout(linked), "local").apply("enable")
    local = checkout.root / DEFAULT_CONFIG_PATH
    assert 'display: "y"' in local.read_text()
    assert DisplayModeStore(str(nested)).write("n") is None
    assert 'display: "n"' in local.read_text()
    assert legacy.read_text() == original
    assert not (linked / DEFAULT_CONFIG_PATH).exists()
    nested.rmdir()
    assert git(checkout.root, "status", "--porcelain") == ""
    assert git(linked, "status", "--porcelain") == ""


def test_display_preference_uses_invoking_worktree_when_main_is_bare(
    checkout: Checkout, tmp_path_factory: pytest.TempPathFactory
) -> None:
    bare = tmp_path_factory.mktemp("lux-bare")
    linked = tmp_path_factory.mktemp("lux-from-bare")
    git(checkout.root, "clone", "--bare", ".", str(bare))
    git(bare, "worktree", "add", "--detach", str(linked), "HEAD")
    store = DisplayModeStore(str(linked))
    assert store.write("y") is None
    assert store.read() == DisplayModeState(mode="on")
    assert (linked / DEFAULT_CONFIG_PATH).is_file()
    assert not (bare / DEFAULT_CONFIG_PATH).exists()
    assert git(linked, "status", "--porcelain") == ""


def test_occupied_manifest_leaves_enablement_files_untouched(
    checkout: Checkout,
) -> None:
    directory = checkout.root / SHARED
    (directory / ".vendored-manifest").mkdir(parents=True)
    with pytest.raises(IsADirectoryError):
        Enablement(checkout, "project").apply("enable")
    assert not (directory / "enabled").exists()
    assert not (directory / "CLAUDE.md").exists()
    assert not (checkout.root / "CLAUDE.md").exists()
    assert not (checkout.root / ".claude/settings.json").exists()
    assert git(checkout.root, "status", "--porcelain") == ""


@pytest.mark.parametrize("filename", [".vendored-manifest", "enabled"])
def test_late_enable_write_failure_restores_existing_files(
    checkout: Checkout, monkeypatch: pytest.MonkeyPatch, filename: str
) -> None:
    directory = checkout.root / SHARED
    directory.mkdir(parents=True)
    host = checkout.root / "CLAUDE.md"
    target = checkout.root / "user-notes.md"
    target.write_bytes(b"User notes\r\n")
    target.chmod(0o640)
    host.symlink_to(target)
    settings = checkout.root / ".claude/settings.json"
    settings.parent.mkdir()
    settings.write_bytes(b'{"permissions":{"allow":["Bash(echo hello)"]}}\n')
    original = settings.read_bytes()
    write = ActivationFile.write

    def fail_write(file: ActivationFile, data: bytes) -> None:
        if file.path == directory / filename:
            msg = "simulated late write failure"
            raise OSError(msg)
        write(file, data)

    monkeypatch.setattr(ActivationFile, "write", fail_write)
    with pytest.raises(OSError, match="late write failure"):
        Enablement(checkout, "project").apply("enable")
    assert host.is_symlink()
    assert target.read_bytes() == b"User notes\r\n"
    assert target.stat().st_mode & 0o777 == 0o640
    assert settings.read_bytes() == original
    assert list(directory.iterdir()) == []


@pytest.mark.parametrize("action", ["enable", "disable"])
def test_invalid_settings_leave_integration_untouched(
    checkout: Checkout, action: Action
) -> None:
    update = Enablement(checkout, "project")
    if action == "disable":
        update.apply("enable")
    host = checkout.root / "CLAUDE.md"
    original = host.read_bytes() if host.exists() else None
    settings = checkout.root / ".claude/settings.json"
    settings.parent.mkdir(exist_ok=True)
    settings.write_text('{"permissions":{"allow":false}}')
    with pytest.raises(ValueError, match="is not a list"):
        update.apply(action)
    assert (host.read_bytes() if host.exists() else None) == original
    assert checkout.state().enabled == (action == "disable")
    assert (checkout.root / SHARED / "CLAUDE.md").exists() == (action == "disable")
    assert settings.read_text() == '{"permissions":{"allow":false}}'


@pytest.mark.parametrize("eol", [b"\n", b"\r\n", b"\r"])
def test_import_preserves_user_bytes_and_ignores_fenced_examples(
    tmp_path: Path,
    eol: bytes,
) -> None:
    target = tmp_path / "notes.md"
    host = tmp_path / "CLAUDE.md"
    host.symlink_to(target)
    lux = b"@.punt-labs/lux/CLAUDE.md"
    lines = [
        b"notes",
        b"````markdown",
        b"    ````",
        b"~~~",
        b"```",
        lux,
        b"````",
        b"@.punt-labs/vox/CLAUDE.md",
        b"other prose",
        b"",
    ]
    original = eol.join(lines)
    target.write_bytes(original)
    target.chmod(0o640)
    editor = ClaudeImport(ActivationFile(host), lux)
    editor.apply(add=True)
    assert target.read_bytes() == eol.join([*lines[:7], lux, *lines[7:]])
    assert target.stat().st_mode & 0o777 == 0o640
    assert host.is_symlink()
    before = target.stat().st_mtime_ns
    editor.apply(add=True)
    assert target.stat().st_mtime_ns == before
    editor.apply(add=False)
    assert target.read_bytes() == original


def test_open_fence_fails_before_granting(checkout: Checkout) -> None:
    host = checkout.root / "CLAUDE.md"
    host.write_text("notes\n```\n")
    with pytest.raises(ValueError, match="unclosed code fence"):
        Enablement(checkout, "project").apply("enable")
    assert not (checkout.root / ".claude").exists()
    assert not checkout.state().enabled


def test_parallel_and_reversed_enable_order_produce_identical_imports(
    tmp_path: Path,
) -> None:
    old_guide = b"@.punt-labs/biff/CLAUDE.md"
    other = b"@.punt-labs/vox/CLAUDE.md"
    lux = b"@.punt-labs/lux/CLAUDE.md"
    results: list[bytes] = []
    for order in ((lux, other), (other, lux)):
        host = ActivationFile(tmp_path / "CLAUDE.md")
        host.write(b"notes\n" + old_guide + b"\n")
        with ThreadPoolExecutor(max_workers=2) as workers:
            a, b = [
                workers.submit(ClaudeImport(host, line).apply, add=True)
                for line in order
            ]
            a.result()
            b.result()
        results.append(host.path.read_bytes())
    assert results == [b"\n".join([b"notes", old_guide, lux, other, b""])] * 2


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_opencode_rejects_a_marker_directory_outside_the_checkout(
    checkout: Checkout, tmp_path_factory: pytest.TempPathFactory
) -> None:
    outside = tmp_path_factory.mktemp("elsewhere")
    (checkout.root / ".punt-labs").symlink_to(outside, target_is_directory=True)
    async with Client(mcp) as client:
        result = await client.call_tool(
            "enablement",
            {
                "repo": str(checkout.root),
                "scope": "project",
                "action": "enable",
                "integration": "opencode",
            },
        )
    assert "error:" in str(result.data)
    assert not list(outside.iterdir())


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_native_activation_preserves_claude_files(checkout: Checkout) -> None:
    """Change markers through MCP without granting or removing Claude permissions."""
    settings = checkout.root / ".claude/settings.local.json"
    settings.parent.mkdir()
    settings.write_text('{"permissions":{"allow":["Read"]}}\n')
    original = settings.read_bytes()
    args = {"repo": str(checkout.root), "integration": "opencode"}
    async with Client(mcp) as client:
        for action, enabled in (("enable", True), ("disable", False)):
            await client.call_tool("enablement", {**args, "action": action})
            assert checkout.state().enabled is enabled
            assert settings.read_bytes() == original
            assert not (checkout.root / "CLAUDE.local.md").exists()
            assert not (checkout.root / PERSONAL / "CLAUDE.md").exists()
        project = {**args, "scope": "project"}
        await client.call_tool("enablement", {**project, "action": "enable"})
        assert checkout.state().enabled
        assert not (checkout.root / "CLAUDE.md").exists()
        assert not (settings.parent / "settings.json").exists()
        await client.call_tool("enablement", {**args, "action": "disable"})
        assert not checkout.state().enabled
        assert (checkout.root / SHARED / "enabled").exists()
        await client.call_tool("enablement", {**args, "action": "enable"})
        assert checkout.state().enabled
        await client.call_tool(
            "enablement", {**project, "action": "disable", "opt_out": True}
        )
        result = await client.call_tool("enablement", {**args, "action": "enable"})
        assert "opted out" in str(result.data)
        assert not checkout.state().enabled
        await client.call_tool(
            "enablement", {**project, "action": "enable", "clear_opt_out": True}
        )
        assert checkout.state().enabled


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_mcp_dormancy_and_shared_enablement_service(checkout: Checkout) -> None:
    async with Client(mcp) as client:
        args = {"repo": str(checkout.root)}
        status = await client.call_tool("status", args)
        assert "integration: off" in str(status.data)
        dormant = await client.call_tool(
            "display_info", {**args, "part": "mode"}, raise_on_error=False
        )
        assert dormant.is_error
        assert "Run /lux enable" in str(dormant.content)
        on = await client.call_tool("enablement", {**args, "action": "enable"})
        assert "integration: enabled" in str(on.data)
        assert checkout.state().deciding_file == checkout.root / PERSONAL / "enabled"
        active = await client.call_tool("display_info", {**args, "part": "mode"})
        assert '"mode":"off"' in str(active.content)
        Enablement(checkout, "local").apply("disable")
        dormant_again = await client.call_tool(
            "display_info", {**args, "part": "mode"}, raise_on_error=False
        )
        assert dormant_again.is_error
        assert "Run /lux enable" in str(dormant_again.content)


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_mcp_activation_targets_the_invoking_worktree(
    checkout: Checkout, tmp_path_factory: pytest.TempPathFactory
) -> None:
    linked = tmp_path_factory.mktemp("lux-mcp-worktree")
    git(checkout.root, "worktree", "add", "--detach", str(linked))
    nested = linked / "nested"
    nested.mkdir()
    args = {"repo": str(nested)}
    async with Client(mcp) as client:
        enabled = await client.call_tool("enablement", {**args, "action": "enable"})
        assert str(linked / PERSONAL / "enabled") in str(enabled.data)
        assert (linked / PERSONAL / "enabled").exists()
        assert not checkout.state().enabled
        status = await client.call_tool("status", args)
        assert "integration: enabled" in str(status.data)
        assert not (
            await client.call_tool("display_info", {**args, "part": "mode"})
        ).is_error
        await client.call_tool("enablement", {**args, "action": "disable"})
        assert not Checkout(linked).state().enabled
        assert not checkout.state().enabled


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_mcp_status_does_not_bind_a_checkout(checkout: Checkout) -> None:
    async with Client(mcp) as client:
        status = await client.call_tool("status", {"repo": str(checkout.root)})
        assert "integration: off" in str(status.data)
        joined = await client.call_tool(
            "session_identify", {"kind": "mcp-session", "name": "headless"}
        )
        assert joined.data == "identified:headless"
        assert not (await client.call_tool("scene_ls", {})).is_error
