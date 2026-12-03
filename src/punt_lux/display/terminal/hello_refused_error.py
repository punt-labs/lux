"""The daemon refused this Display's hello; redialling at once cannot succeed."""

from __future__ import annotations


class HelloRefusedError(ConnectionError):
    """The daemon named a reason for refusing the hello, such as a version mismatch."""
