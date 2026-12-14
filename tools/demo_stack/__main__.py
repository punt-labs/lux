"""Entry point for ``python -m tools.demo_stack``."""

from __future__ import annotations

import sys

from tools.demo_stack.cli import StackCli

sys.exit(StackCli.main())
