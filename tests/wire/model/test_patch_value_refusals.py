"""A bad value in any patchable field of any kind is a ``PatchValueError``.

The Hub tells an agent only what a ``PatchValueError`` says. A refusal raised as a
bare ``ValueError`` or ``TypeError`` would be reported as a defect instead, and a
defect raised as one of those would be reported as the agent's bad value; this probes
every ``_set_<field>`` of every kind with values of every shape so a codec that
refuses without the class is found here.
"""

from __future__ import annotations

import contextlib
from types import FunctionType

import pytest

from punt_lux.hub.field_realization import AbcFieldRealization
from punt_lux.wire.model.elements.abc_kind_table import DEFAULT_ABC_REGISTRY
from punt_lux.wire.model.patch_value_error import PatchValueError
from tests.conftest import _build_test_factory

_REQUIRED: dict[str, dict[str, object]] = {
    "image": {"path": "x.png"},
    "markdown": {"content": "m"},
    "progress": {"fraction": 0.5},
    "terminal": {"session": "s1"},
    "text": {"content": "t"},
}
_BUTTON: dict[str, object] = {"kind": "button", "id": "c", "label": "l"}
_BAD: tuple[object, ...] = (
    None,
    "",
    "s",
    "zzz",
    True,
    -1,
    0,
    1.5,
    float("nan"),
    1e308,
    10**400,
    [],
    [1],
    ["a", 1],
    [[1]],
    [[]],
    [{}],
    [[0, 0]],
    {},
    {"a": 1},
    {"kind": "x"},
    {"padding": -1},
    {"padding": "x"},
    {"categories": [1]},
    {"integer_ticks": 1},
    {"topic": 1},
    {"topic": "t", "payload": []},
    [{"cmd": "circle"}],
    [{"cmd": "nope"}],
    [{"cmd": "line", "p1": [1], "p2": ["a", 2]}],
    [{"label": 1, "type": "line", "x": [1], "y": [1]}],
    [{"label": "a", "type": "zzz"}],
    [{"label": "a", "type": "line", "x": [1, 2], "y": [1]}],
    [{"label": "a", "children": 1}],
    [{"label": 1}],
    [{"kind": "zzz"}],
    [{"kind": "text", "content": 1}],
    [_BUTTON],
    [{**_BUTTON, "label": 1}],
    ["a", "b"],
    [10**400],
    [{"label": "a", "type": "line", "x": [10**400], "y": [1]}],
    [{"label": "a", "type": "line", "x": [1], "y": [10**400]}],
    [{"cmd": "line", "p1": [10**400, 1], "p2": [1, 1]}],
    [{"cmd": "circle", "center": [1, 1], "radius": 10**400}],
    [{"cmd": "line", "p1": [0, 0], "p2": [1, 1], "thickness": 10**400}],
    [{"cmd": "rect", "min": [0, 0], "max": [1, 1], "rounding": 10**400}],
    {"column_widths": [10**400]},
)


def _kinds() -> list[str]:
    return sorted(DEFAULT_ABC_REGISTRY.all_kinds)


def _fields(element_type: type[object]) -> list[str]:
    return [
        name.removeprefix("_set_")
        for name in dir(element_type)
        if name.startswith("_set_")
        and isinstance(getattr(element_type, name), FunctionType)
    ]


@pytest.mark.parametrize("kind", _kinds())
def test_a_bad_value_in_any_field_is_refused_as_a_patch_value_error(kind: str) -> None:
    raw = {"kind": kind, "id": "e", **_REQUIRED.get(kind, {})}
    for field in _fields(type(_build_test_factory().decode(raw))):
        for value in _BAD:
            element = _build_test_factory().decode(raw)
            with contextlib.suppress(PatchValueError):
                element.apply_patch({field: value})  # any other error fails here


@pytest.mark.parametrize("kind", _kinds())
def test_the_hub_reports_every_refusal_and_raises_for_nothing(kind: str) -> None:
    raw = {"kind": kind, "id": "e", **_REQUIRED.get(kind, {})}
    for field in _fields(type(_build_test_factory().decode(raw))):
        for value in _BAD:
            element = _build_test_factory().decode(raw)
            AbcFieldRealization(element, {field: value}).rejection()


@pytest.mark.parametrize(
    "wire",
    [
        {"kind": "dialog", "id": "d", "children": "x"},
        {"kind": "dialog", "id": "d", "children": [1]},
        {"kind": "dialog", "id": "d", "children": [{"kind": "text", "id": "t"}]},
        {
            "kind": "dialog",
            "id": "d",
            "children": [
                {
                    **_BUTTON,
                    "handlers": [
                        {"event": "click", "factory": "call_model", "verb": 3}
                    ],
                }
            ],
        },
    ],
    ids=["children-not-list", "child-not-mapping", "child-not-button", "bad-verb"],
)
def test_a_dialog_that_cannot_be_decoded_is_a_patch_value_error(
    wire: dict[str, object],
) -> None:
    with pytest.raises(PatchValueError):
        _build_test_factory().decode(wire)


@pytest.mark.parametrize(
    "wire",
    [
        {
            "kind": "plot",
            "id": "p",
            "series": [{"label": "a", "type": "line", "x": [10**400], "y": [1]}],
        },
        {
            "kind": "draw",
            "id": "d",
            "commands": [{"cmd": "line", "p1": [10**400, 1], "p2": [1, 1]}],
        },
        {
            "kind": "draw",
            "id": "d",
            "commands": [{"cmd": "circle", "center": [1, 1], "radius": 10**400}],
        },
        {
            "kind": "table",
            "id": "t",
            "columns": ["a"],
            "rows": [],
            "column_widths": [10**400],
        },
    ],
    ids=["plot-series", "draw-point", "draw-radius", "table-column-widths"],
)
def test_an_integer_too_big_for_a_float_is_refused_on_decode(
    wire: dict[str, object],
) -> None:
    with pytest.raises(PatchValueError, match=r"float range|number pair"):
        _build_test_factory().decode(wire)


def _draw(command: dict[str, object]) -> dict[str, object]:
    return {"kind": "draw", "id": "d", "commands": [command]}


def test_a_refused_point_keeps_the_reason_and_never_echoes_a_huge_integer() -> None:
    wire = _draw({"cmd": "circle", "center": [10**400, 0], "radius": 1})

    with pytest.raises(PatchValueError) as raised:
        _build_test_factory().decode(wire)

    text = str(raised.value)
    assert "float range" in text
    assert "0" * 100 not in text


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_a_non_finite_draw_number_is_refused(bad: float) -> None:
    wire = _draw({"cmd": "circle", "center": [0, 0], "radius": bad})

    with pytest.raises(PatchValueError, match="finite"):
        _build_test_factory().decode(wire)


@pytest.mark.parametrize("field", ["width", "height"])
@pytest.mark.parametrize("bad", [10**400, 2**31, -(2**31) - 1])
def test_an_image_size_beyond_a_c_int_is_refused(field: str, bad: int) -> None:
    wire = {"kind": "image", "id": "i", "path": "x.png", field: bad}

    with pytest.raises(PatchValueError, match="2147483647"):
        _build_test_factory().decode(wire)


def test_an_image_size_within_a_c_int_is_accepted() -> None:
    wire = {"kind": "image", "id": "i", "path": "x.png", "width": 2**31 - 1}

    _build_test_factory().decode(wire)
