"""LogElement — the wire kind for a long, levelled, appendable log.

Level 1 roundtrip, the append patch (O(new lines) on the wire), the line cap,
and boundary validation.
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any, cast

import pytest

from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.agent_factory import agent_element_factory
from punt_lux.wire.model.elements.log import LogElement
from punt_lux.wire.model.elements.log_line import LogLine
from punt_lux.wire.model.elements.log_lines import LogLines
from punt_lux.wire.model.messages import message_from_dict, message_to_dict
from punt_lux.wire.model.patch_value_error import PatchValueError

if TYPE_CHECKING:
    from collections.abc import Mapping


def _decode(wire: Mapping[str, object]) -> object:
    return agent_element_factory().element_from_dict(cast("dict[str, Any]", dict(wire)))


def _lines(count: int, level: str = "info") -> list[dict[str, str]]:
    return [{"level": level, "text": f"line {i}"} for i in range(count)]


class TestRoundtrip:
    def test_roundtrips_lines_levels_and_follow(self) -> None:
        elem = LogElement(
            id="log",
            lines=LogLines(
                (
                    LogLine(level="error", text="boom"),
                    LogLine(level="debug", text="detail"),
                )
            ),
            follow=False,
        )
        restored = _decode(elem.to_dict())
        assert isinstance(restored, LogElement)
        assert restored.lines == elem.lines
        assert restored.follow is False

    def test_defaults_on_the_wire(self) -> None:
        assert LogElement(id="log").to_dict() == {
            "kind": "log",
            "id": "log",
            "lines": [],
            "follow": True,
            "max_lines": 50000,
        }

    def test_a_bare_string_line_is_an_info_line(self) -> None:
        restored = LogElement.from_dict({"kind": "log", "id": "l", "lines": ["hello"]})
        assert tuple(restored.lines) == (LogLine(level="info", text="hello"),)

    def test_unknown_level_is_rejected_naming_the_choices(self) -> None:
        with pytest.raises(ValueError, match=r"level.*warning"):
            LogElement.from_dict(
                {"kind": "log", "id": "l", "lines": [{"level": "loud", "text": "x"}]}
            )

    def test_an_unknown_line_key_is_refused_by_a_show(self) -> None:
        raw = {"kind": "log", "id": "l", "lines": [{"text": "x", "severity": "error"}]}
        with pytest.raises(PatchValueError, match=r"lines\[0\].*'severity'.*'level'"):
            LogElement.from_dict(raw)

    def test_a_line_without_text_is_rejected(self) -> None:
        with pytest.raises(ValueError, match=r"text"):
            LogElement.from_dict(
                {"kind": "log", "id": "l", "lines": [{"level": "info"}]}
            )

    def test_lines_must_be_a_list(self) -> None:
        with pytest.raises(ValueError, match=r"lines"):
            LogElement.from_dict({"kind": "log", "id": "l", "lines": "nope"})


class TestAppend:
    def test_append_lines_extends_without_resending_existing_lines(self) -> None:
        elem = LogElement.from_dict({"kind": "log", "id": "l", "lines": _lines(3)})
        elem.apply_patch({"append_lines": _lines(2, "error")})
        assert [ln.level for ln in elem.lines] == ["info"] * 3 + ["error"] * 2

    def test_append_keeps_only_the_newest_max_lines(self) -> None:
        elem = LogElement.from_dict(
            {"kind": "log", "id": "l", "lines": _lines(5), "max_lines": 6}
        )
        elem.apply_patch(
            {"append_lines": [{"text": "a"}, {"text": "b"}, {"text": "c"}]}
        )
        assert [ln.text for ln in elem.lines][-4:] == ["line 4", "a", "b", "c"]
        assert len(elem.lines) == 6

    def test_a_bad_appended_line_leaves_the_log_unchanged(self) -> None:
        elem = LogElement.from_dict({"kind": "log", "id": "l", "lines": _lines(2)})
        with pytest.raises(ValueError, match=r"level"):
            elem.apply_patch({"append_lines": [{"level": "loud", "text": "x"}]})
        assert len(elem.lines) == 2

    def test_set_lines_replaces(self) -> None:
        elem = LogElement.from_dict({"kind": "log", "id": "l", "lines": _lines(4)})
        elem.apply_patch({"lines": _lines(1, "warning")})
        assert tuple(elem.lines) == (LogLine(level="warning", text="line 0"),)

    def test_follow_patch(self) -> None:
        elem = LogElement(id="l")
        elem.apply_patch({"follow": False})
        assert elem.follow is False


class TestValidation:
    def test_default_validates_clean(self) -> None:
        assert LogElement(id="l").validate() == ()

    def test_non_positive_max_lines_is_flagged(self) -> None:
        assert LogElement(id="l", max_lines=0).validate() != ()

    def test_resolved_props_reads_back_the_line_count(self) -> None:
        elem = LogElement.from_dict({"kind": "log", "id": "l", "lines": _lines(7)})
        assert elem.resolved_props()["line_count"] == 7


class TestSceneWire:
    def test_a_log_survives_the_scene_message_the_hub_sends_the_display(self) -> None:
        elem = LogElement.from_dict(
            {"kind": "log", "id": "l", "lines": _lines(3, "error")}
        )
        msg = SceneMessage(id="s", elements=[elem], frame_id="s")
        restored = message_from_dict(message_to_dict(msg))
        assert isinstance(restored, SceneMessage)
        log = restored.elements[0]
        assert isinstance(log, LogElement)
        assert log.lines == elem.lines


class TestPatchKeyOrder:
    """A patch means the same whatever order its keys arrive in."""

    @pytest.mark.parametrize(
        "patch",
        [
            {"lines": ["1", "2", "3", "4"], "max_lines": 10},
            {"max_lines": 10, "lines": ["1", "2", "3", "4"]},
        ],
    )
    def test_max_lines_applies_before_lines(self, patch: dict[str, object]) -> None:
        elem = LogElement.from_dict({"kind": "log", "id": "l", "max_lines": 2})
        elem.apply_patch(patch)
        assert len(elem.lines) == 4

    @pytest.mark.parametrize(
        "patch",
        [
            {"append_lines": ["a", "b", "c"], "max_lines": 10},
            {"max_lines": 10, "append_lines": ["a", "b", "c"]},
        ],
    )
    def test_max_lines_applies_before_append_lines(
        self, patch: dict[str, object]
    ) -> None:
        elem = LogElement.from_dict({"kind": "log", "id": "l", "max_lines": 2})
        elem.apply_patch(patch)
        assert len(elem.lines) == 3

    @pytest.mark.parametrize(
        "patch",
        [
            {"append_lines": ["a"], "lines": ["x"]},
            {"lines": ["x"], "append_lines": ["a"]},
        ],
    )
    def test_lines_apply_before_append_lines(self, patch: dict[str, object]) -> None:
        elem = LogElement.from_dict({"kind": "log", "id": "l", "lines": ["o"]})
        elem.apply_patch(patch)
        assert [line.text for line in elem.lines] == ["x", "a"]


class TestNewlines:
    def test_a_newline_splits_the_text_into_rows_keeping_the_level(self) -> None:
        elem = LogElement.from_dict(
            {
                "kind": "log",
                "id": "l",
                "lines": [{"level": "error", "text": "boom\n  at x\r\n  at y"}],
            }
        )
        assert [(line.text, line.level) for line in elem.lines] == [
            ("boom", "error"),
            ("  at x", "error"),
            ("  at y", "error"),
        ]

    def test_an_appended_line_splits_too(self) -> None:
        elem = LogElement.from_dict({"kind": "log", "id": "l"})
        elem.apply_patch({"append_lines": ["a\nb"]})
        assert [line.text for line in elem.lines] == ["a", "b"]

    def test_an_empty_text_stays_one_empty_row(self) -> None:
        elem = LogElement.from_dict({"kind": "log", "id": "l", "lines": [""]})
        assert [line.text for line in elem.lines] == [""]


def _wire_lines(elem: LogElement) -> list[dict[str, str]]:
    return cast("list[dict[str, str]]", elem.to_dict()["lines"])


class TestWireViewIsReadOnly:
    def test_the_encoded_lines_cannot_be_appended_to(self) -> None:
        wire = _wire_lines(
            LogElement.from_dict({"kind": "log", "id": "l", "lines": ["a"]})
        )
        with pytest.raises(TypeError):
            wire.append({"text": "x"})

    def test_an_encoded_line_cannot_be_edited(self) -> None:
        elem = LogElement.from_dict({"kind": "log", "id": "l", "lines": ["a"]})
        with pytest.raises(TypeError):
            _wire_lines(elem)[0]["text"] = "forged"
        assert _wire_lines(elem)[0]["text"] == "a"

    def test_the_view_still_equals_plain_json_and_survives_a_copy(self) -> None:
        wire = _wire_lines(
            LogElement.from_dict({"kind": "log", "id": "l", "lines": ["a"]})
        )
        assert wire == [{"level": "info", "text": "a"}]
        assert copy.deepcopy(wire) == wire


class TestRowSplitting:
    @pytest.mark.parametrize("separator", ["\x1e", "\x85", "\u2028", "\u2029", "\x0b"])
    def test_other_separators_stay_in_the_text(self, separator: str) -> None:
        text = f"a{separator}b"
        elem = LogElement.from_dict({"kind": "log", "id": "l", "lines": [text]})
        assert [line.text for line in elem.lines] == [text]

    def test_a_bare_carriage_return_breaks_the_row_without_losing_text(self) -> None:
        elem = LogElement.from_dict({"kind": "log", "id": "l", "lines": ["50%\r60%"]})
        assert [line.text for line in elem.lines] == ["50%", "60%"]

    def test_a_trailing_newline_adds_no_empty_row(self) -> None:
        elem = LogElement.from_dict({"kind": "log", "id": "l", "lines": ["a\n"]})
        assert [line.text for line in elem.lines] == ["a"]

    def test_an_interior_blank_line_is_kept(self) -> None:
        elem = LogElement.from_dict({"kind": "log", "id": "l", "lines": ["a\n\nb"]})
        assert [line.text for line in elem.lines] == ["a", "", "b"]
