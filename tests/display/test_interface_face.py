"""InterfaceFace -- which files a face name means on this machine."""

from __future__ import annotations

from pathlib import Path

import pytest

from punt_lux.display.interface_face import InterfaceFace
from punt_lux.display.settings import INTERFACE_FACE
from punt_lux.display.typeface import FaceFiles, FontFile

_SYSTEMS = ("_SYSTEM_MACOS", "_SYSTEM_LINUX")
_STYLES = ("Regular.ttf", "Bold.ttf", "Italic.ttf", "BoldItalic.ttf")


def _family(directory: Path, *installed: str) -> FaceFiles:
    directory.mkdir()
    for name in installed:
        (directory / name).write_bytes(b"")
    return FaceFiles.in_directory(directory, *_STYLES)


def _system_is(monkeypatch: pytest.MonkeyPatch, *families: FaceFiles) -> None:
    for system in _SYSTEMS:
        monkeypatch.setattr(InterfaceFace, system, families)


def test_the_setting_names_the_faces_offered() -> None:
    names = tuple(face.name for face in InterfaceFace.offered())

    assert names == INTERFACE_FACE.names
    assert names[0] == INTERFACE_FACE.default


def test_inter_ships_in_four_styles() -> None:
    files = InterfaceFace.named("inter").files

    styles = (files.regular, files.bold, files.italic, files.bold_italic)
    assert len({style.path for style in styles}) == 4


def test_the_first_installed_family_is_the_system_sans(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    absent = _family(tmp_path / "absent")
    present = _family(tmp_path / "present", *_STYLES)
    _system_is(monkeypatch, absent, present)

    face = InterfaceFace.named("system")

    assert (face.name, face.files) == ("system", present)


def test_a_missing_style_is_drawn_in_the_nearest_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    family = _family(tmp_path / "core", "Regular.ttf", "Bold.ttf")
    _system_is(monkeypatch, family)

    files = InterfaceFace.named("system").files.installed()

    assert (files.italic, files.bold_italic) == (family.regular, family.bold)


def test_a_family_with_all_four_styles_is_preferred(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    core = _family(tmp_path / "core", "Regular.ttf", "Bold.ttf")
    whole = _family(tmp_path / "whole", *_STYLES)
    _system_is(monkeypatch, core, whole)

    assert InterfaceFace.named("system").files == whole


def test_each_style_drawn_in_another_is_named(tmp_path: Path) -> None:
    family = _family(tmp_path / "core", "Regular.ttf", "Bold.ttf")

    assert family.missing() == (family.italic, family.bold_italic)
    assert InterfaceFace.named("inter").files.missing() == ()


def test_a_face_with_no_files_says_so() -> None:
    face = InterfaceFace("nowhere", "Nowhere", ())

    assert face.is_installed is False
    with pytest.raises(FileNotFoundError, match="Nowhere is not installed"):
        _ = face.files


def test_a_named_instance_is_numbered_above_the_face_index() -> None:
    assert FontFile.instance(Path("Variable.ttf"), 7).index == 7 << 16
