"""The terminal kind is a real wire contract, not an untested spike hook."""

from __future__ import annotations

from unittest.mock import Mock, patch

import pytest
from fastmcp.exceptions import ToolError

from punt_lux.hub.peripherals import DISPLAY, peripherals
from punt_lux.tools import show
from punt_lux.wire.model.elements import element_to_dict
from punt_lux.wire.model.elements.abc_kind_table import DEFAULT_ABC_REGISTRY
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.patch_value_error import PatchValueError
from punt_lux.wire.stream.attach import AttachRequest
from punt_lux.wire.stream.control_fields import ControlError
from tests.placed_caller import placed_caller


def test_terminal_round_trip_keeps_every_public_property() -> None:
    elem = TerminalElement(
        id="term-1",
        session="shell-1",
        height=240.0,
        tooltip="Interactive shell",
    )
    wire = element_to_dict(elem)
    restored = TerminalElement.from_dict(wire)
    assert restored.id == elem.id
    assert restored.kind == elem.kind == "terminal"
    assert restored.resolved_props() == elem.resolved_props()
    assert restored.to_dict() == wire


def test_terminal_defaults_everything_but_the_session() -> None:
    elem = TerminalElement.from_dict(
        {"kind": "terminal", "id": "term-2", "session": "s-2"}
    )
    assert elem.session == "s-2"
    assert elem.height == 0
    assert elem.tooltip is None
    assert "terminal" in DEFAULT_ABC_REGISTRY.all_kinds


@pytest.mark.parametrize("name", ["shell", "a.b_9-z", "x" * 128])
def test_terminal_and_attach_share_valid_identifiers(name: str) -> None:
    elem = TerminalElement(id="t", session=name)
    assert elem.session == AttachRequest(1, name).session
    assert elem.validate() == ()


@pytest.mark.parametrize(
    "name", ["../x", "bad name", "é", "x" * 129, "a\x00b", "\ud800"]
)
def test_terminal_rejects_the_same_invalid_identifiers_as_attach(name: str) -> None:
    with pytest.raises(ControlError):
        AttachRequest(1, name)
    with pytest.raises(ControlError):
        TerminalElement(id="t", session=name)
    with pytest.raises(PatchValueError):
        TerminalElement.from_dict({"kind": "terminal", "id": "t", "session": name})


def test_terminal_requires_an_explicit_session() -> None:
    with pytest.raises(ControlError, match="session"):
        TerminalElement(id="t", session="")


def test_terminal_wire_without_a_session_is_refused_by_name() -> None:
    with pytest.raises(ValueError, match="session"):
        TerminalElement.from_dict({"kind": "terminal", "id": "shell"})


@placed_caller()
def test_show_refuses_a_terminal_without_a_session() -> None:
    with (
        patch.object(peripherals.require(DISPLAY), "asks") as asks,
        pytest.raises(ToolError, match="session"),
    ):
        asks.return_value.is_connected = True
        show("terminal-scene", [{"kind": "terminal", "id": "shell"}])
    asks.return_value.show.assert_not_called()


def test_validation_rechecks_a_placement_loaded_without_construction() -> None:
    elem = TerminalElement(id="t", session="s")
    object.__setattr__(elem, "_session", "../legacy")
    errors = elem.validate()
    assert len(errors) == 1
    assert errors[0].element_id == "t"
    assert "identifier" in errors[0].message


def test_valid_terminal_validates_and_renders() -> None:
    renderer = Mock()
    elem = TerminalElement(
        id="t", session="shell-1", renderer_factory=Mock(return_value=renderer)
    )
    assert elem.validate() == ()
    elem.render()
    renderer.paint.assert_called_once_with()


@placed_caller()
def test_show_skips_rendering_a_malformed_terminal_placement() -> None:
    renderer = Mock()
    elem = TerminalElement(
        id="t", session="s", renderer_factory=Mock(return_value=renderer)
    )
    object.__setattr__(elem, "_session", "../legacy")
    assert elem.validate()
    with (
        patch.object(peripherals.require(DISPLAY), "asks") as asks,
        patch(
            "punt_lux.wire.model.elements.terminal.JsonTerminalDecoder.decode",
            return_value=elem,
        ),
        pytest.raises(ToolError, match="scene not rendered") as error,
    ):
        asks.return_value.is_connected = True
        show("terminal-scene", [{"kind": "terminal", "id": "t", "session": "s"}])
    assert "[terminal 't']" in str(error.value)
    assert "identifier" in str(error.value)
    asks.return_value.show.assert_not_called()
    renderer.paint.assert_not_called()


@placed_caller()
def test_show_rejects_a_malformed_terminal_wire_before_submission() -> None:
    with (
        patch.object(peripherals.require(DISPLAY), "asks") as asks,
        pytest.raises(ToolError, match="identifier"),
    ):
        asks.return_value.is_connected = True
        show("terminal-scene", [{"kind": "terminal", "id": "t", "session": "../bad"}])
    asks.return_value.show.assert_not_called()


@pytest.mark.parametrize("command", ["claude", "", None])
def test_a_scene_sending_command_is_refused_and_told_what_to_do(
    command: str | None,
) -> None:
    with pytest.raises(PatchValueError, match="command") as refusal:
        TerminalElement.from_dict(
            {"kind": "terminal", "id": "t", "session": "s", "command": command}
        )
    message = str(refusal.value)
    assert "[[launcher]]" in message
    assert "~/.punt-labs/lux/terminals.toml" in message
