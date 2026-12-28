"""Scene elements cross the Hub→Display wire as per-kind JSON (DES-111).

Every shipped kind round-trips through ``SceneCodec`` with its fields intact;
the Hub's handler buckets arrive as stand-ins the Display wraps for remote
dispatch; a split pane stays a split pane; and an image the agent named by path
crosses as the file's bytes, never as the path.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

import pytest

from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.elements.abc_kind_table import DEFAULT_ABC_REGISTRY
from punt_lux.wire.model.elements.button import ButtonElement
from punt_lux.wire.model.elements.group import GroupElement
from punt_lux.wire.model.elements.image import ImageElement
from punt_lux.wire.model.elements.split_pane import SplitPaneElement
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.frame_header import MAX_MESSAGE_SIZE
from punt_lux.wire.model.handlers.hub_stand_in import HubHandlerStandIn
from punt_lux.wire.model.handlers.remote_dispatch import RemoteDispatchGroup
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.interaction import ButtonClicked
from punt_lux.wire.model.messages import remote_handler_table, scene_image_inliner
from punt_lux.wire.model.messages.remote_handler_table import MAX_HANDLERS_PER_BUCKET
from punt_lux.wire.model.messages.remote_invocation import (
    RemoteEventHandlerInvocation,
)
from punt_lux.wire.model.messages.scene_codec import SceneCodec
from punt_lux.wire.model.messages.scene_image_inliner import (
    MAX_INLINE_IMAGE_BYTES,
    SceneImageInliner,
)

_PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
_REQUIRED: dict[str, dict[str, object]] = {
    "image": {"data": base64.b64encode(_PNG_1X1).decode("ascii")},
    "markdown": {"content": "m"},
    "progress": {"fraction": 0.5},
    "terminal": {"session": "s1"},
    "text": {"content": "t"},
}


def _hub(raw: dict[str, object]) -> object:
    return hub_element_factory(ConnectionId("owner")).element_from_dict(raw)


def _cross(*elements: object) -> list[object]:
    """Send the Hub's elements through the scene wire and return the Display's."""
    message = SceneMessage(id="s", elements=list(elements), frame_id="f")  # type: ignore[arg-type]
    return list(SceneCodec.decode(SceneCodec.encode(message)).elements)


def _click(element_id: str) -> ButtonClicked:
    return ButtonClicked(
        scene_id=SceneId("s"),
        element_id=ElementId(element_id),
        owner_id=ClientId("owner"),
    )


@pytest.mark.parametrize("kind", sorted(DEFAULT_ABC_REGISTRY.all_kinds))
def test_every_shipped_kind_crosses_with_its_fields_and_handler_counts(
    kind: str,
) -> None:
    raw: dict[str, object] = {"kind": kind, "id": "element", **_REQUIRED.get(kind, {})}
    if kind == "button":
        raw["handlers"] = [{"event": "click", "publish": ["clicked"]}]
    hub = _hub(raw)
    [display] = _cross(hub)
    assert display.to_dict() == hub.to_dict()  # type: ignore[attr-defined]
    assert display.remote_handler_counts() == hub.remote_handler_counts()  # type: ignore[attr-defined]


def test_a_scene_carries_handler_counts_not_handlers() -> None:
    hub = _hub(
        {
            "kind": "button",
            "id": "play",
            "label": "Play",
            "handlers": [
                {"event": "click", "publish": ["a"]},
                {"event": "click", "publish": ["b"]},
            ],
        }
    )
    message = SceneMessage(id="s", elements=[hub], frame_id="f")  # type: ignore[list-item]
    wire = SceneCodec.encode(message)
    assert wire["remote_handlers"] == {"play": {"button_clicked": 2}}
    assert "handlers" not in wire["elements"][0]


def test_the_display_wraps_stand_ins_and_sends_the_click_to_the_hub() -> None:
    hub = _hub(
        {
            "kind": "button",
            "id": "play",
            "label": "Play",
            "handlers": [{"event": "click", "publish": ["a"]}],
        }
    )
    [display] = _cross(hub)
    assert isinstance(display, ButtonElement)
    sent: list[RemoteEventHandlerInvocation] = []
    display.wrap_handlers_for_remote(sent.append)
    display.fire(_click("play"))
    assert len(sent) == 1
    assert sent[0].element_id == "play"
    assert display.handler_count(ButtonClicked) == 1


def test_an_unwrapped_stand_in_refuses_to_run_on_the_display() -> None:
    hub = _hub(
        {
            "kind": "button",
            "id": "play",
            "label": "Play",
            "handlers": [{"event": "click", "publish": ["a"]}],
        }
    )
    [display] = _cross(hub)
    assert isinstance(display, ButtonElement)
    with pytest.raises(ProgrammerError, match="runs on the Hub"):
        display.fire(_click("play"))


def test_a_button_without_hub_handlers_has_no_bucket_to_wrap() -> None:
    [display] = _cross(_hub({"kind": "button", "id": "b", "label": "B"}))
    assert isinstance(display, ButtonElement)
    display.wrap_handlers_for_remote(lambda _inv: None)
    assert display.handler_summary() == {}


def test_a_nested_button_s_handlers_are_declared_by_its_own_id() -> None:
    hub = _hub(
        {
            "kind": "group",
            "id": "g",
            "children": [
                {
                    "kind": "button",
                    "id": "inner",
                    "label": "In",
                    "handlers": [{"event": "click", "publish": ["a"]}],
                }
            ],
        }
    )
    [display] = _cross(hub)
    assert isinstance(display, GroupElement)
    [inner] = display.children
    display.wrap_handlers_for_remote(lambda _inv: None)
    [group] = inner._handlers[ButtonClicked]  # the wrap's own bucket
    assert isinstance(group, RemoteDispatchGroup)
    assert all(isinstance(h, HubHandlerStandIn) for h in group.original_handlers)


def test_a_split_pane_crosses_as_a_split_pane() -> None:
    pane = SplitPaneElement(
        id="split",
        top=TextElement(id="top", content="t"),
        bottom=TextElement(id="bottom", content="b"),
        default_ratio=0.3,
    )
    [display] = _cross(pane)
    assert isinstance(display, SplitPaneElement)
    assert display.default_ratio == 0.3
    assert [c.id for c in display.children] == ["top", "bottom"]


@pytest.mark.parametrize(
    ("layout", "children", "ratio"),
    [("columns", 3, 0.5), ("rows", 1, 0.5), ("rows", 3, 0.5), ("rows", 2, 1.5)],
    ids=["three-columns", "one-child", "three-children", "ratio-out-of-range"],
)
def test_a_split_that_is_not_two_panes_is_refused(
    layout: str, children: int, ratio: float
) -> None:
    raw: dict[str, object] = {
        "kind": "group",
        "id": "g",
        "layout": layout,
        "split_ratio": ratio,
        "children": [
            {"kind": "text", "id": f"t{i}", "content": "x"} for i in range(children)
        ],
    }
    with pytest.raises(ValueError, match="split_ratio needs exactly two children"):
        _hub(raw)


def test_a_split_with_a_tooltip_is_refused_by_name() -> None:
    """A split pane has no tooltip, so the decoder refuses one rather than drop it."""
    raw: dict[str, object] = {
        "kind": "group",
        "id": "g",
        "split_ratio": 0.5,
        "tooltip": "hint",
        "children": [{"kind": "text", "id": f"t{i}", "content": "x"} for i in range(2)],
    }
    with pytest.raises(ValueError, match="a split pane takes no tooltip"):
        _hub(raw)


def test_an_image_named_by_path_crosses_as_the_file_s_bytes(tmp_path: Path) -> None:
    png = tmp_path / "dot.png"
    png.write_bytes(_PNG_1X1)
    [display] = _cross(_hub({"kind": "image", "id": "img", "path": str(png)}))
    assert isinstance(display, ImageElement)
    assert display.path is None
    assert display.data is not None
    assert base64.b64decode(display.data) == _PNG_1X1


@pytest.mark.parametrize(
    "problem", ["missing", "directory", "fifo", "oversized", "not_an_image"]
)
def test_an_image_the_hub_may_not_send_crosses_empty(
    tmp_path: Path, problem: str, caplog: pytest.LogCaptureFixture
) -> None:
    target = tmp_path / "img"
    match problem:
        case "directory":
            target.mkdir()
        case "fifo":
            os.mkfifo(target)  # opening it blocking would hang the Hub
        case "oversized":
            target.write_bytes(b"\0" * (MAX_INLINE_IMAGE_BYTES + 1))
        case "not_an_image":
            # A path may not ship an arbitrary file, such as a key, to a Display.
            target.write_bytes(b"-----BEGIN OPENSSH PRIVATE KEY-----\n")
        case _:
            pass
    [display] = _cross(_hub({"kind": "image", "id": "img", "path": str(target)}))
    assert isinstance(display, ImageElement)
    assert display.data == ""
    assert str(target) in caplog.text


def test_one_scene_s_images_share_one_byte_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scene_image_inliner, "MAX_SCENE_IMAGE_BYTES", len(_PNG_1X1))
    png = tmp_path / "dot.png"
    png.write_bytes(_PNG_1X1)
    first, second = _cross(
        _hub({"kind": "image", "id": "a", "path": str(png)}),
        _hub({"kind": "image", "id": "b", "path": str(png)}),
    )
    assert isinstance(first, ImageElement)
    assert isinstance(second, ImageElement)
    assert first.data
    assert second.data == ""


def test_images_an_agent_sent_as_data_count_against_the_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scene_image_inliner, "MAX_SCENE_IMAGE_BYTES", len(_PNG_1X1))
    png = tmp_path / "dot.png"
    png.write_bytes(_PNG_1X1)
    inline = base64.b64encode(_PNG_1X1).decode("ascii")
    first, second = _cross(
        _hub({"kind": "image", "id": "a", "data": inline}),
        _hub({"kind": "image", "id": "b", "path": str(png)}),
    )
    assert isinstance(first, ImageElement)
    assert isinstance(second, ImageElement)
    assert first.data == inline
    assert second.data == ""


def test_an_empty_scene_stays_empty() -> None:
    assert _cross() == []


def _button(element_id: str, handlers: int) -> object:
    return _hub(
        {
            "kind": "button",
            "id": element_id,
            "label": element_id,
            "handlers": [{"event": "click", "publish": ["a"]}] * handlers,
        }
    )


def test_a_bucket_past_the_display_s_cap_still_crosses() -> None:
    """The Hub accepts any count; the Display refuses past 256, so the Hub clamps."""
    hub = _button("b", MAX_HANDLERS_PER_BUCKET + 1)
    message = SceneMessage(id="s", elements=[hub], frame_id="f")  # type: ignore[list-item]
    wire = SceneCodec.encode(message)
    assert wire["remote_handlers"] == {"b": {"button_clicked": MAX_HANDLERS_PER_BUCKET}}
    [display] = SceneCodec.decode(wire).elements
    assert isinstance(display, ButtonElement)
    sent: list[RemoteEventHandlerInvocation] = []
    display.wrap_handlers_for_remote(sent.append)
    display.fire(_click("b"))
    assert len(sent) == 1  # one invocation per bucket, whatever its count


def test_a_scene_past_the_handler_cap_crosses_one_per_bucket(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(remote_handler_table, "MAX_SCENE_HANDLERS", 3)
    message = SceneMessage(
        id="s",
        elements=[_button("a", 2), _button("b", 2)],  # type: ignore[list-item]
        frame_id="f",
    )
    wire = SceneCodec.encode(message)
    assert wire["remote_handlers"] == {
        "a": {"button_clicked": 1},
        "b": {"button_clicked": 1},
    }
    assert len(SceneCodec.decode(wire).elements) == 2
    assert "over 3" in caplog.text


def _png_of(path: Path, size: int) -> Path:
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * (size - 8))
    return path


def test_a_scene_s_images_fit_twice_in_one_frame(tmp_path: Path) -> None:
    """``inspect_scene`` returns each image's data twice; both copies must fit."""
    png = _png_of(tmp_path / "big.png", scene_image_inliner.MAX_SCENE_IMAGE_BYTES)
    text = _hub({"kind": "text", "id": "t", "content": "x" * 1024})
    image = _hub({"kind": "image", "id": "img", "path": str(png)})
    message = SceneMessage(id="s", elements=[text, image], frame_id="f")  # type: ignore[list-item]
    wire = SceneCodec.encode(message)
    assert wire["elements"][1]["data"]
    assert 2 * len(json.dumps(wire).encode()) < MAX_MESSAGE_SIZE


def test_an_image_the_rest_of_the_scene_leaves_no_room_for_crosses_empty(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    # 5 MiB fits every per-image and per-scene cap; only the frame does not.
    png = _png_of(tmp_path / "big.png", 5 * 1024 * 1024)
    text = _hub({"kind": "text", "id": "t", "content": "x" * (2 * 1024 * 1024)})
    image = _hub({"kind": "image", "id": "img", "path": str(png)})
    message = SceneMessage(id="s", elements=[text, image], frame_id="f")  # type: ignore[list-item]
    wire = SceneCodec.encode(message)
    assert wire["elements"][1]["data"] == ""
    assert 2 * len(json.dumps(wire).encode()) < MAX_MESSAGE_SIZE
    assert str(png) in caplog.text


def test_a_publish_payload_shaped_like_an_image_is_never_read(
    tmp_path: Path,
) -> None:
    """Only image elements are inlined; a payload is data the Hub must not touch."""
    png = tmp_path / "dot.png"
    png.write_bytes(_PNG_1X1)
    payload = {"kind": "image", "id": "x", "path": str(png)}
    hub = _hub(
        {
            "kind": "button",
            "id": "b",
            "label": "B",
            "publish": {"topic": "t", "payload": payload},
        }
    )
    message = SceneMessage(id="s", elements=[hub], frame_id="f")  # type: ignore[list-item]
    wire = SceneCodec.encode(message)
    assert wire["elements"][0]["publish"]["payload"] == payload


@pytest.mark.parametrize(
    ("data", "why"),
    [
        ("not base64!", "not base64"),
        (base64.b64encode(b"\0" * (MAX_INLINE_IMAGE_BYTES + 1)).decode(), "over"),
    ],
    ids=["not_base64", "oversized"],
)
def test_inline_data_an_agent_sent_past_the_caps_crosses_empty(
    data: str, why: str, caplog: pytest.LogCaptureFixture
) -> None:
    encoded: list[dict[str, object]] = [{"kind": "image", "id": "a", "data": data}]
    SceneImageInliner().embed(encoded)
    assert encoded[0]["data"] == ""
    assert why in caplog.text
