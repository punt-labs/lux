"""Run a test daemon's login shells under its temporary home, not the user's."""

from __future__ import annotations

import os
import pwd
import sys
from pathlib import Path


def require_private_account() -> None:
    """Refuse to launch the user's real shell if sitecustomize did not run."""
    account = pwd.getpwuid(os.getuid())
    if (account.pw_dir, account.pw_shell) != (
        os.environ["HOME"],
        os.environ["LUX_TEST_SHELL"],
    ):
        raise RuntimeError("the daemon did not load its private account")


def private_account(home: Path) -> dict[str, str]:
    """Override the password database lookup as well as shell startup paths."""
    # On macOS an interactive bash can leave the master without EOF even
    # after its replacement closes every descriptor. Use the system zsh there.
    # On Ubuntu /bin/sh is dash, which returns to its interactive prompt
    # instead of exiting when the foreground command receives Ctrl-C.
    shell = "/bin/zsh" if sys.platform == "darwin" else "/bin/bash"
    shim = Path(__file__).parent / "identity_shim"
    return {
        "HOME": str(home),
        "SHELL": shell,
        "ZDOTDIR": str(home),
        "ENV": "",
        "BASH_ENV": "",
        "LUX_TEST_SHELL": shell,
        "PYTHONPATH": os.pathsep.join((str(shim), str(Path(__file__).parents[2]))),
    }
