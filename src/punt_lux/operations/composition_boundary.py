"""CompositionBoundary — the one ValueError-to-OpError boundary DES-086 shares.

``ConnectionScopedId.compose`` raises ``ValueError`` for a caller-unrepresentable
local id (blank, or carrying the unit separator) — a value-producing function
whose input the caller cannot satisfy is a boundary error, not a silent
fallback (PY-EH-8). Every write choke point that composes a store key —
``SceneInstaller.install``, ``SceneOperations.update``, ``SceneClearer.clear``,
``QueryOperations.inspect_scene`` — hits the identical exception and reports it
the identical way ``RenderRequest.parse`` already reports its own rejections.
One method means the mapping is proven once, not re-typed at each call site.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.kernel.connection_id import ConnectionId

__all__ = ["CompositionBoundary"]


@final
class CompositionBoundary:
    """Enforce connection namespacing for ordinary client operations."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @classmethod
    def scene(cls, owner: ConnectionId, local: str) -> SceneId | OpError:
        """Resolve only scoped client names, excluding passive Hub keys."""
        return cls.compose_or_reject(
            lambda: SceneId(ConnectionScopedId.compose(owner, local))
        )

    @staticmethod
    def compose_or_reject[T](compose: Callable[[], T]) -> T | OpError:
        """Return ``compose()``, or the ``OpError`` its ``ValueError`` reports."""
        try:
            return compose()
        except ValueError as exc:
            return OpError(code="invalid_request", reason=str(exc))
