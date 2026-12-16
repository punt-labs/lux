"""InputBehavior — how a text input takes focus and when it fires its edits."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, get_args

__all__ = ["COMMIT_MODES", "CommitMode", "InputBehavior"]

type CommitMode = Literal["on_commit", "live"]

# Derived from the alias so the wire decoder can never drift from the type.
COMMIT_MODES: tuple[CommitMode, ...] = get_args(CommitMode.__value__)


@dataclass(frozen=True, slots=True)
class InputBehavior:
    """An input's focus and commit policy.

    ``autofocus`` is a declarative render hint (like HTML ``autofocus``): focus
    starts on the input and returns after an enter-commit. ``commit`` is
    ``"on_commit"`` (fire once on Enter or blur, right for a form field) or
    ``"live"`` (fire after each pause in typing, so a search box refilters as the
    user types).
    """

    autofocus: bool
    commit: CommitMode
