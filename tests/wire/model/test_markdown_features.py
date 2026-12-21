"""Markdown's optional fields round-trip, default to today, and refuse misuse."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import cast

import pytest

from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.markdown_features import MarkdownFeatures
from punt_lux.wire.model.elements.markdown_option_groups import (
    MarkdownDialect,
    MarkdownDocument,
    MarkdownFold,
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
        "foldable_headings": True,
        "foldable_min_level": 3,
    },
    "document": {
        "toc": False,
        "toc_min_headings": 5,
        "toc_max_level": 2,
        "search": False,
        "foldable_headings": True,
        "lines": 40,
    },
    "sources": {"files_root": "/srv/docs", "image_urls": True},
    "fenced": ["csv", "tsv"],
    "selectable": False,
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
        foldable_headings=True,
        foldable_min_level=3,
    )
    assert elem.features.document == MarkdownDocument(
        toc=False,
        toc_min_headings=5,
        toc_max_level=2,
        search=False,
        foldable_headings=True,
        lines=40,
    )
    assert elem.features.sources == MarkdownSources(
        files_root="/srv/docs", image_urls=True
    )
    assert elem.features.fenced == ("csv", "tsv")
    assert elem.features.selectable is False


def test_the_fold_group_round_trips() -> None:
    wire = _wire(fold={"start_folded": True, "fold_on_click_elsewhere": True})
    assert _round_trip(wire).features.fold == MarkdownFold(
        start_folded=True, fold_on_click_elsewhere=True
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


def test_a_relative_files_root_is_refused() -> None:
    with pytest.raises(ValueError, match="must be absolute"):
        MarkdownElement.from_dict(_wire(sources={"files_root": "docs"}))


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
