"""Login identity for terminal children, independent of the Display process."""

from __future__ import annotations

import os
import pwd
from collections.abc import Mapping
from types import MappingProxyType

NO_EXTRA_ENVIRONMENT: Mapping[str, str] = MappingProxyType({})


class UserEnvironment:
    """Use the account's HOME/shell, excluding Display-only runtime variables."""

    @staticmethod
    def build(extra: Mapping[str, str] = NO_EXTRA_ENVIRONMENT) -> dict[str, str]:
        """Return the child's environment, with ``extra`` set last."""
        entry = pwd.getpwuid(os.getuid())
        excluded = {
            "LUX_SOCKET",
            "LUX_TERM_SESSION",  # another terminal's id; only ``extra`` may set it
            "TERM_PROGRAM",
            "TERM_PROGRAM_VERSION",
            # A shell is not inside whatever tmux the daemon was started from.
            "TMUX",
            "TMUX_PANE",
        }
        env = {key: value for key, value in os.environ.items() if key not in excluded}
        env.update(
            HOME=entry.pw_dir,
            USER=entry.pw_name,
            LOGNAME=entry.pw_name,
            SHELL=entry.pw_shell or "/bin/sh",
            TERM="xterm-256color",
            COLORTERM="truecolor",
        )
        env.update(extra)
        return env


user_environment = UserEnvironment.build
