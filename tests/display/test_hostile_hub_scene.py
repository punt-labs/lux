"""A Hub's scene frame cannot run code, read files or crash the Display's decoder.

Every case feeds bytes through the Display's own read path
(``FrameReader.drain_typed(CLIENT_VOCABULARY)``, the call ``ClientReader`` makes)
and asserts the refusal names what was wrong. The Display decodes a scene's
elements with the per-kind JSON decoders only, so a crafted pickle is refused as
an element without a kind and its ``__reduce__`` never runs (DES-111). The
cases cover crafted pickles, kinds outside the closed list, wrong field types,
the size and depth caps, images that name a file, and the handler table.
"""

from __future__ import annotations

import base64
import pickle
import socket
import struct
import tempfile
from pathlib import Path
from typing import Any

import pytest

from punt_lux.display.socket_listener_callbacks import SocketListenerCallbacks
from punt_lux.display.socket_server import SocketListener
from punt_lux.wire.model import FrameReader, ReadyMessage, encode_frame, recv_message
from punt_lux.wire.model.frame_header import HEADER_FORMAT, MAX_MESSAGE_SIZE
from punt_lux.wire.model.json_payload import MAX_NESTING
from punt_lux.wire.model.messages.remote_handler_table import (
    MAX_HANDLERS_PER_BUCKET,
    MAX_SCENE_HANDLERS,
)
from punt_lux.wire.model.messages.wire_vocabulary import (
    CLIENT_VOCABULARY,
    DISPLAY_VOCABULARY,
)

# Calls recorded by the gadget's ``__reduce__`` target; a refusal leaves it empty.
GADGET_CALLS: list[str] = []


def record_gadget(marker: str) -> None:
    """The callable a hostile pickle names; it must never run on the Display."""
    GADGET_CALLS.append(marker)


class _Gadget:
    """Pickles to a call of :func:`record_gadget` when it is loaded."""

    def __reduce__(self) -> tuple[object, ...]:
        return (record_gadget, ("ran on the display",))


def _decode(frame: dict[str, Any]) -> list[object]:
    reader = FrameReader()
    reader.feed(encode_frame(frame))
    return list(reader.drain_typed(CLIENT_VOCABULARY))


def _scene(elements: list[object], **extra: object) -> dict[str, Any]:
    return {"type": "scene", "id": "s", "frame_id": "f", "elements": elements, **extra}


class TestCraftedPickle:
    def test_a_pickled_gadget_never_runs(self) -> None:
        GADGET_CALLS.clear()
        payload = base64.b64encode(pickle.dumps(_Gadget())).decode("ascii")
        with pytest.raises((TypeError, ValueError)):
            _decode(_scene([{"_pickled": payload}]))
        assert GADGET_CALLS == []

    def test_a_pickled_entry_is_refused_as_an_element_without_a_kind(self) -> None:
        payload = base64.b64encode(pickle.dumps([1, 2])).decode("ascii")
        with pytest.raises(ValueError, match="'kind'"):
            _decode(_scene([{"_pickled": payload}]))

    def test_a_display_rejects_the_frame_that_carried_a_pickle_and_keeps_running(
        self, tmp_path: Path
    ) -> None:
        """The real socket boundary records the refusal and drops only that peer."""
        GADGET_CALLS.clear()
        payload = base64.b64encode(pickle.dumps(_Gadget())).decode("ascii")
        errors: list[tuple[str, str, str]] = []
        server = SocketListener(
            SocketListenerCallbacks(
                on_message=lambda _sock, _msg: None,
                on_client_disconnected=lambda _fd: None,
                on_error=lambda sev, msg, ctx: errors.append((sev, msg, ctx)),
            )
        )
        sock_path = Path(tempfile.mkdtemp(prefix="lux-")) / "d.sock"
        try:
            server.setup(sock_path)
            client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            client.connect(str(sock_path))
            try:
                server.accept_connections()
                ready = recv_message(client, DISPLAY_VOCABULARY, timeout=2.0)
                assert isinstance(ready, ReadyMessage)
                client.sendall(
                    encode_frame({**_scene([{"_pickled": payload}]), "seq": 1})
                )
                server.poll_clients()  # must not raise: the Display survives
                assert any(ctx == "message_parse" for _sev, _msg, ctx in errors)
                assert (
                    len(server.clients) == 1
                )  # the frame is rejected; the stream is aligned
            finally:
                client.close()
        finally:
            server.shutdown()
        assert GADGET_CALLS == []


class TestClosedKinds:
    def test_an_unknown_kind_is_refused_by_name(self) -> None:
        with pytest.raises(ValueError, match="no decoder for kind='exec'"):
            _decode(_scene([{"kind": "exec", "id": "x"}]))

    def test_an_unknown_kind_inside_a_container_is_refused_by_name(self) -> None:
        group = {"kind": "group", "id": "g", "children": [{"kind": "exec", "id": "x"}]}
        with pytest.raises(ValueError, match="kind='exec'"):
            _decode(_scene([group]))

    def test_an_element_that_is_not_an_object_is_refused(self) -> None:
        with pytest.raises(TypeError, match="element wire must be a mapping"):
            _decode(_scene([42]))

    def test_elements_that_are_not_a_list_are_refused(self) -> None:
        with pytest.raises(ValueError, match="scene elements must be a present list"):
            _decode(_scene({"kind": "text"}))  # type: ignore[arg-type]


class TestTypedFields:
    def test_a_field_of_the_wrong_type_is_refused_by_name(self) -> None:
        with pytest.raises((TypeError, ValueError), match="content"):
            _decode(_scene([{"kind": "text", "id": "t", "content": 7}]))

    def test_an_id_of_the_wrong_type_is_refused_by_name(self) -> None:
        with pytest.raises((TypeError, ValueError), match="id"):
            _decode(_scene([{"kind": "text", "id": ["t"], "content": "x"}]))


class TestCaps:
    def test_a_frame_over_the_size_cap_is_refused_before_it_is_read(self) -> None:
        reader = FrameReader()
        reader.feed(struct.pack(HEADER_FORMAT, MAX_MESSAGE_SIZE + 1))
        with pytest.raises(ValueError, match="exceeds maximum size"):
            reader.drain_typed(CLIENT_VOCABULARY)

    def test_a_tree_past_the_depth_cap_is_refused_before_it_is_decoded(
        self,
    ) -> None:
        tree: dict[str, object] = {"kind": "text", "id": "leaf", "content": "x"}
        for depth in range(MAX_NESTING):
            tree = {"kind": "group", "id": f"g{depth}", "children": [tree]}
        with pytest.raises(ValueError, match="nests deeper than"):
            _decode(_scene([tree]))


_PATH_IMAGE = {"kind": "image", "id": "img", "path": "/etc/passwd"}


class TestPathImages:
    def test_an_image_that_names_a_file_is_refused_by_name(self) -> None:
        image = {"kind": "image", "id": "img", "path": "/etc/passwd"}
        with pytest.raises(ValueError, match="names a file path"):
            _decode(_scene([image]))

    @pytest.mark.parametrize(
        "container",
        [
            {"kind": "group", "id": "c", "children": [_PATH_IMAGE]},
            {"kind": "window", "id": "c", "title": "W", "children": [_PATH_IMAGE]},
            {"kind": "modal", "id": "c", "title": "M", "children": [_PATH_IMAGE]},
            {
                "kind": "collapsing_header",
                "id": "c",
                "label": "H",
                "open": False,
                "children": [_PATH_IMAGE],
            },
            {
                "kind": "tab_bar",
                "id": "c",
                "tabs": [
                    {"label": "First", "children": []},
                    {"label": "Hidden", "children": [_PATH_IMAGE]},
                ],
            },
        ],
        ids=["group", "window", "modal", "closed-header", "inactive-tab"],
    )
    def test_a_nested_image_that_names_a_file_is_refused_by_name(
        self, container: dict[str, object]
    ) -> None:
        with pytest.raises(ValueError, match="names a file path"):
            _decode(_scene([container]))


_BUTTON = {"kind": "button", "id": "b", "label": "B"}


class TestHandlerTable:
    @pytest.mark.parametrize(
        ("table", "match"),
        [
            ([], "remote_handlers must be a mapping"),
            ({"b": ["button_clicked"]}, r"remote_handlers\['b'\] must be a mapping"),
            ({"ghost": {"button_clicked": 1}}, "not in the scene"),
            ({"b": {"value_changed": 1}}, "does not fire 'value_changed'"),
            ({"b": {"button_clicked": 0}}, "must be a count"),
            ({"b": {"button_clicked": True}}, "must be a count"),
            ({"b": {"button_clicked": "1"}}, "must be a count"),
            ({"b": {"button_clicked": 10**9}}, "must be a count"),
        ],
        ids=[
            "not-a-mapping",
            "entry-not-a-mapping",
            "unknown-element",
            "kind-not-fired",
            "zero",
            "bool",
            "string",
            "huge",
        ],
    )
    def test_a_bad_handler_table_is_refused_by_name(
        self, table: object, match: str
    ) -> None:
        with pytest.raises(ValueError, match=match):
            _decode(_scene([_BUTTON], remote_handlers=table))

    def test_handlers_on_an_id_two_elements_share_are_refused_by_name(self) -> None:
        twins: list[object] = [_BUTTON, {**_BUTTON, "label": "Twin"}]
        table = {"b": {"button_clicked": 1}}
        with pytest.raises(ValueError, match="more than one element has"):
            _decode(_scene(twins, remote_handlers=table))

    def test_a_table_past_the_scene_handler_cap_is_refused_by_name(self) -> None:
        """A small frame may not make the Display allocate millions of slots."""
        count = MAX_SCENE_HANDLERS // MAX_HANDLERS_PER_BUCKET + 1
        buttons: list[object] = [{**_BUTTON, "id": f"b{i}"} for i in range(count)]
        table = {
            f"b{i}": {"button_clicked": MAX_HANDLERS_PER_BUCKET} for i in range(count)
        }
        with pytest.raises(ValueError, match="over the 65536 a scene may hold"):
            _decode(_scene(buttons, remote_handlers=table))

    @pytest.mark.parametrize(
        "declared",
        [
            {"handlers": [{"event": "click", "publish": ["x"]}]},
            {"click": "go"},
            {"publish": ["x"]},
        ],
        ids=["handlers", "click_sugar", "publish_list_sugar"],
    )
    @pytest.mark.parametrize("where", ["root", "group_child", "tab_child"])
    def test_an_element_that_declares_handlers_is_refused_by_name(
        self, declared: dict[str, object], where: str
    ) -> None:
        """Only the table declares buckets; a decoder never builds a Hub's chain."""
        button: dict[str, object] = {**_BUTTON, **declared}
        match where:
            case "group_child":
                entry: dict[str, object] = {
                    "kind": "group",
                    "id": "g",
                    "children": [button],
                }
            case "tab_child":
                entry = {
                    "kind": "tab_bar",
                    "id": "tb",
                    "tabs": [{"label": "A", "children": [button]}],
                }
            case _:
                entry = button
        with pytest.raises(ValueError, match="'b' declares handlers"):
            _decode(_scene([entry]))

    def test_a_publish_declaration_installs_nothing(self) -> None:
        """A button's publish mapping is data; only the table declares buckets."""
        button = {**_BUTTON, "publish": {"topic": "t"}}
        [scene] = _decode(_scene([button]))
        [element] = scene.elements  # type: ignore[attr-defined]
        assert element.handler_summary() == {}
