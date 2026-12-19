"""Migration gate for the ABC ``input_text`` — an interactive text input.

Levels 1-5 per ``tests/CLAUDE.md`` plus self-validation, the built-in
state-sync, the wire-boundary rejection, and the echo-suppression safety
property. The interactive value flows as a ``str`` payload on ``ValueChanged``,
mirroring the checkbox's ``bool`` payload.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import pytest

from punt_lux.display.render_loop import RenderLoop
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.agent_factory import agent_element_factory
from punt_lux.wire.model.element_abc import Element as AbcElement
from punt_lux.wire.model.elements import InputTextElement
from punt_lux.wire.model.encoder_factory import JsonEncoderFactory
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.interaction import ValueChanged
from punt_lux.wire.model.messages import message_from_dict, message_to_dict
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.model.validation_walk import ElementTreeValidator
from tests.display.inline_connections import feed, identify
from tests.hub_harness import IsolatedHub

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model import QueryResponse


def _decode(wire: Mapping[str, object]) -> object:
    return agent_element_factory().element_from_dict(cast("dict[str, Any]", dict(wire)))


def _server() -> RenderLoop:
    raw_dir = tempfile.mkdtemp(prefix="lux-")
    return RenderLoop(socket_path=str(Path(raw_dir) / "display.sock"))


# -- Level 1: serialization roundtrip ---------------------------------------


class TestLevel1Serialization:
    def test_roundtrips_to_abc(self) -> None:
        elem = InputTextElement(id="it", label="Name", value="Ada", hint="who?")
        restored = _decode(elem.to_dict())
        assert isinstance(restored, InputTextElement)
        assert restored.id == "it"
        assert restored.label == "Name"
        assert restored.value == "Ada"
        assert restored.hint == "who?"

    def test_empty_hint_is_omitted_on_the_wire(self) -> None:
        payload = InputTextElement(id="it", label="N", value="x").to_dict()
        assert "hint" not in payload
        assert payload == {"kind": "input_text", "id": "it", "label": "N", "value": "x"}

    def test_tooltip_round_trips(self) -> None:
        elem = InputTextElement(id="it", label="N", value="x", tooltip="hover")
        restored = _decode(elem.to_dict())
        assert isinstance(restored, InputTextElement)
        assert restored.tooltip == "hover"

    def test_absent_tooltip_stays_none(self) -> None:
        restored = _decode(InputTextElement(id="it", label="N").to_dict())
        assert isinstance(restored, InputTextElement)
        assert restored.tooltip is None

    def test_autofocus_round_trips(self) -> None:
        elem = InputTextElement(id="it", label="N", autofocus=True)
        restored = _decode(elem.to_dict())
        assert isinstance(restored, InputTextElement)
        assert restored.behavior.autofocus is True

    def test_autofocus_defaults_to_false(self) -> None:
        restored = _decode(InputTextElement(id="it", label="N").to_dict())
        assert isinstance(restored, InputTextElement)
        assert restored.behavior.autofocus is False

    def test_live_commit_round_trips(self) -> None:
        elem = InputTextElement(id="it", label="N", commit="live")
        assert elem.to_dict()["commit"] == "live"
        restored = _decode(elem.to_dict())
        assert isinstance(restored, InputTextElement)
        assert restored.behavior.commit == "live"

    def test_commit_defaults_to_on_commit_and_is_omitted(self) -> None:
        elem = InputTextElement(id="it", label="N")
        assert elem.behavior.commit == "on_commit"
        assert "commit" not in elem.to_dict()

    def test_commit_is_reported_by_introspection(self) -> None:
        elem = InputTextElement(id="it", label="N", commit="live")
        assert elem.resolved_props()["commit"] == "live"

    def test_encoder_factory_encodes_without_raising(self) -> None:
        encoded = JsonEncoderFactory().encode(
            InputTextElement(id="it", label="N", value="v")
        )
        assert encoded == {"kind": "input_text", "id": "it", "label": "N", "value": "v"}


# -- wire-boundary rejection (reject, do not silently coerce) ----------------


class TestMalformedWireRejected:
    def test_non_string_value_is_rejected(self) -> None:
        with pytest.raises(ValueError, match=r"input_text element.*'value'"):
            InputTextElement.from_dict({"id": "it", "label": "N", "value": 7})

    def test_unknown_commit_mode_is_rejected(self) -> None:
        with pytest.raises(ValueError, match=r"input_text element.*'commit'"):
            InputTextElement.from_dict({"id": "it", "label": "N", "commit": "eager"})

    def test_missing_id_is_rejected(self) -> None:
        with pytest.raises(ValueError, match=r"input_text element.*'id'"):
            InputTextElement.from_dict({"label": "N", "value": "x"})

    def test_non_list_handlers_is_rejected(self) -> None:
        with pytest.raises(TypeError, match="must be a list"):
            InputTextElement.from_dict(
                {"id": "it", "label": "N", "handlers": {"not": "a list"}}
            )


# -- self-validation --------------------------------------------------------


class TestSelfValidation:
    def test_valid_input_text_has_no_errors(self) -> None:
        elem = InputTextElement(id="it", label="N", value="x")
        assert ElementTreeValidator().validate_tree([elem]).ok

    def test_is_an_abc_element(self) -> None:
        assert isinstance(InputTextElement(id="it"), AbcElement)

    def test_leaf_has_no_children(self) -> None:
        assert InputTextElement(id="it").child_elements() == ()


# -- Level 2: pickle scene wire ---------------------------------------------


class TestLevel2WireRoundtrip:
    def test_crosses_as_json_entry(self) -> None:
        elem = _decode(InputTextElement(id="it", label="N", value="v").to_dict())
        assert isinstance(elem, InputTextElement)
        wire = message_to_dict(SceneMessage(id="s1", elements=[elem], frame_id="s1"))
        entry = wire["elements"][0]
        assert entry["kind"] == "input_text", (
            "ABC input_text must cross as per-kind JSON"
        )
        restored = message_from_dict(wire)
        assert isinstance(restored, SceneMessage)
        r_elem = restored.elements[0]
        assert isinstance(r_elem, InputTextElement)
        assert r_elem.value == "v"

    def test_builtin_state_sync_handler_survives_the_wire(self) -> None:
        elem = _decode(InputTextElement(id="it", label="N").to_dict())
        assert isinstance(elem, InputTextElement)
        wire = message_to_dict(SceneMessage(id="s1", elements=[elem], frame_id="s1"))
        restored = message_from_dict(wire)
        assert isinstance(restored, SceneMessage)
        r_elem = restored.elements[0]
        assert isinstance(r_elem, InputTextElement)
        assert r_elem.handler_count(ValueChanged) == 1


# -- built-in state-sync + echo-suppression ---------------------------------


class TestInteraction:
    def test_builtin_handler_syncs_value_on_the_hub_copy(self) -> None:
        elem = _decode(InputTextElement(id="it", label="N", value="old").to_dict())
        assert isinstance(elem, InputTextElement)
        elem.fire(
            ValueChanged(
                scene_id=SceneId("s"),
                element_id=ElementId("it"),
                owner_id=ClientId("c"),
                value="new",
            )
        )
        assert elem.value == "new"

    def test_hub_driven_change_does_not_refire(self) -> None:
        # ECHO-SUPPRESSION: a Hub-set value (a re-push's new state) must NOT emit
        # a RemoteEventHandlerInvocation, or a fire -> Hub -> re-push -> fire loop
        # would run. A genuine edit DOES emit exactly one, carrying the text.
        elem = _decode(InputTextElement(id="it", label="N").to_dict())
        assert isinstance(elem, InputTextElement)
        sent: list[RemoteEventHandlerInvocation] = []
        elem.wrap_handlers_for_remote(sent.append)

        elem.apply_patch({"value": "hello"})
        assert sent == [], "a Hub-set value must not fire an interaction"

        elem.fire(
            ValueChanged(
                scene_id=SceneId("s"),
                element_id=ElementId("it"),
                owner_id=ClientId("c"),
                value="typed",
            )
        )
        assert len(sent) == 1
        assert sent[0].event_kind == "value_changed"
        assert sent[0].value == "typed"


# -- Hub dispatch typed-event construction ----------------------------------


class TestHubDispatch:
    def test_str_value_builds_value_changed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        hub = IsolatedHub(monkeypatch)
        alice = hub.connect("alice")
        elem = InputTextElement(id="it", label="N")
        hub.install(alice, SceneId("s1"), elem)
        observed: list[ValueChanged] = []
        elem.add_handler(ValueChanged, observed.append)

        hub.click(
            SceneId("s1"), ElementId("it"), event_kind="value_changed", value="hello"
        )

        assert [event.value for event in observed] == ["hello"]

    def test_non_scalar_value_is_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # ``value_changed`` accepts any scalar at the boundary; the precise
        # per-kind shape (input_text's ``str``) is the element's DES-039
        # invariant. A non-scalar payload builds no event, so the Hub drops the
        # invocation: the handler never runs and the scene is never marked dirty.
        hub = IsolatedHub(monkeypatch)
        alice = hub.connect("alice")
        elem = InputTextElement(id="it", label="N")
        hub.install(alice, SceneId("s1"), elem)
        observed: list[ValueChanged] = []
        elem.add_handler(ValueChanged, observed.append)

        hub.click(
            SceneId("s1"), ElementId("it"), event_kind="value_changed", value=[1, 2]
        )

        assert observed == []
        assert hub.dirtied() == []


# -- Level 5: introspection (element_paths + resolved props) ----------------


def _inspect(server: RenderLoop, elem: object) -> QueryResponse:
    from unittest.mock import MagicMock

    sock = MagicMock()
    sock.send.side_effect = len  # a real socket accepts the bytes and returns the count
    sock.fileno.return_value = 7
    # A scene installs only from an identified 'hub' fd.
    identify(server, 7, kind="hub", name="test-hub", connect_time=0.0)
    feed(
        server, sock, SceneMessage(id="s1", elements=[cast("Any", elem)], frame_id="s1")
    )
    return server.query_router.handle_query("inspect_scene", {"scene_id": "s1"})


def _record(resp: QueryResponse, element_id: str) -> dict[str, object]:
    result = resp.result
    assert result is not None, resp.error
    paths = result["element_paths"]
    assert isinstance(paths, list)
    return next(r for r in paths if r["id"] == element_id)


class TestLevel5Introspection:
    def test_is_recorded_with_props(self) -> None:
        elem = _decode(
            InputTextElement(id="it", label="Name", value="Ada", hint="who?").to_dict()
        )
        assert isinstance(elem, InputTextElement)
        record = _record(_inspect(_server(), elem), "it")
        assert record["kind"] == "input_text"
        props = record["props"]
        assert isinstance(props, dict)
        assert props["value"] == "Ada"
        assert props["hint"] == "who?"
