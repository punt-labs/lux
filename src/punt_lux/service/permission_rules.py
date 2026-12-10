"""The permission rules ``lux enable`` grants in a checkout's scoped settings.

Pure data, kept apart from the settings-file mechanics in
:mod:`punt_lux.service.claude_permissions`.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Final

__all__ = ["LUX_RULES"]

# Broad allow per surface with exact ask carve-outs (permissions.md § 6): ask
# beats allow, so only commands that change what is installed or enabled prompt
# (install, uninstall, enable, disable, hook, the display's foreground serve, and
# the MCP enablement tool). Service start, stop, restart and doctor run
# unprompted: they act on a service the user already installed. A global option
# before the verb runs under the broad allow: the ask tier is a safety net, not a
# security boundary (punt-kit DES-039).
_ROOT_VERBS: Final = ("install", "uninstall", "enable", "disable", "hook")
_GROUPS: Final = ("hub", "display")
_SETUP: Final = ("install", "uninstall")

LUX_RULES: Final[MappingProxyType[str, tuple[str, ...]]] = MappingProxyType(
    {
        "allow": ("Bash(lux:*)", "mcp__plugin_lux_lux__*", "Skill(lux:*)"),
        "ask": (
            *(f"Bash(lux {verb}:*)" for verb in _ROOT_VERBS),
            *(f"Bash(lux {group} {verb}:*)" for group in _GROUPS for verb in _SETUP),
            "Bash(lux display serve:*)",
            "mcp__plugin_lux_lux__enablement",
        ),
    }
)
