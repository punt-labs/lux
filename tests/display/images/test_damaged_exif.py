"""A picture whose EXIF data is damaged shows as stored."""

from __future__ import annotations

import base64
import io
import struct
from typing import TYPE_CHECKING

from PIL import Image, ImageOps

from punt_lux.display.images.capped_image import CappedImage
from punt_lux.display.images.extent import Extent
from punt_lux.display.images.picture_header import PictureHeader
from punt_lux.wire.model.agent_factory import agent_element_factory
from punt_lux.wire.model.elements.image import ImageElement

if TYPE_CHECKING:
    import pytest

_SHORT, _ASCII = 3, 2
_ORIENTATION, _X_RESOLUTION = 274, 282


def _damaged(width: int, height: int) -> bytes:
    """Return a JPEG tagged to turn, whose resolution is typed as text."""
    held = io.BytesIO()
    Image.new("RGB", (width, height)).save(held, "JPEG")
    jpeg = held.getvalue()
    tags = (
        struct.pack("<HHIHH", _ORIENTATION, _SHORT, 1, 6, 0)
        + struct.pack("<HHI", _X_RESOLUTION, _ASCII, 4)
        + b"abc\0"
    )
    app1 = b"Exif\0\0II*\0" + struct.pack("<IH", 8, 2) + tags + bytes(4)
    size = struct.pack(">H", len(app1) + 2)
    return jpeg[:2] + b"\xff\xe1" + size + app1 + jpeg[2:]


def _element(raw: bytes) -> ImageElement:
    element = agent_element_factory().element_from_dict(
        {"kind": "image", "id": "p", "data": base64.b64encode(raw).decode()}
    )
    assert isinstance(element, ImageElement)
    return element


def test_a_picture_that_cannot_be_turned_opens_as_stored() -> None:
    with CappedImage.open(io.BytesIO(_damaged(40, 20))) as picture:
        assert picture.size == (40, 20)


def test_a_turn_that_fails_to_pack_the_tags_opens_as_stored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(_picture: Image.Image) -> Image.Image:
        msg = "ushort format requires 0 <= number <= 65535"
        raise struct.error(msg)

    monkeypatch.setattr(ImageOps, "exif_transpose", fail)

    with CappedImage.open(io.BytesIO(_damaged(40, 20))) as picture:
        assert picture.size == (40, 20)


def test_the_header_of_a_picture_that_cannot_be_turned_gives_its_size() -> None:
    assert PictureHeader(_element(_damaged(42, 22))).size() == Extent(42, 22)


def test_a_header_that_cannot_be_read_is_not_decoded_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decoded: list[object] = []

    def refuse(source: object) -> Image.Image:
        decoded.append(source)
        msg = "unreadable"
        raise OSError(msg)

    monkeypatch.setattr(CappedImage, "open", refuse)
    element = _element(b"not a picture at all")

    sizes = [PictureHeader(element).size() for _ in range(3)]

    assert (sizes, len(decoded)) == ([Extent.unknown()] * 3, 1)
