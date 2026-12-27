# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false, reportMissingModuleSource=false
"""OpenGL texture cache — maps image sources (path or inline data) to textures."""

from __future__ import annotations

import logging
from functools import partial
from typing import TYPE_CHECKING, Self

from punt_lux.display.data_key_memo import DataKeyMemo
from punt_lux.display.gl_texture import GLTexture, Texture
from punt_lux.display.images.picture_error import PictureError
from punt_lux.display.images.picture_loader import PictureLoader
from punt_lux.display.texture_lru import TextureLru

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.display_log import ErrorRecorder, ErrorSeverity

logger = logging.getLogger(__name__)


def _unrecorded(_severity: ErrorSeverity, _message: str, _context: str = "") -> None:
    """Record nothing: for a cache no introspection reads."""


class TextureCache:
    """Maps image sources to OpenGL textures. Uploads on first access.

    A path-sourced image keys on its path; a data-sourced image keys on a
    content hash of its base64 payload, memoized by the composed
    ``DataKeyMemo`` (there is no path to key on). ``_lru`` holds each key's
    resolution outcome once decided: an uploaded ``Texture``, or ``None`` for a
    source that failed to load. A key present with ``None`` is the
    "known-failed" record, so a broken image is decoded and warned **once**,
    not every frame — the render loop retries neither the load nor the log.

    ``_lru`` caps entries under least-recently-used eviction (see
    ``TextureLru``): the least recently accessed key is dropped first, and its
    OpenGL texture is deleted at eviction time (a ``None`` failure record has
    nothing to delete). ``_data_keys`` is coupled to that same eviction — when
    ``_lru`` evicts a data-sourced key, ``_settle`` tells the memo to forget it
    too — so both the textures and the payload memo are bounded by the same
    cap instead of growing for the process lifetime.
    """

    _lru: TextureLru[Texture | None]  # None records a failed load
    _data_keys: DataKeyMemo
    _record_error: ErrorRecorder
    _loader: PictureLoader

    def __new__(cls, record_error: ErrorRecorder = _unrecorded) -> Self:
        self = super().__new__(cls)
        self._lru = TextureLru()
        self._data_keys = DataKeyMemo()
        self._record_error = record_error
        self._loader = PictureLoader()
        return self

    def __len__(self) -> int:
        """Return the number of live cache entries, for introspection/debugging."""
        return len(self._lru)

    def __repr__(self) -> str:
        return f"TextureCache(entries={len(self)})"

    def get_or_load(self, path: str, element_id: str = "") -> Texture | None:
        """Return the texture for *path*, uploading (and logging once) as needed."""
        return self._resolve(path, partial(self._loader.from_path, path), element_id)

    def get_or_load_data(self, data: str, element_id: str = "") -> Texture | None:
        """Return the texture for a base64 image *data* blob, uploading if needed."""
        key = self._data_keys.key_for(data)
        return self._resolve(key, partial(self._loader.from_data, data), element_id)

    def cleanup(self) -> None:
        """Delete all OpenGL textures and clear the caches."""
        for texture in self._lru.values():
            GLTexture.delete(texture.id if texture else None)
        self._lru.clear()
        self._data_keys.clear()

    def _resolve(
        self, key: str, load: Callable[[], Texture], element_id: str
    ) -> Texture | None:
        """Return what ``key`` resolved to, loading and reporting it the first time."""
        if key in self._lru:
            self._lru.touch(key)
            return self._lru[key]
        try:
            texture = load()
        except PictureError as exc:
            logger.warning("%s", exc)
            self._record_error("error", f"image {element_id}: {exc}", "image")
            texture = None
        self._settle(self._lru.remember(key, texture))
        return texture

    def _settle(self, evicted: tuple[str, Texture | None] | None) -> None:
        """Delete an evicted texture and drop its data-key memo entry, if any."""
        if evicted is None:
            return
        key, texture = evicted
        GLTexture.delete(texture.id if texture else None)
        self._data_keys.forget(key)
