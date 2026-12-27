"""A picture the card cannot take whole, or at all, never ends the Display."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.display.images.element_textures import ElementTextures
from punt_lux.display.texture_cache import TextureCache
from tests.display.images.painted_picture import FakeTextures, picture_file

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_a_picture_past_the_card_limit_is_shrunk_and_keeps_its_own_size(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    textures = FakeTextures(monkeypatch)
    textures.limit = 100

    texture = TextureCache().get_or_load(picture_file(tmp_path, 40, 400))

    assert texture is not None
    assert (textures.sizes, texture.width, texture.height) == ([(10, 100)], 40, 400)


def test_a_refused_upload_leaves_no_texture_and_is_reported_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    textures = FakeTextures(monkeypatch)
    textures.is_refusing = True
    errors: list[str] = []

    def record(_severity: str, message: str, _context: str) -> None:
        errors.append(message)

    loader = ElementTextures(TextureCache(record), "chart")
    path = picture_file(tmp_path, 40, 40)

    loaded = [loader.get_or_load(path) for _ in range(3)]

    assert loaded == [None, None, None]
    assert textures.deleted == textures.uploaded
    assert len(errors) == 1
    assert "chart" in errors[0]
