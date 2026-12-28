"""Keep daemon socket discovery out of the Display."""

from __future__ import annotations

from pathlib import Path

from punt_lux.kernel.home_paths import LuxHome

_DISPLAY = Path(__file__).resolve().parents[2] / "src/punt_lux/display"
_DIRECT_ENDPOINTS = ("luxd-pty.sock", "LUX_PTY_SOCKET", "pty_socket", "terminal_socket")


def test_display_source_has_no_direct_pty_endpoint() -> None:
    sources = sorted(_DISPLAY.rglob("*.py"))
    assert sources
    violations = []
    for path in sources:
        code = path.read_text(encoding="utf-8")
        if any(marker in code for marker in _DIRECT_ENDPOINTS):
            violations.append(path.relative_to(_DISPLAY))
    assert violations == []


def test_legacy_display_pty_resolver_is_retired() -> None:
    assert not hasattr(LuxHome, "display_pty_socket")
