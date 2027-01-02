"""Which values name a Claude Code process, as the plugin scripts write them."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from json import loads
from pathlib import Path

import pytest

from punt_lux.kernel.claude_process import ClaudeProcess

_PLUGIN = Path(__file__).resolve().parents[2] / "plugin"
_HOOKS = _PLUGIN / "hooks"
_PLUGIN_NAME = loads((_PLUGIN / ".claude-plugin" / "plugin.json").read_text())["name"]


def test_a_well_formed_value_is_the_connection_id() -> None:
    value = "claude-lux-dev.4060167.SunDec272200002026"
    assert ClaudeProcess(value).connection_id == value


@pytest.mark.parametrize(
    "value",
    [
        "",
        "4060167.abc",
        "claude-lux.0.abc",
        "claude-lux.12",
        "claude-lux.12.a b",
        "claude-lux.12.abc\n",
        "claude-LUX.12.abc",
    ],
)
def test_a_malformed_value_is_refused(value: str) -> None:
    with pytest.raises(ValueError, match="not a Claude Code process"):
        ClaudeProcess(value)


def _run(*command: str) -> str:
    done = subprocess.run(command, check=True, capture_output=True, text=True)
    return done.stdout.strip()


def test_the_scripts_name_the_first_parent_that_is_not_a_shell() -> None:
    """Run directly and through another shell, both name this Python process."""
    script = str(_HOOKS / "claude-process.sh")
    direct = _run("sh", script)
    nested = _run("sh", "-c", 'sh "$0"; true', script)

    assert direct == nested
    assert direct.startswith(f"claude-{_PLUGIN_NAME}.{os.getpid()}.")
    ClaudeProcess(direct)


def test_the_header_helper_prints_the_header() -> None:
    printed = _run("sh", str(_HOOKS / "lux-headers.sh"))
    assert printed.startswith(f'{{"{ClaudeProcess.HEADER}": "claude-{_PLUGIN_NAME}.')


def test_a_one_line_manifest_with_no_final_newline_names_the_plugin(
    tmp_path: Path,
) -> None:
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    shutil.copy(_HOOKS / "claude-process.sh", hooks)
    (tmp_path / ".claude-plugin").mkdir()
    manifest = tmp_path / ".claude-plugin" / "plugin.json"
    manifest.write_text('{"name": "other", "mcpServers": {"x": {"name": "no"}}}')

    printed = _run("sh", str(hooks / "claude-process.sh"))

    assert printed.startswith("claude-other.")


def test_without_mcp_proxy_the_notice_server_exits_with_one_line(
    tmp_path: Path,
) -> None:
    sh = shutil.which("sh")
    assert sh is not None
    done = subprocess.run(
        [sh, str(_HOOKS / "lux-notices.sh"), "ws://127.0.0.1:1/wake"],
        check=False,
        capture_output=True,
        text=True,
        env={"PATH": str(tmp_path)},
    )

    assert (done.returncode, done.stdout) == (1, "")
    assert done.stderr == (
        "lux: mcp-proxy is not installed, so a click cannot wake this session\n"
    )


@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="needs /proc")
def test_the_start_is_the_kernel_tick_count_whatever_the_command_is_called() -> None:
    """The tick count does not move when the wall clock is stepped."""
    child = (
        "import pathlib, subprocess, sys\n"
        "pathlib.Path('/proc/self/comm').write_text('a) (b c')\n"
        "stat = pathlib.Path('/proc/self/stat').read_text()\n"
        "print(stat.rsplit(')', 1)[1].split()[19], flush=True)\n"
        "subprocess.run(['sh', sys.argv[1]], check=True)\n"
    )
    ticks, value = _run(
        sys.executable, "-c", child, str(_HOOKS / "claude-process.sh")
    ).splitlines()

    assert value.endswith(f".{ticks}")


def test_the_notice_server_says_why_it_cannot_name_the_process(
    tmp_path: Path,
) -> None:
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    for script in ("claude-process.sh", "lux-notices.sh"):
        shutil.copy(_HOOKS / script, hooks)
    proxy = tmp_path / "mcp-proxy"
    proxy.write_text("#!/bin/sh\n")
    proxy.chmod(0o700)

    sh = shutil.which("sh")
    assert sh is not None
    done = subprocess.run(
        [sh, str(hooks / "lux-notices.sh"), "ws://127.0.0.1:1/wake"],
        check=False,
        capture_output=True,
        text=True,
        env={"PATH": f"{tmp_path}:/usr/bin:/bin"},
    )

    assert done.returncode == 1
    assert "plugin.json" in done.stderr
