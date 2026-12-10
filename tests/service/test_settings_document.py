"""Tests for the parsed settings document and its rule lists."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from punt_lux.service.permission_rules import LUX_RULES, RETIRED_RULES
from punt_lux.service.settings_document import SettingsDocument

_RETIRED_TIER, _RETIRED = next(iter(RETIRED_RULES.items()))


def _write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_read_absent_file_is_an_empty_document(tmp_path: Path) -> None:
    document = SettingsDocument.read(tmp_path / "settings.json")
    assert not document.has_retired_rules()


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("{", "is not valid JSON"),
        ("[]", "is not a JSON object"),
    ],
)
def test_read_refusal_names_the_file(tmp_path: Path, text: str, message: str) -> None:
    path = _write(tmp_path / "settings.local.json", text)
    with pytest.raises(ValueError, match=r"\.claude/settings\.local\.json " + message):
        SettingsDocument.read(path)


def test_read_refuses_non_utf8_naming_the_file(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(ValueError, match=r"\.claude/settings\.json is not valid UTF-8"):
        SettingsDocument.read(path)


def test_read_refuses_a_special_file_without_blocking(tmp_path: Path) -> None:
    fifo = tmp_path / "settings.json"
    os.mkfifo(fifo)
    with pytest.raises(ValueError, match=r"\.claude/settings\.json is not a regular"):
        SettingsDocument.read(fifo)


def test_read_refuses_an_oversized_file(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_bytes(b" " * (_MAX_SETTINGS_BYTES + 1))
    with pytest.raises(ValueError, match=r"\.claude/settings\.json is larger"):
        SettingsDocument.read(path)


def test_wrong_typed_permissions_names_the_file(tmp_path: Path) -> None:
    path = _write(tmp_path / "settings.json", '{"permissions": []}')
    with pytest.raises(ValueError, match="'permissions' is not an object"):
        SettingsDocument.read(path).has_retired_rules()


def test_wrong_typed_tier_names_the_tier(tmp_path: Path) -> None:
    path = _write(tmp_path / "settings.json", '{"permissions": {"ask": 1}}')
    with pytest.raises(ValueError, match=r"'permissions\.ask' is not a list"):
        SettingsDocument.read(path).edit_owned(add=True)


def test_has_retired_rules_detects_and_retire_legacy_removes(tmp_path: Path) -> None:
    body = {"permissions": {_RETIRED_TIER: [*_RETIRED, "Bash(git:*)"]}}
    document = SettingsDocument.read(_write(tmp_path / "s.json", json.dumps(body)))
    assert document.has_retired_rules()
    assert document.retire_legacy() == _RETIRED
    assert not document.has_retired_rules()
    kept = json.loads(document.serialize())["permissions"][_RETIRED_TIER]
    assert kept == ["Bash(git:*)"]


def test_edit_owned_adds_sorted_then_removes(tmp_path: Path) -> None:
    document = SettingsDocument.read(tmp_path / "s.json")
    added = document.edit_owned(add=True)
    assert set(added) == {rule for rules in LUX_RULES.values() for rule in rules}
    assert document.edit_owned(add=True) == ()
    assert set(document.edit_owned(add=False)) == set(added)
