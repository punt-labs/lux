"""Run an isolated Lux stack on a virtual X screen so an agent can click in it.

The stack is Xvfb, a Hub (``luxd-hub``) on a free port and a Display
(``luxd-display``) drawing on that X screen. HOME, XDG_RUNTIME_DIR, LUX_SOCKET and
DISPLAY all point into one private directory under /tmp, so the stack never reaches
the operator's Hub, Display socket or ``~/.punt-labs/lux``. Code runs from this
checkout's virtualenv, so a branch's code is what gets demoed.

Subcommands: ``start`` (the default), ``stop``, ``status``, ``show``, ``inspect``,
``scenes``, ``events``, ``screenshot``, ``click``, ``click-element`` and ``key``.
See docs/demo-stack.md.
"""

from __future__ import annotations

from tools.demo_stack.errors import StackError

__all__ = ["StackError"]
