"""The files of a folder that is no git checkout."""

from __future__ import annotations

from pathlib import Path

from punt_lux_files.plain_listing import PlainListing


def _write(root: Path, *names: str) -> None:
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")


def test_hidden_names_are_left_out(tmp_path: Path) -> None:
    _write(tmp_path, "a.txt", ".env", ".cache/b.txt")

    assert PlainListing.of(tmp_path).paths == ("a.txt",)


def test_a_folder_link_is_not_followed(tmp_path: Path) -> None:
    _write(tmp_path, "root/a.txt", "outside/secret.txt")
    (tmp_path / "root/out").symlink_to(tmp_path / "outside")

    assert set(PlainListing.of(tmp_path / "root").paths) == {"a.txt", "out"}


def test_a_long_list_is_cut_and_says_so(tmp_path: Path) -> None:
    _write(tmp_path, *(f"{number:04}.txt" for number in range(5001)))

    listing = PlainListing.of(tmp_path)

    assert len(listing.paths) == 5000
    assert listing.problem == "Only the first 5,000 files are listed."


def test_exactly_the_most_files_is_not_cut(tmp_path: Path) -> None:
    _write(tmp_path, *(f"{number:04}.txt" for number in range(5000)))

    assert PlainListing.of(tmp_path).problem == ""


def test_an_unreadable_subfolder_is_noted(tmp_path: Path) -> None:
    _write(tmp_path, "a.txt", "sealed/b.txt")
    (tmp_path / "sealed").chmod(0o000)
    try:
        listing = PlainListing.of(tmp_path)
    finally:
        (tmp_path / "sealed").chmod(0o700)

    assert listing.paths == ("a.txt",)
    assert listing.problem == "Some folders could not be listed."
