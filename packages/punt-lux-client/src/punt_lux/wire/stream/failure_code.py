"""The categories of failure a control reply can name."""

from __future__ import annotations

from typing import Literal, get_args

type FailureCode = Literal["rejected", "invalid_request", "not_found", "fault"]
"""Why a request failed, and so what the caller may conclude.

``rejected``, ``invalid_request`` and ``not_found`` mean nothing executed.
``fault`` means the outcome is unknown: the operation may have taken effect.
"""

FAILURE_CODES: tuple[FailureCode, ...] = get_args(FailureCode.__value__)
