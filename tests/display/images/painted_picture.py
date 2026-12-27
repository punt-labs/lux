"""A real headless Display that reports where a picture's pixels were painted."""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
import OpenGL.GL as GL
from imgui_bundle import imgui
from OpenGL.error import GLError
from PIL import Image

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

__all__ = ["FakeTextures", "Quad", "painted_quad", "picture_file"]


@dataclass(frozen=True, slots=True)
class Quad:
    """The box the picture's vertices span, before clipping."""

    x: float
    y: float
    width: float
    height: float


class FakeTextures:
    """Stand in for the GL texture calls; record what is uploaded and freed."""

    uploaded: list[int]
    deleted: list[int]
    sizes: list[tuple[int, int]]  # what each upload handed the card
    limit: int  # the largest texture side the card takes
    is_refusing: bool

    def __new__(cls, monkeypatch: pytest.MonkeyPatch) -> FakeTextures:
        self = super().__new__(cls)
        self.uploaded = []
        self.deleted = []
        self.sizes = []
        self.limit = 16384
        self.is_refusing = False
        ignored = ("glBindTexture", "glTexParameteri")
        for name in (*ignored, "glGenerateMipmap"):
            monkeypatch.setattr(GL, name, self._ignore)
        monkeypatch.setattr(GL, "glTexImage2D", self._image)
        monkeypatch.setattr(GL, "glGetIntegerv", self._largest)
        monkeypatch.setattr(GL, "glGenTextures", self._generate)
        monkeypatch.setattr(GL, "glDeleteTextures", self._delete)
        return self

    def _ignore(self, *_args: object) -> None:
        """Accept a GL call that needs no context here."""

    def _largest(self, _name: object) -> int:
        return self.limit

    def _image(self, *args: object) -> None:
        if self.is_refusing:
            raise GLError(err=1285, baseOperation=GL.glTexImage2D)
        width, height = args[3], args[4]
        assert isinstance(width, int)
        assert isinstance(height, int)
        self.sizes.append((width, height))

    def _generate(self, _count: int) -> int:
        self.uploaded.append(1000 + len(self.uploaded))
        return self.uploaded[-1]

    def _delete(self, _count: int, ids: list[int]) -> None:
        self.deleted.extend(ids)


def picture_file(folder: Path, width: int, height: int) -> str:
    """Write a flat picture of the given size and return its path."""
    path = folder / f"{width}x{height}.png"
    Image.new("RGB", (width, height), (90, 120, 200)).save(path)
    return str(path)


def painted_quad(texture: int) -> Quad:
    """Return the box painted with ``texture`` in the last rendered frame."""
    points: list[tuple[float, float]] = []
    stride = imgui.VERTEX_SIZE // 4
    for draw in imgui.get_draw_data().cmd_lists:
        count = draw.vtx_buffer.size()
        if not count:
            continue
        floats = np.ctypeslib.as_array(
            (ctypes.c_float * (count * stride)).from_address(
                draw.vtx_buffer.data_address()
            )
        ).reshape(count, stride)
        indices = (ctypes.c_uint32 * draw.idx_buffer.size()).from_address(
            draw.idx_buffer.data_address()
        )
        for command in draw.cmd_buffer:
            if not command.elem_count or command.tex_ref._tex_id != texture:
                continue
            first = command.idx_offset
            for index in indices[first : first + command.elem_count]:
                x, y = floats[command.vtx_offset + index][:2]
                points.append((float(x), float(y)))
    if not points:
        msg = f"nothing was painted with texture {texture}"
        raise AssertionError(msg)
    xs, ys = zip(*points, strict=True)
    return Quad(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
