"""SceneImageInliner — the Hub sends an image's bytes, never its file path.

A path in a scene would make the Display open a file on its own machine that a
peer Hub named, so the Display refuses any image that carries one (DES-111).
The agent that showed the image still names a path on the Hub's machine; the
Hub reads that file when it encodes the scene and sends its bytes as the
image's base64 ``data``.

The read is bounded: only a regular file is read (never a device or a pipe),
only a file that starts like a raster image is sent (so a path cannot ship an
arbitrary file to the Display, where ``inspect_scene`` would show its bytes),
one image may be at most :data:`MAX_INLINE_IMAGE_BYTES`, and one scene's images,
including any an agent already sent as ``data``, together at most
:data:`MAX_SCENE_IMAGE_BYTES`, so an encoded scene stays under the wire's 16 MiB
frame cap. An image that cannot be read, or does not fit, crosses with empty
``data`` and the Display shows its alt text; the Hub logs which path and why.
"""

from __future__ import annotations

import base64
import logging
import os
import stat
from typing import TYPE_CHECKING, Final, Self, cast, final

if TYPE_CHECKING:
    from collections.abc import Iterator

__all__ = ["MAX_INLINE_IMAGE_BYTES", "MAX_SCENE_IMAGE_BYTES", "SceneImageInliner"]

logger = logging.getLogger(__name__)

# Base64 grows bytes by 4/3: 9 MiB of images is 12 MiB on the wire, leaving
# room under the 16 MiB frame cap for the rest of the scene.
MAX_INLINE_IMAGE_BYTES: Final = 6 * 1024 * 1024
MAX_SCENE_IMAGE_BYTES: Final = 9 * 1024 * 1024

# The leading bytes of the raster formats the Display decodes. WebP also needs
# ``WEBP`` at offset 8, checked separately.
_IMAGE_SIGNATURES: Final = (
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
    b"GIF87a",
    b"GIF89a",
    b"BM",
    b"II*\x00",
    b"MM\x00*",
)


@final
class SceneImageInliner:
    """Replace each encoded image's ``path`` with the file's base64 ``data``."""

    __slots__ = ("_budget",)

    _budget: int

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._budget = MAX_SCENE_IMAGE_BYTES
        return self

    def embed(self, encoded: list[dict[str, object]]) -> None:
        """Rewrite every path image in the encoded scene, in place."""
        # Collected first: the rewrite changes the dicts the walk iterates.
        images = list(self._images(encoded))
        for image in images:
            data = image.get("data")
            if isinstance(data, str):
                image["data"] = self._admit_inline(data)
        for image in images:
            path = image.get("path")
            if isinstance(path, str):
                del image["path"]
                image["data"] = self._read(path)

    def _admit_inline(self, data: str) -> str:
        """Return an agent-sent base64 ``data`` if it fits the caps, else ``""``.

        The caps apply to the decoded bytes, the same as a path image's, so an
        inline image cannot bypass the per-image or per-scene limit.
        """
        try:
            size = len(base64.b64decode(data, validate=True))
        except ValueError:
            logger.warning("inline image data is not base64; not sent")
            return ""
        if size > MAX_INLINE_IMAGE_BYTES or size > self._budget:
            logger.warning(
                "inline image of %d bytes is over the image limit; not sent", size
            )
            return ""
        self._budget -= size
        return data

    def _read(self, path: str) -> str:
        """Return the file's base64 bytes, or ``""`` when it may not be sent."""
        raw = self._bounded_bytes(path)
        if raw is None:
            return ""
        self._budget -= len(raw)
        return base64.b64encode(raw).decode("ascii")

    def _bounded_bytes(self, path: str) -> bytes | None:
        """Read a regular file within both caps; ``None`` (logged) otherwise."""
        limit = max(0, min(MAX_INLINE_IMAGE_BYTES, self._budget))
        try:
            # Non-blocking open, then fstat on the open file: a pipe named as an
            # image neither blocks the Hub nor gets read, and nothing can swap
            # the file between the check and the read.
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as handle:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    logger.warning("image %s is not a regular file; not sent", path)
                    return None
                raw = handle.read(limit + 1)
        except OSError as exc:
            logger.warning("image %s could not be read; not sent: %s", path, exc)
            return None
        if len(raw) > limit:
            logger.warning(
                "image %s is over the %d bytes a scene may still carry; not sent",
                path,
                limit,
            )
            return None
        if not self._looks_like_image(raw):
            logger.warning(
                "image %s is not a PNG/JPEG/GIF/BMP/TIFF/WebP; not sent", path
            )
            return None
        return raw

    @staticmethod
    def _looks_like_image(raw: bytes) -> bool:
        """Return whether ``raw`` starts like a raster image the Display decodes."""
        if raw.startswith(_IMAGE_SIGNATURES):
            return True
        return raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"

    @classmethod
    def _images(cls, elements: object) -> Iterator[dict[str, object]]:
        """Yield every encoded image element dict in the scene's element list.

        Walks only the child slots the container encoders write: ``children``,
        and each tab's ``children`` under ``tabs``. Any other value is opaque
        payload (a button's ``publish`` data), never an element, so an
        image-shaped payload is left untouched.
        """
        if not isinstance(elements, list):
            return
        for node in cast("list[object]", elements):
            if not isinstance(node, dict):
                continue
            d = cast("dict[str, object]", node)
            if d.get("kind") == "image":
                yield d
            yield from cls._images(d.get("children"))
            tabs = d.get("tabs")
            if isinstance(tabs, list):
                for tab in cast("list[object]", tabs):
                    if isinstance(tab, dict):
                        yield from cls._images(
                            cast("dict[str, object]", tab).get("children")
                        )
