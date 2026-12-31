"""Markdown's optional fields round-trip, default to today, and refuse misuse."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import cast

import pytest

from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.markdown_features import MarkdownFeatures
from punt_lux.wire.model.elements.markdown_option_groups import (
    MarkdownDialect,
    MarkdownDocument,
    MarkdownFold,
    MarkdownSizes,
    MarkdownSources,
)

_FULL: dict[str, object] = {
    "dialect": {
        "latex": False,
        "autolinks": False,
        "hard_breaks": True,
        "subscripts": True,
        "superscripts": True,
        "highlight": False,
        "wikilinks": True,
        "headings": "folded",
        "foldable_min_level": 3,
    },
    "document": {
        "toc": False,
        "toc_min_headings": 5,
        "toc_max_level": 2,
        "narrow_width": 30,
        "search": False,
        "scroll_animation": "never",
        "scroll_animation_seconds": 0.5,
        "scroll_anchoring": False,
        "lines": 40,
    },
    "sources": {"files_root": "/srv/docs", "image_urls": True},
    "fenced": ["csv", "tsv"],
    "selectable": False,
    "fill": True,
    "start_line": 40,
    "sizes": {
        "regular_size": 18,
        "header_size_factors": [2, 1.8, 1.6, 1.4, 1.2, 1],
        "code_size_factor": 0.9,
        "code_block_size_factor": 0.8,
    },
}


def _wire(**extra: object) -> dict[str, object]:
    return {"kind": "markdown", "id": "doc", "content": "# Hi", **extra}


def _round_trip(wire: Mapping[str, object]) -> MarkdownElement:
    first = MarkdownElement.from_dict(wire)
    again = MarkdownElement.from_dict(json.loads(json.dumps(first.to_dict())))
    assert again.features == first.features
    return again


def test_a_plain_element_encodes_exactly_as_it_did_before_the_fields() -> None:
    assert MarkdownElement(id="doc", content="# Hi").to_dict() == _wire()


def test_an_old_scene_decodes_to_default_features() -> None:
    assert MarkdownElement.from_dict(_wire()).features == MarkdownFeatures()


def test_every_group_round_trips() -> None:
    elem = _round_trip(_wire(**_FULL))
    assert elem.features.dialect == MarkdownDialect(
        latex=False,
        autolinks=False,
        hard_breaks=True,
        subscripts=True,
        superscripts=True,
        highlight=False,
        wikilinks=True,
        headings="folded",
        foldable_min_level=3,
    )
    assert elem.features.document == MarkdownDocument(
        toc=False,
        toc_min_headings=5,
        toc_max_level=2,
        narrow_width=30.0,
        search=False,
        scroll_animation="never",
        scroll_animation_seconds=0.5,
        scroll_anchoring=False,
        lines=40,
    )
    assert elem.features.sources == MarkdownSources(
        files_root="/srv/docs", image_urls=True
    )
    assert elem.features.fenced == ("csv", "tsv")
    assert elem.features.selectable is False
    assert elem.features.sizes == MarkdownSizes(
        regular_size=18.0,
        header_size_factors=(2.0, 1.8, 1.6, 1.4, 1.2, 1.0),
        code_size_factor=0.9,
        code_block_size_factor=0.8,
    )


def test_the_fold_group_round_trips() -> None:
    wire = _wire(
        fold={
            "start_folded": True,
            "fold_on_click_elsewhere": True,
            "animation_seconds": 0.0,
        }
    )
    assert _round_trip(wire).features.fold == MarkdownFold(
        start_folded=True, fold_on_click_elsewhere=True, animation_seconds=0.0
    )


def test_an_empty_group_means_every_default() -> None:
    elem = MarkdownElement.from_dict(_wire(document={}))
    assert elem.features.document == MarkdownDocument()


def test_a_group_left_at_its_defaults_is_not_encoded() -> None:
    elem = MarkdownElement.from_dict(_wire(dialect={"latex": True}, sources={}))
    assert elem.to_dict() == _wire()


def test_only_the_options_that_differ_are_encoded() -> None:
    elem = MarkdownElement.from_dict(_wire(dialect={"latex": True, "wikilinks": True}))
    assert elem.to_dict()["dialect"] == {"wikilinks": True}


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ({"dialect": {"latexx": True}}, "has no option 'latexx'"),
        ({"dialect": {"latex": "yes"}}, "'dialect.latex' must be a boolean"),
        ({"dialect": {"foldable_min_level": 9}}, "integer from 1 to 6"),
        ({"dialect": {"foldable_min_level": True}}, "must be an integer"),
        ({"dialect": "wiki"}, "'dialect' must be an object"),
        ({"document": {"lines": 3}}, "integer from 8 to 200"),
        ({"document": {"scroll_animation": "fast"}}, "one of"),
        ({"document": {"narrow_width": "wide"}}, "must be a number"),
        ({"document": {"scroll_animation_seconds": 99}}, "a number from"),
        ({"dialect": {"headings": "open"}}, "one of"),
        ({"dialect": {"foldable_headings": True}}, "has no option"),
        ({"sizes": {"header_size_factors": [1, 2]}}, "a list of 6 numbers"),
        ({"sizes": {"regular_size": 500}}, "a number from"),
        ({"fold": {"animation_seconds": -1}}, "a number from"),
        ({"sources": {"files_root": 7}}, "'sources.files_root' must be a string"),
        ({"fold": {"start_folded": 1}}, "'fold.start_folded' must be a boolean"),
        ({"fenced": "csv"}, "'fenced' must be a list"),
        ({"fenced": ["xml"]}, "is not one of"),
        ({"selectable": "no"}, "'selectable' must be a boolean"),
    ],
)
def test_a_misspelt_or_mistyped_option_is_refused_naming_it(
    extra: dict[str, object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        MarkdownElement.from_dict(_wire(**extra))


def test_document_and_fold_cannot_be_combined() -> None:
    with pytest.raises(ValueError, match="'document' and 'fold' cannot be combined"):
        MarkdownElement.from_dict(_wire(document={}, fold={}))


@pytest.mark.parametrize("root", ["docs", "/"])
def test_a_files_root_that_is_not_an_absolute_directory_is_refused(root: str) -> None:
    with pytest.raises(ValueError, match="must be an absolute directory"):
        MarkdownElement.from_dict(_wire(sources={"files_root": root}))


def test_a_default_built_features_value_is_the_plain_one() -> None:
    assert MarkdownElement(id="a", content="x").features == MarkdownFeatures()


def test_resolved_props_read_back_every_option_including_defaults() -> None:
    props = cast(
        "dict[str, object]", MarkdownElement.from_dict(_wire()).resolved_props()
    )
    assert props["content"] == "# Hi"
    assert props["document"] is None
    assert props["fold"] is None
    assert props["fenced"] == []
    assert props["selectable"] is True
    assert cast("dict[str, object]", props["dialect"])["latex"] is True
    assert cast("dict[str, object]", props["sources"]) == {
        "files_root": "",
        "image_urls": False,
        "hidden": True,
        "base": "",
    }


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ({}, False),
        ({"document": {}}, True),
        ({"document": {"toc": False}}, False),
    ],
)
def test_only_a_document_with_its_contents_panel_has_contents(
    extra: dict[str, object], expected: bool
) -> None:
    assert MarkdownElement.from_dict(_wire(**extra)).features.has_contents is expected


@pytest.mark.parametrize(
    ("key", "value", "expected"),
    [
        (
            "dialect",
            {"wikilinks": True},
            MarkdownFeatures(dialect=MarkdownDialect(wikilinks=True)),
        ),
        (
            "document",
            {"toc": False},
            MarkdownFeatures(document=MarkdownDocument(toc=False)),
        ),
        (
            "fold",
            {"start_folded": True},
            MarkdownFeatures(fold=MarkdownFold(start_folded=True)),
        ),
        (
            "sources",
            {"image_urls": True},
            MarkdownFeatures(sources=MarkdownSources(image_urls=True)),
        ),
        ("fenced", ["csv"], MarkdownFeatures(fenced=("csv",))),
        ("selectable", False, MarkdownFeatures(selectable=False)),
        (
            "sizes",
            {"regular_size": 20},
            MarkdownFeatures(sizes=MarkdownSizes(regular_size=20.0)),
        ),
    ],
)
def test_scene_update_accepts_each_key_the_agent_sent(
    key: str, value: object, expected: MarkdownFeatures
) -> None:
    elem = MarkdownElement(id="a", content="x")
    elem.apply_patch({key: value})
    assert elem.features == expected
    assert elem.to_dict()[key] == value


def test_a_patch_clears_the_document_with_null() -> None:
    elem = MarkdownElement(
        id="a", content="x", features=MarkdownFeatures(document=MarkdownDocument())
    )
    elem.apply_patch({"document": None})
    assert elem.features.document is None


def test_a_patch_that_breaks_a_rule_is_refused_and_changes_nothing() -> None:
    elem = MarkdownElement(
        id="a", content="x", features=MarkdownFeatures(document=MarkdownDocument())
    )
    with pytest.raises(ValueError, match="cannot be combined"):
        elem.apply_patch({"fold": {}})
    assert elem.features.fold is None


def test_the_features_key_is_no_longer_a_patch_key() -> None:
    with pytest.raises((ValueError, KeyError, TypeError)):
        MarkdownElement(id="a", content="x").apply_patch({"features": {}})


@pytest.mark.parametrize("suffix", ["", "/"])
def test_a_files_root_of_the_home_directory_is_refused(
    suffix: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(ValueError, match="other than"):
        MarkdownFeatures(sources=MarkdownSources(files_root=str(tmp_path) + suffix))


@pytest.mark.parametrize("root", ["/..", "/tmp/..", "/home/../etc", "/a/b/.."])
def test_a_files_root_with_a_dot_dot_is_refused(root: str) -> None:
    with pytest.raises(ValueError, match="other than"):
        MarkdownFeatures(sources=MarkdownSources(files_root=root))


def test_a_files_root_that_holds_the_home_directory_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    home = tmp_path / "users" / "me"
    home.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    for root in ("/", str(tmp_path), str(tmp_path / "users"), str(home) + "/."):
        with pytest.raises(ValueError, match="other than"):
            MarkdownFeatures(sources=MarkdownSources(files_root=root))


def test_a_files_root_beside_the_home_directory_is_accepted(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    home = tmp_path / "users" / "me"
    home.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    docs = tmp_path / "srv" / "docs"
    assert MarkdownSources(files_root=str(docs)).files_root == str(docs)


def test_fill_round_trips() -> None:
    elem = _round_trip(_wire(fill=True))

    assert elem.features.fill is True
    assert elem.to_dict() == _wire(fill=True)


def test_fill_that_is_off_is_not_encoded() -> None:
    assert MarkdownElement.from_dict(_wire(fill=False)).to_dict() == _wire()


def test_fill_that_is_not_a_boolean_is_refused() -> None:
    with pytest.raises(ValueError, match="'fill' must be a boolean"):
        MarkdownElement.from_dict(_wire(fill="yes"))


def test_a_patch_switches_fill() -> None:
    elem = MarkdownElement(id="a", content="x")

    elem.apply_patch({"fill": True})

    assert elem.features.fill is True


def test_a_document_start_round_trips() -> None:
    wire = _wire(document={"start_at": "part-2"})
    assert MarkdownElement.from_dict(wire).to_dict() == wire


@pytest.mark.parametrize(
    ("extra", "said"),
    [
        ({"start_at": "a"}, "needs a document"),
        ({"fold": {}, "start_at": "a"}, "needs a document"),
        ({"fold": {"start_at": "a"}}, "'fold' has no option 'start_at'"),
        ({"document": {"start_at": 3}}, "'document.start_at' must be a string"),
    ],
)
def test_a_start_outside_a_document_is_refused(
    extra: dict[str, object], said: str
) -> None:
    with pytest.raises(ValueError, match=said):
        MarkdownElement.from_dict(_wire(**extra))


def test_a_start_line_is_said_and_left_out_when_absent() -> None:
    elem = MarkdownElement.from_dict(_wire(fill=True, start_line=12))

    assert elem.resolved_props()["start_line"] == 12
    assert elem.to_dict() == _wire(fill=True, start_line=12)
    assert MarkdownElement.from_dict(_wire(start_line=0)).to_dict() == _wire()


_NEEDS_FILL = "'start_line' needs a listing that fills: add 'fill': true"


@pytest.mark.parametrize("extra", [{}, {"fill": False}], ids=["absent", "false"])
def test_a_start_line_without_fill_is_refused(extra: dict[str, object]) -> None:
    with pytest.raises(ValueError, match=_NEEDS_FILL):
        MarkdownElement.from_dict(_wire(start_line=5, **extra))


@pytest.mark.parametrize(
    "patch",
    [{"start_line": 5, "fill": True}, {"fill": True, "start_line": 5}],
    ids=["line-first", "fill-first"],
)
def test_a_patch_sets_line_and_fill_in_either_order(patch: dict[str, object]) -> None:
    elem = MarkdownElement.from_dict(_wire())

    elem.apply_patch(patch)

    assert (elem.features.start_line, elem.features.fill) == (5, True)


@pytest.mark.parametrize(
    "patch",
    [{"start_line": 0, "fill": False}, {"fill": False, "start_line": 0}],
    ids=["line-first", "fill-first"],
)
def test_a_patch_clears_line_and_fill_in_either_order(
    patch: dict[str, object],
) -> None:
    elem = MarkdownElement.from_dict(_wire(fill=True, start_line=5))

    elem.apply_patch(patch)

    assert (elem.features.start_line, elem.features.fill) == (0, False)


@pytest.mark.parametrize(
    ("start", "patch"),
    [({}, {"start_line": 5}), ({"fill": True, "start_line": 5}, {"fill": False})],
    ids=["line-alone", "fill-removed"],
)
def test_a_patch_that_leaves_a_line_without_fill_changes_nothing(
    start: dict[str, object], patch: dict[str, object]
) -> None:
    elem = MarkdownElement.from_dict(_wire(**start))

    with pytest.raises(ValueError, match=_NEEDS_FILL):
        elem.apply_patch(patch)

    assert elem.to_dict() == _wire(**start)


@pytest.mark.parametrize("value", [-1, True, "12", 1.5])
def test_a_start_line_that_is_not_a_line_is_refused(value: object) -> None:
    with pytest.raises(ValueError, match="'start_line' must be"):
        MarkdownElement.from_dict(_wire(start_line=value))
