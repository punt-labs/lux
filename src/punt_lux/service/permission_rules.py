"""The permission rules ``lux enable`` grants in a checkout's scoped settings.

Pure data, kept apart from the settings-file mechanics in
:mod:`punt_lux.service.claude_permissions`.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Final

__all__ = ["LUX_RULES", "RETIRED_RULES"]

# Broad allow per surface with exact ask carve-outs (permissions.md § 6): ask
# beats allow, so only commands that change what is installed prompt (install,
# uninstall, hook and the display's foreground serve). Turning Lux on or off
# never prompts, by CLI or MCP (permissions.md PERM-14). Service start, stop,
# restart and doctor run unprompted: they act on a service the user already
# installed. A global option
# before the verb runs under the broad allow: the ask tier is a safety net, not a
# security boundary (punt-kit DES-039).
_ROOT_VERBS: Final = ("install", "uninstall", "hook")
_SWITCH: Final = ("enable", "disable")
_GROUPS: Final = ("hub", "display")
_SETUP: Final = ("install", "uninstall")
_LIFECYCLE: Final = ("start", "stop", "restart", "doctor")

LUX_RULES: Final[MappingProxyType[str, tuple[str, ...]]] = MappingProxyType(
    {
        "allow": ("Bash(lux:*)", "mcp__plugin_lux_lux__*", "Skill(lux:*)"),
        "ask": (
            *(f"Bash(lux {verb}:*)" for verb in _ROOT_VERBS),
            *(f"Bash(lux {group} {verb}:*)" for group in _GROUPS for verb in _SETUP),
            "Bash(lux display serve:*)",
        ),
    }
)

# Rules an earlier lux enable granted and this one does not. A checkout enabled
# by that version still holds them, so grant and revoke both strip them.
# ``Bash(lux -*)`` made ``lux --version`` prompt; display mode is only a personal
# preference; service lifecycle commands act on a service the user already
# installed; turning Lux on or off is the user's own request. None of these
# prompts.
RETIRED_RULES: Final[MappingProxyType[str, tuple[str, ...]]] = MappingProxyType(
    {
        "ask": (
            "Bash(lux -*)",
            "Bash(lux display mode:*)",
            *(f"Bash(lux {verb}:*)" for verb in _SWITCH),
            "mcp__plugin_lux_lux__enablement",
            *(
                f"Bash(lux {group} {verb}:*)"
                for group in _GROUPS
                for verb in _LIFECYCLE
            ),
        )
    }
)
