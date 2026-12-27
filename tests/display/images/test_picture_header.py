"""PictureHeader: the size of a picture from a file or inline data."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.images.capped_image import CappedImage
from punt_lux.display.images.extent import Extent
from punt_lux.display.images.picture_header import PictureHeader
from punt_lux.wire.model.agent_factory import agent_element_factory
from punt_lux.wire.model.elements.image import ImageElement
from tests.display.images.painted_picture import picture_file

if TYPE_CHECKING:
    from PIL import Image


def _image(**source: str) -> ImageElement:
    element = agent_element_factory().element_from_dict(
        {"kind": "image", "id": "p", **source}
    )
    assert isinstance(element, ImageElement)
    return element


def test_a_file_reports_its_size(tmp_path: Path) -> None:
    element = _image(path=picture_file(tmp_path, 30, 20))

    assert PictureHeader(element).size() == Extent(30, 20)


def test_inline_data_reports_its_size(tmp_path: Path) -> None:
    raw = Path(picture_file(tmp_path, 12, 8)).read_bytes()
    element = _image(data=base64.b64encode(raw).decode())

    assert PictureHeader(element).size() == Extent(12, 8)


@pytest.mark.parametrize("source", [{"path": "/no/such.png"}, {"data": "!!!"}])
def test_a_picture_that_cannot_be_read_has_no_size(source: dict[str, str]) -> None:
    assert PictureHeader(_image(**source)).size() == Extent.unknown()


def test_a_picture_sent_again_is_not_decoded_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = Path(picture_file(tmp_path, 21, 13)).read_bytes()
    data = base64.b64encode(raw).decode()
    decoded: list[object] = []
    open_capped = CappedImage.open

    def counting(source: io.BytesIO) -> Image.Image:
        decoded.append(source)
        return open_capped(source)

    monkeypatch.setattr(CappedImage, "open", counting)

    sizes = [PictureHeader(_image(data=data)).size() for _ in range(3)]

    assert (sizes, len(decoded)) == ([Extent(21, 13)] * 3, 1)
