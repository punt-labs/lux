"""JsonShape -- require a list or an object of a value read from a file."""

from __future__ import annotations

from typing import cast, final

__all__ = ["JsonShape"]


@final
class JsonShape:
    """Narrow parsed JSON to typed containers, refusing any other shape."""

    __slots__ = ()

    @staticmethod
    def items(raw: object) -> list[object]:
        """Return ``raw`` as a list.

        Raises:
            ValueError: ``raw`` is not a list.
        """
        if not isinstance(raw, list):
            msg = f"not a list: {raw!r}"
            raise ValueError(msg)
        return cast("list[object]", raw)

    @staticmethod
    def mapping(raw: object) -> dict[str, object]:
        """Return ``raw`` as a JSON object.

        Raises:
            ValueError: ``raw`` is not an object.
        """
        if not isinstance(raw, dict):
            msg = f"not an object: {raw!r}"
            raise ValueError(msg)
        return cast("dict[str, object]", raw)
