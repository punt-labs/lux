"""Unit tests for punt_lux.tools — MCP tool functions."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from pathlib import Path
from typing import cast
from unittest.mock import MagicMock, patch

import pytest
from fastmcp.exceptions import ToolError
from mcp.types import ImageContent, TextContent

from punt_lux.commands._faults import render_screenshot_fault
from punt_lux.hub import Hub
from punt_lux.hub.callback_hold import CallbackRouter
from punt_lux.hub.callback_menu import CallbackMenuReplica
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_display import HubDisplay
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.inbox import bind_inbox, ensure_writer, inbox_depth_for
from punt_lux.hub.menu_registry import HubMenuRegistry
from punt_lux.hub.peripherals import DISPLAY, peripherals
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations import Operations
from punt_lux.operations.display_connection import HubDisplayConnection
from punt_lux.operations.operations_deps import OperationsDeps
from punt_lux.operations.ports import HubPorts
from punt_lux.operations.room_requests import RoomAccess
from punt_lux.service.display_mode_store import DisplayModeStore
from punt_lux.service.display_paths import DisplayPaths
from punt_lux.tools import (
    clear,
    clear_scene,
    get_display_info,
    inspect_scene,
    list_scenes,
    ping,
    publish,
    recv,
    screenshot,
    set_menu,
    show,
    show_table,
    subscribe,
    update,
)
from punt_lux.tools.server import _session_key
from punt_lux.wire.model import (
    CheckboxElement,
    CollapsingHeaderElement,
    ColorPickerElement,
    ComboElement,
    DrawElement,
    GroupElement,
    InputTextElement,
    MarkdownElement,
    PlotElement,
    PongMessage,
    ProgressElement,
    QueryResponse,
    SelectableElement,
    SliderElement,
    SpinnerElement,
    TabBarElement,
    TableElement,
    TextElement,
    TreeElement,
    WindowElement,
)
from punt_lux.wire.model.agent_factory import agent_element_factory
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.element import Element as DomainElement
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.scene_presentation import SceneLayout, ScenePresentation
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations import (
    DisplayModeState,
    FrameSpec,
    OpError,
    SceneInspection,
    SceneList,
)
from tests.picture_double import picture, picture_payload
from tests.placed_caller import ROOM, place_writer, placed_caller, unplaced_caller


class TestElementFromDict:
    def test_text_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "text", "id": "t1", "content": "Hello", "style": "heading"}
        )
        assert elem.kind == "text"
        assert elem.id == "t1"

    def test_button_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "button", "id": "b1", "label": "Click"}
        )
        assert elem.kind == "button"

    def test_image_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "image", "id": "i1", "path": "/img.png"}
        )
        assert elem.kind == "image"

    def test_separator_element(self) -> None:
        elem = agent_element_factory().element_from_dict({"kind": "separator"})
        assert elem.kind == "separator"

    def test_missing_kind_raises(self) -> None:
        with pytest.raises(ValueError, match="kind"):
            agent_element_factory().element_from_dict({"id": "t1", "content": "Hi"})

    def test_text_missing_content_raises(self) -> None:
        # PY-EH-8 / Bug-H + SFH-NEW-1: required wire fields raise a typed
        # ValueError naming the kind and field, no silent default.
        with pytest.raises(ValueError, match=r"text element.*'content'"):
            agent_element_factory().element_from_dict({"kind": "text", "id": "t1"})

    def test_button_defaults_label_to_empty(self) -> None:
        elem = agent_element_factory().element_from_dict({"kind": "button", "id": "b1"})
        assert elem.label == ""

    def test_slider_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "slider", "id": "sl1", "label": "Vol", "value": 50.0}
        )
        assert elem.kind == "slider"
        assert elem.id == "sl1"

    def test_slider_defaults(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "slider", "id": "sl1"}
        )
        assert isinstance(elem, SliderElement)
        assert elem.label == ""
        assert elem.value == 0.0

    def test_checkbox_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "checkbox", "id": "cb1", "label": "On", "value": True}
        )
        assert isinstance(elem, CheckboxElement)
        assert elem.value is True

    def test_combo_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "combo", "id": "co1", "label": "Pick", "items": ["A", "B"]}
        )
        assert isinstance(elem, ComboElement)
        assert elem.items == ["A", "B"]

    def test_input_text_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "input_text", "id": "it1", "label": "Name", "hint": "who?"}
        )
        assert isinstance(elem, InputTextElement)
        assert elem.hint == "who?"

    def test_radio_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "radio", "id": "r1", "label": "Opt", "items": ["X", "Y"]}
        )
        assert elem.kind == "radio"

    def test_color_picker_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "color_picker", "id": "cp1", "label": "Bg", "value": "#FF0000"}
        )
        assert isinstance(elem, ColorPickerElement)
        assert elem.value == "#FF0000"

    def test_draw_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {
                "kind": "draw",
                "id": "d1",
                "width": 200,
                "commands": [{"cmd": "line", "p1": [0, 0], "p2": [10, 10]}],
            }
        )
        assert isinstance(elem, DrawElement)
        assert elem.width == 200
        assert len(elem.commands) == 1

    def test_draw_element_defaults(self) -> None:
        elem = agent_element_factory().element_from_dict({"kind": "draw", "id": "d1"})
        assert isinstance(elem, DrawElement)
        assert elem.width == 400
        assert elem.height == 300
        assert elem.commands == ()

    def test_group_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {
                "kind": "group",
                "id": "g1",
                "layout": "columns",
                "children": [{"kind": "text", "id": "t1", "content": "Hi"}],
            }
        )
        assert isinstance(elem, GroupElement)
        assert elem.layout == "columns"
        assert len(elem.children) == 1

    def test_group_defaults(self) -> None:
        elem = agent_element_factory().element_from_dict({"kind": "group", "id": "g1"})
        assert isinstance(elem, GroupElement)
        assert elem.layout == "rows"
        assert elem.children == ()

    def test_tab_bar_element(self) -> None:
        # An all-ABC subtree (a text child) decodes onto the ABC path, where
        # tabs are typed ``Tab`` value objects carrying a stable ``tab_id``.
        elem = agent_element_factory().element_from_dict(
            {
                "kind": "tab_bar",
                "id": "tb1",
                "tabs": [
                    {
                        "id": "tab-a",
                        "label": "A",
                        "children": [{"kind": "text", "id": "t1", "content": "In A"}],
                    },
                ],
            }
        )
        assert isinstance(elem, TabBarElement)
        assert len(elem.tabs) == 1
        assert elem.tabs[0].label == "A"
        assert elem.tabs[0].tab_id == "tab-a"
        assert elem.active_tab == "tab-a"

    def test_collapsing_header_element(self) -> None:
        # An all-ABC subtree (a button child) decodes onto the ABC path, where
        # the Hub-authoritative view field is ``open`` (default_open collapses
        # into it).
        elem = agent_element_factory().element_from_dict(
            {
                "kind": "collapsing_header",
                "id": "ch1",
                "label": "Details",
                "open": True,
                "children": [{"kind": "button", "id": "b1", "label": "Go"}],
            }
        )
        assert isinstance(elem, CollapsingHeaderElement)
        assert elem.label == "Details"
        assert elem.open is True
        assert len(elem.children) == 1

    def test_window_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {
                "kind": "window",
                "id": "w1",
                "title": "Panel",
                "x": 100,
                "y": 50,
                "children": [{"kind": "text", "id": "t1", "content": "Hi"}],
            }
        )
        assert isinstance(elem, WindowElement)
        assert elem.title == "Panel"
        assert elem.placement.x == 100
        assert len(elem.children) == 1

    def test_window_defaults(self) -> None:
        elem = agent_element_factory().element_from_dict({"kind": "window", "id": "w1"})
        assert isinstance(elem, WindowElement)
        assert elem.title == ""
        assert elem.placement.width == 300.0
        assert elem.flags.no_move is False
        assert elem.children == ()

    def test_selectable_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "selectable", "id": "s1", "label": "Item", "selected": True}
        )
        assert isinstance(elem, SelectableElement)
        assert elem.label == "Item"
        assert elem.selected is True

    def test_selectable_defaults(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "selectable", "id": "s1"}
        )
        assert isinstance(elem, SelectableElement)
        assert elem.label == ""
        assert elem.selected is False

    def test_tree_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {
                "kind": "tree",
                "id": "tr1",
                "label": "Files",
                "nodes": [
                    {"label": "src", "children": [{"label": "main.py"}]},
                ],
            }
        )
        assert isinstance(elem, TreeElement)
        assert elem.label == "Files"
        assert len(elem.nodes) == 1

    def test_tree_defaults(self) -> None:
        elem = agent_element_factory().element_from_dict({"kind": "tree", "id": "tr1"})
        assert isinstance(elem, TreeElement)
        assert elem.label == ""
        assert elem.nodes == ()

    def test_table_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {
                "kind": "table",
                "id": "tbl1",
                "columns": ["Name", "Score"],
                "rows": [["Alice", 95], ["Bob", 87]],
                "flags": ["borders", "row_bg", "resizable"],
            }
        )
        assert isinstance(elem, TableElement)
        assert list(elem.columns) == ["Name", "Score"]
        assert len(elem.rows) == 2
        assert elem.flags.resizable is True

    def test_table_defaults(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "table", "id": "tbl1"}
        )
        assert isinstance(elem, TableElement)
        assert elem.columns == ()
        assert elem.rows == ()
        assert elem.flags.to_wire() == ["borders", "row_bg"]

    def test_plot_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {
                "kind": "plot",
                "id": "p1",
                "title": "Trend",
                "x_label": "Time",
                "y_label": "Value",
                "series": [
                    {"label": "y", "type": "line", "x": [1, 2, 3], "y": [10, 20, 15]},
                ],
            }
        )
        assert isinstance(elem, PlotElement)
        assert elem.title == "Trend"
        assert elem.x_label == "Time"
        assert len(elem.series) == 1

    def test_plot_defaults(self) -> None:
        elem = agent_element_factory().element_from_dict({"kind": "plot", "id": "p1"})
        assert isinstance(elem, PlotElement)
        assert elem.title == ""
        assert elem.x_label == ""
        assert elem.y_label == ""
        assert elem.view.width == -1
        assert elem.view.height == 300
        assert elem.series == ()

    def test_progress_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "progress", "id": "pg1", "fraction": 0.75, "label": "75%"}
        )
        assert isinstance(elem, ProgressElement)
        assert elem.fraction == 0.75
        assert elem.label == "75%"

    def test_progress_missing_fraction_raises(self) -> None:
        # PY-EH-8 / Bug-H + SFH-NEW-1: required wire fields raise a typed
        # ValueError naming the kind and field, no silent default.
        with pytest.raises(ValueError, match=r"progress element.*'fraction'"):
            agent_element_factory().element_from_dict({"kind": "progress", "id": "pg1"})

    def test_progress_label_optional(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "progress", "id": "pg1", "fraction": 0.0}
        )
        assert isinstance(elem, ProgressElement)
        assert elem.label == ""

    def test_spinner_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "spinner", "id": "sp1", "label": "Wait", "radius": 20.0}
        )
        assert isinstance(elem, SpinnerElement)
        assert elem.label == "Wait"
        assert elem.radius == 20.0

    def test_spinner_defaults(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "spinner", "id": "sp1"}
        )
        assert isinstance(elem, SpinnerElement)
        assert elem.radius == 16.0
        assert elem.color == "#3399FF"

    def test_markdown_element(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "markdown", "id": "md1", "content": "**bold**"}
        )
        assert isinstance(elem, MarkdownElement)
        assert elem.content == "**bold**"

    def test_markdown_missing_content_raises(self) -> None:
        # PY-EH-8 / Bug-H + SFH-NEW-1: required wire fields raise a typed
        # ValueError naming the kind and field, no silent default.
        with pytest.raises(ValueError, match=r"markdown element.*'content'"):
            agent_element_factory().element_from_dict({"kind": "markdown", "id": "md1"})

    def test_tooltip_from_dict(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "text", "id": "t1", "content": "hi", "tooltip": "help"}
        )
        assert elem.tooltip == "help"

    def test_tooltip_default_none(self) -> None:
        elem = agent_element_factory().element_from_dict(
            {"kind": "text", "id": "t1", "content": "hi"}
        )
        assert elem.tooltip is None

    def test_unknown_kind_raises(self) -> None:
        with pytest.raises(ValueError, match="no decoder for kind='bogus'"):
            agent_element_factory().element_from_dict({"kind": "bogus", "id": "x"})


def _mock_client() -> MagicMock:
    client = MagicMock()
    client.is_connected = True
    return client


def _scoped(local_id: str) -> SceneId:
    """The store key ``local_id`` composes to for the default "local" session."""
    return SceneId(ConnectionScopedId.compose(ConnectionId("local"), local_id))


def _bad_table(element_id: str = "bad") -> dict[str, object]:
    """A table dict whose single row is short — one validation error."""
    return {
        "kind": "table",
        "id": element_id,
        "columns": ["A", "B"],
        "rows": [["only-one"]],
    }


class TestSetMenuTool:
    @placed_caller()
    def test_set_menu_writes_the_hub_registry(self) -> None:
        # Verify the write at the Hub. Even the writer cannot list global menus.
        from punt_lux.hub.replicator_instance import hub_menu_registry
        from punt_lux.tools import list_menus

        menus = [{"label": "Tools", "items": [{"label": "Run", "id": "run"}]}]
        assert set_menu(menus) == "ok"
        assert any(m.label == "Tools" for m in hub_menu_registry.menu_bar())
        assert list_menus() == OpError(
            code="rejected", reason="Global inventory unavailable"
        )


class TestShowTool:
    def test_unplaced_writer_cannot_install_a_valid_scene(self) -> None:
        from punt_lux.hub import hub_display

        with unplaced_caller() as scope:
            with pytest.raises(ToolError, match="Room access unavailable"):
                show("panel", [{"kind": "text", "id": "text", "content": "hello"}])
            scene = SceneId(ConnectionScopedId.compose(scope.connection_id, "panel"))
            assert hub_display.scene_roots(scene) == []

    def test_show_marks_the_scene_dirty(self, monkeypatch: pytest.MonkeyPatch) -> None:
        factory = _resident_store()
        client = _bind_store(monkeypatch, factory)

        result = show("s1", [{"kind": "text", "id": "t1", "content": "Hi"}])

        assert result == "shown:s1"  # the caller's own raw name, unchanged
        assert client.replicator.dirtied == [_scoped("s1")]

    def test_show_returns_shown_without_waiting_on_the_display(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        factory = _resident_store()
        client = _bind_store(monkeypatch, factory)

        result = show("s1", [{"kind": "text", "id": "t1", "content": "Hi"}])

        # The tool never contacts the display — it writes the Hub and returns.
        assert result == "shown:s1"
        client.show.assert_not_called()

    def test_show_installs_scene_in_the_hub_store(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        factory = _resident_store()
        store = factory.display
        _bind_store(monkeypatch, factory)

        show("s1", [{"kind": "text", "id": "t1", "content": "Hi"}])

        # The authoritative store carries the scene before any send happens.
        assert store.resolve(_scoped("s1"), ElementId("t1")).id == "t1"

    def test_show_records_the_frame_for_the_scene(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        factory = _resident_store()
        store = factory.display
        _bind_store(monkeypatch, factory)

        show(
            "s1",
            [{"kind": "text", "id": "t1", "content": "Hi"}],
            frame_id="dash",
        )

        # The recorded presentation is what the replicator resends the scene with.
        presentation = store.frames.presentation_for(_scoped("s1"))
        assert presentation.frame_id == str(_scoped("dash"))

    def test_show_without_a_frame_synthesizes_one_at_the_scene_id(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # THE RULE inherited at the MCP show surface: a call that names no frame
        # still records a frame named by the scene id — no scene goes unframed.
        factory = _resident_store()
        store = factory.display
        _bind_store(monkeypatch, factory)

        show("s1", [{"kind": "text", "id": "t1", "content": "Hi"}])

        presentation = store.frames.presentation_for(_scoped("s1"))
        assert presentation.frame_id == str(_scoped("s1"))
        assert presentation.frame_title == "s1"  # never composed — a human label

    @placed_caller()
    @patch.object(peripherals.require(DISPLAY), "asks")
    def test_show_rejects_an_unknown_layout(self, mock_get: MagicMock) -> None:
        # An out-of-set layout is rejected at the wire boundary before anything is
        # installed — the error names the allowed values and the client is never
        # touched, so a typo cannot reach the store or the display.
        client = _mock_client()
        mock_get.return_value = client

        # Cast past the SceneLayout type to simulate a wire caller sending an
        # out-of-set value — the runtime parse must still reject it.
        with pytest.raises(ToolError) as _exc:
            show("s1", [], layout=cast("SceneLayout", "diagonal"))
        result = str(_exc.value)

        assert result == (
            "error: layout must be single/rows/columns/grid, got 'diagonal'"
        )
        client.show.assert_not_called()

    def test_show_valid_table_renders(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Demonstration (a): a well-formed table validates clean and is accepted.
        factory = _resident_store()
        client = _bind_store(monkeypatch, factory)

        result = show(
            "s1",
            [
                {
                    "kind": "table",
                    "id": "sales",
                    "columns": ["Name", "Score"],
                    "rows": [["Alice", 95], ["Bob", 87]],
                },
            ],
        )
        assert result == "shown:s1"
        assert client.replicator.dirtied == [_scoped("s1")]

    @placed_caller()
    @patch.object(peripherals.require(DISPLAY), "asks")
    def test_show_rejects_table_with_mismatched_row(self, mock_get: MagicMock) -> None:
        # Demonstration (b): a short row collects an actionable error and the
        # tree is NOT rendered — the client is never called.
        client = _mock_client()
        mock_get.return_value = client

        with pytest.raises(ToolError) as _exc:
            show(
                "s1",
                [
                    {
                        "kind": "table",
                        "id": "sales",
                        "columns": ["Name", "Score", "Rank"],
                        "rows": [["Alice", 95]],
                    },
                ],
            )
        result = str(_exc.value)
        assert result.startswith("error: scene not rendered")
        assert "[table 'sales']" in result
        assert "2 cell(s)" in result
        assert "3 column(s)" in result
        client.show.assert_not_called()

    @placed_caller()
    @patch.object(peripherals.require(DISPLAY), "asks")
    def test_show_collects_error_from_table_nested_in_group(
        self, mock_get: MagicMock
    ) -> None:
        # Demonstration (c): a bad table nested in a group beside a valid
        # element — the walk collects the table's error across the hierarchy.
        client = _mock_client()
        mock_get.return_value = client

        with pytest.raises(ToolError) as _exc:
            show(
                "s1",
                [
                    {
                        "kind": "group",
                        "id": "g1",
                        "children": [
                            {"kind": "text", "id": "ok", "content": "fine"},
                            {
                                "kind": "table",
                                "id": "nested",
                                "columns": ["A", "B"],
                                "rows": [["only-one"]],
                            },
                        ],
                    },
                ],
            )
        result = str(_exc.value)
        assert result.startswith("error: scene not rendered")
        assert "[table 'nested']" in result
        assert "1 validation error(s):" in result
        client.show.assert_not_called()

    @placed_caller()
    @patch.object(peripherals.require(DISPLAY), "asks")
    def test_show_rejects_bad_table_nested_in_window(self, mock_get: MagicMock) -> None:
        client = _mock_client()
        mock_get.return_value = client

        with pytest.raises(ToolError) as _exc:
            show(
                "s1",
                [
                    {
                        "kind": "window",
                        "id": "w1",
                        "children": [_bad_table("in_window")],
                    },
                ],
            )
        result = str(_exc.value)
        assert result.startswith("error: scene not rendered")
        assert "[table 'in_window']" in result
        client.show.assert_not_called()

    @placed_caller()
    @patch.object(peripherals.require(DISPLAY), "asks")
    def test_show_rejects_bad_table_nested_in_tab_bar(
        self, mock_get: MagicMock
    ) -> None:
        client = _mock_client()
        mock_get.return_value = client

        with pytest.raises(ToolError) as _exc:
            show(
                "s1",
                [
                    {
                        "kind": "tab_bar",
                        "id": "tb1",
                        "tabs": [{"label": "One", "children": [_bad_table("in_tab")]}],
                    },
                ],
            )
        result = str(_exc.value)
        assert result.startswith("error: scene not rendered")
        assert "[table 'in_tab']" in result
        client.show.assert_not_called()

    @placed_caller()
    @patch.object(peripherals.require(DISPLAY), "asks")
    def test_show_rejects_bad_table_nested_in_collapsing_header(
        self, mock_get: MagicMock
    ) -> None:
        client = _mock_client()
        mock_get.return_value = client

        with pytest.raises(ToolError) as _exc:
            show(
                "s1",
                [
                    {
                        "kind": "collapsing_header",
                        "id": "ch1",
                        "label": "Details",
                        "children": [_bad_table("in_header")],
                    },
                ],
            )
        result = str(_exc.value)
        assert result.startswith("error: scene not rendered")
        assert "[table 'in_header']" in result
        client.show.assert_not_called()

    @placed_caller()
    @patch.object(peripherals.require(DISPLAY), "asks")
    def test_show_rejects_bad_table_nested_in_modal(self, mock_get: MagicMock) -> None:
        client = _mock_client()
        mock_get.return_value = client

        with pytest.raises(ToolError) as _exc:
            show(
                "s1",
                [
                    {
                        "kind": "modal",
                        "id": "m1",
                        "title": "Confirm",
                        "children": [_bad_table("in_modal")],
                    },
                ],
            )
        result = str(_exc.value)
        assert result.startswith("error: scene not rendered")
        assert "[table 'in_modal']" in result
        client.show.assert_not_called()

    @placed_caller()
    @patch.object(peripherals.require(DISPLAY), "asks")
    def test_show_rejects_tree_with_malformed_node(self, mock_get: MagicMock) -> None:
        # A tree's nodes are a typed value family, not elements — a non-mapping
        # node is rejected at the wire boundary (like a malformed draw command),
        # not silently dropped, and the scene is never rendered.
        client = _mock_client()
        mock_get.return_value = client

        with pytest.raises(ToolError) as _exc:
            show(
                "s1",
                [{"kind": "tree", "id": "files", "label": "Files", "nodes": [42]}],
            )
        result = str(_exc.value)
        assert result.startswith("error: scene not rendered")
        assert "nodes[0] must be a mapping" in result
        client.show.assert_not_called()

    @placed_caller()
    @patch.object(peripherals.require(DISPLAY), "asks")
    def test_show_recurses_three_levels_deep(self, mock_get: MagicMock) -> None:
        # container -> container -> bad leaf: the walk reaches a table two
        # containers down and still collects its error.
        client = _mock_client()
        mock_get.return_value = client

        with pytest.raises(ToolError) as _exc:
            show(
                "s1",
                [
                    {
                        "kind": "window",
                        "id": "w1",
                        "children": [
                            {
                                "kind": "collapsing_header",
                                "id": "ch1",
                                "label": "Nested",
                                "children": [_bad_table("deep")],
                            },
                        ],
                    },
                ],
            )
        result = str(_exc.value)
        assert result.startswith("error: scene not rendered")
        assert "[table 'deep']" in result
        client.show.assert_not_called()

    @placed_caller()
    @patch.object(peripherals.require(DISPLAY), "asks")
    def test_show_aggregates_two_bad_tables(self, mock_get: MagicMock) -> None:
        client = _mock_client()
        mock_get.return_value = client

        with pytest.raises(ToolError) as _exc:
            show("s1", [_bad_table("first"), _bad_table("second")])
        result = str(_exc.value)
        assert result.startswith("error: scene not rendered")
        assert "[table 'first']" in result
        assert "[table 'second']" in result
        assert "2 validation error(s):" in result
        client.show.assert_not_called()


class TestShowTableTool:
    def test_show_table_takes_one_frame_object_carrying_its_ending(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        factory = _resident_store()
        _bind_store(monkeypatch, factory)

        result = show_table(
            "t4",
            columns=["A"],
            rows=[["x"]],
            frame=FrameSpec(frame_id="board", end_action="none"),
        )

        assert result == "shown:t4"
        held = factory.display.frames.presentation_for(_scoped("t4"))
        assert held.frame_id == str(_scoped("board"))
        assert held.ending.end_action == "none"

    def test_show_table_minimal(self, monkeypatch: pytest.MonkeyPatch) -> None:
        factory = _resident_store()
        store = factory.display
        _bind_store(monkeypatch, factory)

        result = show_table(
            "t1",
            columns=["Name", "Score"],
            rows=[["Alice", 95], ["Bob", 87]],
        )
        assert result == "shown:t1"
        elements: list[object] = list(store.scene_roots(_scoped("t1")))
        # No chrome — the basic grid is the sole root (no wrapping group).
        assert len(elements) == 1
        table = elements[0]
        assert isinstance(table, TableElement)
        assert list(table.columns) == ["Name", "Score"]
        assert table.flags.to_wire() == ["borders", "row_bg"]
        assert table.selection_mode == "none"

    def test_show_table_with_filters_and_detail(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        factory = _resident_store()
        store = factory.display
        _bind_store(monkeypatch, factory)

        result = show_table(
            "t2",
            columns=["ID", "Title", "Status"],
            rows=[["1", "Fix bug", "Open"]],
            filters=[
                {"type": "search", "column": [0, 1], "hint": "Search..."},
                {"type": "combo", "column": 2, "items": ["All", "Open"]},
            ],
            detail={
                "fields": ["ID", "Status"],
                "rows": [["1", "Open"]],
                "body": ["A bug that needs fixing."],
            },
            title="Issues",
        )
        assert result == "shown:t2"
        # Chrome is composed from primitives under one group root; the grid and
        # detail share the frame through a draggable split pane below the filters.
        root: object = store.scene_roots(_scoped("t2"))[0]
        assert isinstance(root, GroupElement)
        kinds = [type(child).__name__ for child in root.children]
        assert kinds == [
            "InputTextElement",
            "ComboElement",
            "SplitPaneElement",
        ]
        split = root.children[-1]
        assert isinstance(split, GroupElement)
        assert [type(c).__name__ for c in split.children] == [
            "TableElement",
            "MarkdownElement",
        ]
        table = next(c for c in split.children if isinstance(c, TableElement))
        # Detail present -> single-select (the detail binds to one anchor row).
        assert table.selection_mode == "single"

    def test_show_table_custom_flags(self, monkeypatch: pytest.MonkeyPatch) -> None:
        factory = _resident_store()
        store = factory.display
        _bind_store(monkeypatch, factory)

        show_table("t3", columns=["A"], rows=[["x"]], flags=["borders", "resizable"])

        table: object = store.scene_roots(_scoped("t3"))[0]
        assert isinstance(table, TableElement)
        assert table.flags.to_wire() == ["borders", "resizable"]


def _resident_store(*keys: str) -> HubStoreFactory:
    """Give each caller a user-placed writer before seeding its output scenes."""
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    for key in ("local", *keys):
        connection = ConnectionId(key)
        identity = ClientIdentity(kind="mcp-session", name=key)
        factory.lifecycle.identify(connection, identity, UNOBSERVED)
        place_writer(factory.display, Scope.in_process(connection))
    return factory


def _seed_store(
    store: HubDisplay,
    *,
    scene: str = "s1",
    header_id: str = "hdr",
    is_open: bool = False,
    label: str = "Details",
) -> CollapsingHeaderElement:
    """Install one Hub-authoritative collapsing header under connection 'local'.

    'local' is the default ``_session_key``, so the tools resolve the same owner
    that seeded the scene. The header's ``open`` flag is the Hub-authoritative
    field an agent drives through ``update``.
    """
    header = CollapsingHeaderElement(id=header_id, label=label, open=is_open)
    # Seeded at the composed key a real show() would produce, so update()/
    # clear()'s own composition (against the default "local" session) finds
    # it (DES-086).
    store.show_scene(
        Scope.in_process(ConnectionId("local")),
        _scoped(scene),
        [header],
        ScenePresentation(_scoped(scene), scene),
    )
    return header


class _ReplicatorSpy:
    """Records mark_dirty — the tool's only contact with sends."""

    dirtied: list[SceneId]
    __slots__ = ("dirtied",)

    def __new__(cls) -> _ReplicatorSpy:
        self = super().__new__(cls)
        self.dirtied = []
        return self

    def mark_dirty(self, scene_id: SceneId) -> None:
        self.dirtied.append(scene_id)

    def mark_menus(self) -> None:
        """Swallow the menu-dirty flag; the spy only records scene signals."""

    @property
    def disconnected_delay(self) -> float:
        return 0.0


def _bind_store(monkeypatch: pytest.MonkeyPatch, factory: HubStoreFactory) -> MagicMock:
    """Route the operations at one isolated store and a recording replicator.

    ``show`` / ``update`` / ``clear`` reach the store through the ``OPERATIONS``
    facade the tools import. Binding a facade over one isolated store and a
    recording replicator keeps the singletons out of the test; the spy is
    attached to the returned client as ``client.replicator``.
    """
    spy = _ReplicatorSpy()
    clients = factory.clients
    ops = Operations(
        OperationsDeps(
            factory.display,
            spy,
            lifecycle=factory.lifecycle,
            rooms=RoomAccess(factory.display, factory.display.rooms),
            clients=clients,
            hub=Hub(),
            menu_registry=HubMenuRegistry(clients),
            callback_router=CallbackRouter(clients),
            callback_menus=CallbackMenuReplica(clients),
            ports=HubPorts(
                element_factory=hub_element_factory,
                ensure_writer=ensure_writer,
                bind_inbox=bind_inbox,
                inbox_depth=inbox_depth_for,
                display_port=HubDisplayConnection(
                    is_running=lambda: DisplayPaths().is_running(),
                    clients=peripherals.require(DISPLAY),
                ),
            ),
        ).concerns()
    )
    monkeypatch.setattr("punt_lux.tools.tools.OPERATIONS", ops)
    client = _mock_client()
    monkeypatch.setattr(peripherals.require(DISPLAY), "asks", lambda: client)
    client.replicator = spy
    return client


def _seed_group_with_child(
    store: HubDisplay,
    *,
    scene: str = "s1",
    group_id: str = "g1",
    child_id: str = "t1",
    content: str = "hi",
    connection: str = "local",
) -> None:
    """Install a group root with one ABC text child under ``connection``.

    The child is a non-root id the Hub installs and owns via subtree recursion,
    so ``update`` can patch it through the same ownership + resolve path a root
    takes.
    """
    group = agent_element_factory().element_from_dict(
        {
            "kind": "group",
            "id": group_id,
            "children": [{"kind": "text", "id": child_id, "content": content}],
        }
    )
    # Seeded at the composed key a real show() would produce, so update()'s
    # own composition (against ``connection``) finds it (DES-086).
    sid = SceneId(ConnectionScopedId.compose(ConnectionId(connection), scene))
    store.show_scene(
        Scope.in_process(ConnectionId(connection)),
        sid,
        [cast("DomainElement", group)],
        ScenePresentation(sid, scene),
    )


class TestUpdateTool:
    def test_update_writes_hub_store_and_marks_dirty(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An agent ``update`` mutates the authoritative store and marks it dirty."""
        factory = _resident_store()
        store = factory.display
        _seed_store(store, is_open=False)
        client = _bind_store(monkeypatch, factory)

        result = update("s1", [{"id": "hdr", "set": {"open": True}}])

        assert result == "shown:s1"
        # Authoritative store — NOT a display copy — carries the new value.
        header = store.resolve(_scoped("s1"), ElementId("hdr"))
        assert isinstance(header, CollapsingHeaderElement)
        assert header.open is True
        # The scene is marked dirty; the replicator resends it from the store.
        assert client.replicator.dirtied == [_scoped("s1")]

    def test_update_remove_drops_element_from_hub_store(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A ``remove`` patch evicts the element from the authoritative store."""
        factory = _resident_store()
        store = factory.display
        _seed_store(store)
        client = _bind_store(monkeypatch, factory)

        result = update("s1", [{"id": "hdr", "remove": True}])

        assert result == "shown:s1"
        assert store.scene_roots(_scoped("s1")) == []
        with pytest.raises(LookupError):
            store.resolve(_scoped("s1"), ElementId("hdr"))
        assert client.replicator.dirtied == [_scoped("s1")]

    def test_update_rejects_patch_that_invalidates_element(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A patch that fails the element's self-validation is rejected in full."""
        factory = _resident_store()
        store = factory.display
        _seed_store(store, label="Details")
        client = _bind_store(monkeypatch, factory)

        with pytest.raises(ToolError) as _exc:
            update("s1", [{"id": "hdr", "set": {"label": ""}}])
        result = str(_exc.value)

        assert result.startswith("error: scene not updated")
        # The authoritative store is untouched; nothing is re-pushed.
        header = store.resolve(_scoped("s1"), ElementId("hdr"))
        assert isinstance(header, CollapsingHeaderElement)
        assert header.label == "Details"
        client.show_async.assert_not_called()

    def test_update_unknown_element_is_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Patching an id the Hub never installed fails loud, not silently."""
        factory = _resident_store()
        store = factory.display
        _seed_store(store)
        client = _bind_store(monkeypatch, factory)

        with pytest.raises(ToolError) as _exc:
            update("s1", [{"id": "ghost", "set": {"open": True}}])
        result = str(_exc.value)

        assert result.startswith("error: scene not updated")
        # The store is untouched — the seeded header survives the rejection.
        assert store.resolve(_scoped("s1"), ElementId("hdr")).id == "hdr"
        client.show_async.assert_not_called()

    def test_update_rejects_patch_with_no_set_and_no_remove(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A patch that is neither a removal nor a ``set`` mapping is rejected.

        The old ``from_wire`` silently dropped such a patch and still acked; now
        the whole batch is refused and the offending id is named.
        """
        factory = _resident_store()
        store = factory.display
        _seed_store(store)
        client = _bind_store(monkeypatch, factory)

        with pytest.raises(ToolError) as _exc:
            update("s1", [{"id": "hdr"}])
        result = str(_exc.value)

        assert result.startswith("error: scene not updated")
        assert "hdr" in result
        client.show_async.assert_not_called()

    def test_update_rejects_set_that_is_not_a_mapping(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A ``set`` whose value is not a mapping is rejected, not dropped."""
        factory = _resident_store()
        store = factory.display
        _seed_store(store)
        client = _bind_store(monkeypatch, factory)

        with pytest.raises(ToolError) as _exc:
            update("s1", [{"id": "hdr", "set": "not-a-map"}])
        result = str(_exc.value)

        assert result.startswith("error: scene not updated")
        assert "hdr" in result
        client.show_async.assert_not_called()

    def test_update_rejects_remove_false_with_no_set(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A falsy ``remove`` with no ``set`` is malformed, not a silent no-op."""
        factory = _resident_store()
        store = factory.display
        _seed_store(store)
        client = _bind_store(monkeypatch, factory)

        with pytest.raises(ToolError) as _exc:
            update("s1", [{"id": "hdr", "remove": False}])
        result = str(_exc.value)

        assert result.startswith("error: scene not updated")
        assert "hdr" in result
        client.show_async.assert_not_called()

    def test_update_rejects_remove_and_set_together(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A patch carrying both ``remove`` and ``set`` is refused whole.

        The old ``from_wire`` took the truthy ``remove`` and silently discarded
        the ``set``; now the mutually-exclusive shape is rejected and the store
        is untouched.
        """
        factory = _resident_store()
        store = factory.display
        _seed_store(store)
        client = _bind_store(monkeypatch, factory)

        with pytest.raises(ToolError) as _exc:
            update("s1", [{"id": "hdr", "remove": True, "set": {"open": True}}])
        result = str(_exc.value)

        assert result.startswith("error: scene not updated")
        assert "hdr" in result
        # The seeded header survives untouched.
        header = store.resolve(_scoped("s1"), ElementId("hdr"))
        assert isinstance(header, CollapsingHeaderElement)
        assert header.open is False
        client.show_async.assert_not_called()

    def test_update_rejects_non_boolean_remove(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A truthy but non-boolean ``remove`` (``"yes"``) is refused loud.

        The old ``from_wire`` treated any truthy value as a removal, so
        ``{"remove": "yes"}`` silently dropped the element; now it is rejected.
        """
        factory = _resident_store()
        store = factory.display
        _seed_store(store)
        client = _bind_store(monkeypatch, factory)

        with pytest.raises(ToolError) as _exc:
            update("s1", [{"id": "hdr", "remove": "yes"}])
        result = str(_exc.value)

        assert result.startswith("error: scene not updated")
        assert "hdr" in result
        # The seeded header survives — the malformed remove never landed.
        assert store.resolve(_scoped("s1"), ElementId("hdr")).id == "hdr"
        client.show_async.assert_not_called()

    def test_update_rejects_patch_missing_id(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A patch with no ``id`` is a clean rejection, not a raw ``KeyError``."""
        factory = _resident_store()
        store = factory.display
        _seed_store(store)
        client = _bind_store(monkeypatch, factory)

        with pytest.raises(ToolError) as _exc:
            update("s1", [{"set": {"open": True}}])
        result = str(_exc.value)

        assert result.startswith("error: scene not updated")
        assert "id" in result
        client.show_async.assert_not_called()

    def test_update_merges_duplicate_id_patches(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Two patches on one id merge and commit as a single unit."""
        factory = _resident_store()
        store = factory.display
        _seed_store(store, is_open=False, label="Details")
        client = _bind_store(monkeypatch, factory)

        result = update(
            "s1",
            [
                {"id": "hdr", "set": {"open": True}},
                {"id": "hdr", "set": {"label": "Renamed"}},
            ],
        )

        assert result == "shown:s1"
        header = store.resolve(_scoped("s1"), ElementId("hdr"))
        assert isinstance(header, CollapsingHeaderElement)
        assert header.open is True
        assert header.label == "Renamed"
        assert client.replicator.dirtied == [_scoped("s1")]

    def test_update_duplicate_id_cumulative_invalid_is_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Two patches whose merged result is invalid reject the whole batch.

        Each patch alone is well-typed, but their cumulative effect (an empty
        label) fails self-validation. The merged patch validates once as a unit,
        so neither half lands and the store keeps its original value.
        """
        factory = _resident_store()
        store = factory.display
        _seed_store(store, is_open=False, label="Details")
        client = _bind_store(monkeypatch, factory)

        with pytest.raises(ToolError) as _exc:
            update(
                "s1",
                [
                    {"id": "hdr", "set": {"open": True}},
                    {"id": "hdr", "set": {"label": ""}},
                ],
            )
        result = str(_exc.value)

        assert result.startswith("error: scene not updated")
        header = store.resolve(_scoped("s1"), ElementId("hdr"))
        assert isinstance(header, CollapsingHeaderElement)
        assert header.open is False
        assert header.label == "Details"
        client.show_async.assert_not_called()

    def test_update_batch_one_invalid_leaves_valid_untouched(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A multi-element batch with one invalid patch commits nothing."""
        factory = _resident_store()
        store = factory.display
        first = CollapsingHeaderElement(id="a", label="First", open=False)
        second = CollapsingHeaderElement(id="b", label="Second", open=False)
        store.show_scene(
            Scope.in_process(ConnectionId("local")),
            _scoped("s1"),
            [cast("DomainElement", first), cast("DomainElement", second)],
            ScenePresentation(_scoped("s1"), "s1"),
        )
        client = _bind_store(monkeypatch, factory)

        with pytest.raises(ToolError) as _exc:
            update(
                "s1",
                [
                    {"id": "a", "set": {"open": True}},
                    {"id": "b", "set": {"label": ""}},
                ],
            )
        result = str(_exc.value)

        assert result.startswith("error: scene not updated")
        valid = store.resolve(_scoped("s1"), ElementId("a"))
        assert isinstance(valid, CollapsingHeaderElement)
        assert valid.open is False
        client.show_async.assert_not_called()

    def test_update_mixed_valid_remove_and_invalid_set_skips_removal(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An invalid set in the batch prevents an otherwise-valid removal."""
        factory = _resident_store()
        store = factory.display
        keep = CollapsingHeaderElement(id="keep", label="Keep", open=False)
        drop = CollapsingHeaderElement(id="drop", label="Drop", open=False)
        store.show_scene(
            Scope.in_process(ConnectionId("local")),
            _scoped("s1"),
            [cast("DomainElement", keep), cast("DomainElement", drop)],
            ScenePresentation(_scoped("s1"), "s1"),
        )
        client = _bind_store(monkeypatch, factory)

        with pytest.raises(ToolError) as _exc:
            update(
                "s1",
                [
                    {"id": "drop", "remove": True},
                    {"id": "keep", "set": {"label": ""}},
                ],
            )
        result = str(_exc.value)

        assert result.startswith("error: scene not updated")
        # The removal never happened — the invalid set rejects the whole batch.
        assert store.resolve(_scoped("s1"), ElementId("drop")).id == "drop"
        client.show_async.assert_not_called()

    def test_update_mutates_once_and_marks_dirty_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The remove runs once and the scene is marked dirty once — no re-drive.

        With mark-and-return there is no push-retry region that could re-drive
        the mutation against an already-deleted id: update mutates the store and
        signals the replicator exactly once, then returns.
        """
        factory = _resident_store()
        store = factory.display
        _seed_store(store)
        client = _bind_store(monkeypatch, factory)

        result = update("s1", [{"id": "hdr", "remove": True}])

        assert result == "shown:s1"
        assert store.scene_roots(_scoped("s1")) == []
        with pytest.raises(LookupError):
            store.resolve(_scoped("s1"), ElementId("hdr"))
        assert client.replicator.dirtied == [_scoped("s1")]

    def test_update_cross_connection_ownership_is_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A set against an element owned by another connection is refused."""
        factory = _resident_store("intruder")
        store = factory.display
        _seed_store(store, is_open=False)  # owned by "local"
        client = _bind_store(monkeypatch, factory)

        token = _session_key.set("intruder")
        try:
            with pytest.raises(ToolError) as _exc:
                update("s1", [{"id": "hdr", "set": {"open": True}}])
            result = str(_exc.value)
        finally:
            _session_key.reset(token)

        assert result.startswith("error: scene not updated")
        header = store.resolve(_scoped("s1"), ElementId("hdr"))
        assert isinstance(header, CollapsingHeaderElement)
        assert header.open is False
        client.show_async.assert_not_called()

    def test_update_cross_connection_remove_is_rejected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An "intruder" removing "s1" can never even address "local"'s scene.

        "s1" composes against the caller's own connection (DES-086), so
        "intruder"'s "s1" and "local"'s "s1" are different store keys --
        "intruder" cannot construct local's key, not merely fail an ownership
        check against it. Its own composed scene never existed, so the update
        is refused as absent, leaking nothing about whether "local"'s scene
        exists. Local's real header is what proves nothing crossed the boundary.
        """
        factory = _resident_store("intruder")
        store = factory.display
        _seed_store(store)  # owned by "local"
        client = _bind_store(monkeypatch, factory)

        token = _session_key.set("intruder")
        try:
            with pytest.raises(ToolError) as _exc:
                update("s1", [{"id": "hdr", "remove": True}])
            result = str(_exc.value)
        finally:
            _session_key.reset(token)

        assert result.startswith("error: scene not updated")
        assert store.resolve(_scoped("s1"), ElementId("hdr")).id == "hdr"
        client.show_async.assert_not_called()

    def test_update_patches_nested_child(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A non-root child inside a container is patchable through ``update``."""
        factory = _resident_store()
        store = factory.display
        _seed_group_with_child(store, child_id="t1", content="hi")
        client = _bind_store(monkeypatch, factory)

        result = update("s1", [{"id": "t1", "set": {"content": "updated"}}])

        assert result == "shown:s1"
        child = store.resolve(_scoped("s1"), ElementId("t1"))
        assert isinstance(child, TextElement)
        assert child.content == "updated"
        assert client.replicator.dirtied == [_scoped("s1")]

    def test_update_rejects_immutable_id_field_abc(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A ``set`` targeting ``id`` on an ABC element is refused, untouched."""
        factory = _resident_store()
        store = factory.display
        _seed_store(store)
        client = _bind_store(monkeypatch, factory)

        with pytest.raises(ToolError) as _exc:
            update("s1", [{"id": "hdr", "set": {"id": "renamed"}}])
        result = str(_exc.value)

        assert result.startswith("error: scene not updated")
        assert "immutable" in result
        assert store.resolve(_scoped("s1"), ElementId("hdr")).id == "hdr"
        client.show_async.assert_not_called()

    def test_update_rejects_unknown_field_abc(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An unknown field on an ABC element is a clean rejection."""
        factory = _resident_store()
        store = factory.display
        _seed_store(store)
        client = _bind_store(monkeypatch, factory)

        with pytest.raises(ToolError) as _exc:
            update("s1", [{"id": "hdr", "set": {"nonexistent": 1}}])
        result = str(_exc.value)

        assert result.startswith("error: scene not updated")
        assert "unknown field" in result
        client.show_async.assert_not_called()

    def test_update_mixed_abc_and_legacy_batch_both_land_one_repush(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An ABC patch and a legacy patch in one batch both land, re-pushed once.

        This is the central design claim: the write path above the seam is
        branch-free, so a mixed batch commits through one uniform loop and the Hub
        re-pushes the affected scene exactly once.
        """
        factory = _resident_store()
        store = factory.display
        header = CollapsingHeaderElement(id="hdr", label="Details", open=False)
        selectable = agent_element_factory().element_from_dict(
            {"kind": "selectable", "id": "sl1", "label": "opt", "selected": False}
        )
        store.show_scene(
            Scope.in_process(ConnectionId("local")),
            _scoped("s1"),
            [cast("DomainElement", header), cast("DomainElement", selectable)],
            ScenePresentation(_scoped("s1"), "s1"),
        )
        client = _bind_store(monkeypatch, factory)

        result = update(
            "s1",
            [
                {"id": "hdr", "set": {"open": True}},
                {"id": "sl1", "set": {"selected": True}},
            ],
        )

        assert result == "shown:s1"
        patched_header = store.resolve(_scoped("s1"), ElementId("hdr"))
        assert isinstance(patched_header, CollapsingHeaderElement)
        assert patched_header.open is True
        patched_selectable = store.resolve(_scoped("s1"), ElementId("sl1"))
        assert isinstance(patched_selectable, SelectableElement)
        assert patched_selectable.selected is True
        assert client.replicator.dirtied == [_scoped("s1")]

    def test_update_setter_bug_surfaces_as_bug(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An incidental bug inside a setter propagates, never laundered.

        The writer catches only the documented setter-refusal exceptions
        (``ValueError`` / ``TypeError``). A setter that raises ``AttributeError``
        is a real internal fault, so it surfaces rather than becoming an
        agent-facing "reason".
        """
        factory = _resident_store()
        store = factory.display
        _seed_store(store)
        _bind_store(monkeypatch, factory)

        def _boom(self: object, value: object) -> None:
            raise AttributeError("internal setter fault")

        monkeypatch.setattr(CollapsingHeaderElement, "_set_open", _boom)

        with pytest.raises(AttributeError, match="internal setter fault"):
            update("s1", [{"id": "hdr", "set": {"open": True}}])


class TestClearTool:
    def test_clear_empties_hub_store_and_marks_the_scene_dirty(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Clear empties the caller's authoritative scenes, blanking each one by one."""
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        store = factory.display
        _seed_store(store)
        client = _bind_store(monkeypatch, factory)

        result = clear()

        assert result == "cleared"
        assert store.scene_roots(_scoped("s1")) == []
        assert store.elements_owned_by(ConnectionId("local")) == ()
        # Per-scene dirty, never a global blank: the display drops only the caller's
        # emptied scenes, so another agent's UI cannot be wiped by this clear.
        assert client.replicator.dirtied == [_scoped("s1")]

    def test_clear_scene_empties_only_the_named_scene(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """clear_scene(scene_id) removes just that scene; the others stay up."""
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        store = factory.display
        _seed_store(store, scene="s1", header_id="a")
        _seed_store(store, scene="s2", header_id="b", label="B")
        client = _bind_store(monkeypatch, factory)

        result = clear_scene("s1")

        assert result == "cleared"
        assert store.scene_roots(_scoped("s1")) == []
        assert store.resolve(_scoped("s2"), ElementId("b")).id == "b"
        assert client.replicator.dirtied == [_scoped("s1")]

    def test_clear_scene_of_an_unknown_scene_reports_an_error_not_cleared(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A mistyped id must read as an error, never a false "cleared"."""
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        client = _bind_store(monkeypatch, factory)

        with pytest.raises(ToolError) as _exc:
            clear_scene("ghost")
        result = str(_exc.value)

        assert result != "cleared"
        assert result.startswith("error:")
        assert "ghost" in result
        assert client.replicator.dirtied == []

    def test_clear_leaves_other_connections_scenes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Clear empties only the caller's Hub scenes; another agent's survives."""
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        store = factory.display
        _seed_store(store, scene="s1", header_id="hdr")  # owned by "local"
        other = CollapsingHeaderElement(id="other", label="Other", open=False)
        store.replace_scene(
            Scope.in_process(ConnectionId("agent-b")),
            SceneId("s-other"),
            [cast("DomainElement", other)],
        )
        _bind_store(monkeypatch, factory)

        result = clear()

        assert result == "cleared"
        assert store.scene_roots(_scoped("s1")) == []
        # agent-b's scene is untouched by local's clear.
        assert store.resolve(SceneId("s-other"), ElementId("other")).id == "other"

    def test_clear_empties_all_scenes_the_caller_owns(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A caller owning several scenes gets every one emptied."""
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        store = factory.display
        _seed_store(store, scene="s1", header_id="a")
        _seed_store(store, scene="s2", header_id="b", label="B")
        _bind_store(monkeypatch, factory)

        result = clear()

        assert result == "cleared"
        assert store.scene_roots(_scoped("s1")) == []
        assert store.scene_roots(SceneId("s2")) == []
        assert store.elements_owned_by(ConnectionId("local")) == ()


class TestPingTool:
    @patch("punt_lux.operations.display_connection.time")
    @patch.object(peripherals.require(DISPLAY), "asks")
    @patch.object(DisplayPaths, "is_running", return_value=True)
    def test_ping_returns_rtt(
        self,
        mock_running: MagicMock,
        mock_get: MagicMock,
        mock_time: MagicMock,
    ) -> None:
        client = _mock_client()
        # The connection reads monotonic before the send and after the pong; the
        # difference is the rtt. A pong ts is still required as a validity signal.
        mock_time.monotonic.side_effect = [1000.0, 1000.042]
        client.asks().ping.return_value = PongMessage(ts=1000.0, display_ts=1000.005)
        mock_get.return_value = client.asks()

        result = asyncio.run(ping())
        assert result == "pong rtt=0.042s"

    @patch.object(peripherals.require(DISPLAY), "asks")
    @patch.object(DisplayPaths, "is_running", return_value=True)
    def test_ping_timeout(self, mock_running: MagicMock, mock_get: MagicMock) -> None:
        client = _mock_client()
        client.asks().ping.return_value = None
        mock_get.return_value = client.asks()

        with pytest.raises(ToolError, match="timeout"):
            asyncio.run(ping())


class TestRecvTool:
    @placed_caller()
    def test_recv_business_event(self) -> None:
        assert subscribe("work.saved") == "subscribed:work.saved"
        assert publish("work.saved", {"id": "save_btn"}) == "delivered:1"
        assert asyncio.run(recv()) == 'event:work.saved:{"id": "save_btn"}'

    @placed_caller()
    def test_recv_none(self) -> None:
        assert subscribe("work.saved") == "subscribed:work.saved"
        assert asyncio.run(recv()) == "none"

    def test_recv_refuses_a_wait_over_the_bound(self) -> None:
        with pytest.raises(ToolError, match="timeout_seconds"):
            asyncio.run(recv(timeout_seconds=61.0))


def _init_display_mode_repo(root: Path) -> None:
    git = shutil.which("git") or "/usr/bin/git"
    subprocess.run([git, "init", "-q", str(root)], check=True)
    (root / ".gitignore").write_text(".punt-labs/local/\n")


class TestDisplayModeTool:
    def test_display_mode_returns_on(self, tmp_path: Path) -> None:
        _init_display_mode_repo(tmp_path)
        (tmp_path / ".punt-labs").mkdir()
        (tmp_path / ".punt-labs" / "lux.md").write_text(
            '---\ndisplay: "y"\n---\n', encoding="utf-8"
        )
        assert get_display_info(part="mode", repo=str(tmp_path)) == DisplayModeState(
            mode="on"
        )

    def test_display_mode_returns_off_when_unset(self, tmp_path: Path) -> None:
        _init_display_mode_repo(tmp_path)
        assert get_display_info(part="mode", repo=str(tmp_path)) == DisplayModeState(
            mode="off"
        )


class TestDisplayModeRepoArg:
    """Setting the display mode moved out of the Hub entirely (DES-088) --
    the CLI writes ``DisplayModeStore`` directly (``cli/display.py``), so
    there is no ``set_display_mode`` MCP tool left to drive from here. These
    tests seed state the same way that write path does -- a direct
    ``DisplayModeStore`` write -- and exercise the surviving ``display_info``
    mode part against it.
    """

    def test_set_then_read_roundtrip_in_repo(self, tmp_path: Path) -> None:
        _init_display_mode_repo(tmp_path)
        assert DisplayModeStore(str(tmp_path)).write("y") is None
        assert (tmp_path / ".punt-labs/local/lux/display.local.md").exists()
        assert get_display_info(part="mode", repo=str(tmp_path)) == DisplayModeState(
            mode="on"
        )

        assert DisplayModeStore(str(tmp_path)).write("n") is None
        assert get_display_info(part="mode", repo=str(tmp_path)) == DisplayModeState(
            mode="off"
        )

    def test_repo_paths_are_isolated(self, tmp_path: Path) -> None:
        repo_a = tmp_path / "a"
        repo_b = tmp_path / "b"
        repo_a.mkdir()
        repo_b.mkdir()
        _init_display_mode_repo(repo_a)
        _init_display_mode_repo(repo_b)
        DisplayModeStore(str(repo_a)).write("y")
        DisplayModeStore(str(repo_b)).write("n")
        assert get_display_info(part="mode", repo=str(repo_a)) == DisplayModeState(
            mode="on"
        )
        assert get_display_info(part="mode", repo=str(repo_b)) == DisplayModeState(
            mode="off"
        )

    def test_repo_must_be_absolute(self) -> None:
        result = get_display_info(part="mode", repo="relative/path")
        assert isinstance(result, OpError)
        assert "absolute path" in result.reason

    def test_repo_must_exist(self, tmp_path: Path) -> None:
        result = get_display_info(part="mode", repo=str(tmp_path / "does-not-exist"))
        assert isinstance(result, OpError)
        assert "does not exist" in result.reason

    def test_repo_must_be_directory(self, tmp_path: Path) -> None:
        file_path = tmp_path / "regular-file"
        file_path.write_text("not a directory")
        result = get_display_info(part="mode", repo=str(file_path))
        assert isinstance(result, OpError)
        assert "must be a directory" in result.reason

    def test_repo_empty_string_is_refused(self) -> None:
        result = get_display_info(part="mode", repo="")
        assert isinstance(result, OpError)
        assert "repo is required" in result.reason

    def test_repo_is_required_for_the_mode_part(self) -> None:
        result = get_display_info(part="mode")
        assert result == OpError(
            code="invalid_request", reason="repo is required for part=mode"
        )


class TestClearIsDisplayIndependent:
    """Clear never checks or contacts the display — the store is the authority.

    Emptying the store must not hinge on the display being up. Clear always
    empties the caller's scenes, signals the replicator, and returns "cleared";
    the replicator alone deals with the display in the background.
    """

    @patch.object(peripherals.require(DISPLAY), "asks")
    def test_clear_never_probes_or_reaches_the_display(
        self, mock_get: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        store = factory.display
        _seed_store(store)
        _bind_store(monkeypatch, factory)

        result = clear()

        assert result == "cleared"
        # The tool thread never opens a connection to the display.
        mock_get.assert_not_called()

    def test_clear_empties_the_store_and_signals_a_scene_blank(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        store = factory.display
        _seed_store(store)
        client = _bind_store(monkeypatch, factory)

        result = clear()

        assert result == "cleared"
        assert store.scene_roots(_scoped("s1")) == []
        assert store.elements_owned_by(ConnectionId("local")) == ()
        assert client.replicator.dirtied == [_scoped("s1")]

    @patch.object(peripherals.require(DISPLAY), "asks")
    def test_clear_returns_cleared_even_with_an_empty_store(
        self, mock_get: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # An empty store has nothing to clear, but the tool still returns cleared
        # and never contacts the display.
        _bind_store(monkeypatch, HubStoreFactory(GraceSetting(GracePeriod.default())))

        result = clear()

        assert result == "cleared"
        mock_get.assert_not_called()


class TestPingNoAutoSpawn:
    @patch.object(peripherals.require(DISPLAY), "asks")
    @patch.object(DisplayPaths, "is_running", return_value=False)
    def test_ping_not_running(
        self, mock_running: MagicMock, mock_get: MagicMock
    ) -> None:
        with pytest.raises(ToolError, match="not running"):
            asyncio.run(ping())
        mock_get.assert_not_called()

    @patch("punt_lux.operations.display_connection.time")
    @patch.object(peripherals.require(DISPLAY), "asks")
    @patch.object(DisplayPaths, "is_running", return_value=True)
    def test_ping_returns_rtt_when_running(
        self,
        mock_running: MagicMock,
        mock_get: MagicMock,
        mock_time: MagicMock,
    ) -> None:
        client = _mock_client()
        mock_time.monotonic.side_effect = [1000.0, 1000.042]
        client.asks().ping.return_value = PongMessage(ts=1000.0, display_ts=1000.005)
        mock_get.return_value = client.asks()

        result = asyncio.run(ping())
        assert result == "pong rtt=0.042s"


class TestInspectSceneTool:
    """inspect_scene reads the authoritative Hub store, not the display."""

    def test_inspect_scene_returns_the_hub_tree(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        factory = _resident_store()
        store = factory.display
        _seed_group_with_child(store, scene="s1", group_id="g1", child_id="t1")
        _bind_store(monkeypatch, factory)

        result = inspect_scene("s1")
        assert isinstance(result, SceneInspection)
        assert result.scene_id == "s1"
        assert result.elements[0].id == "g1"
        assert result.elements[0].children[0].id == "t1"

    def test_inspect_scene_unknown_scene_is_not_found(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _bind_store(monkeypatch, _resident_store())
        result = inspect_scene("missing")
        assert isinstance(result, OpError)
        assert result.code == "not_found"


class TestListScenesTool:
    """list_scenes reads the authoritative Hub store, not the display."""

    def test_list_scenes_returns_the_hub_scenes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        factory = _resident_store()
        store = factory.display
        _seed_group_with_child(store, scene="s1", group_id="g1", child_id="t1")
        _bind_store(monkeypatch, factory)

        result = list_scenes()
        assert isinstance(result, SceneList)
        assert any(s.local_id == "s1" for s in result.scenes)

    def test_list_scenes_empty_store(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from punt_lux.hub.hub_composition import HubComposition
        from punt_lux.operations.frame_visibility_proxy import FrameVisibilityProxy
        from punt_lux.operations.scene_listing import SceneListing
        from punt_lux.wire.operations.inspect_scope import HUB_ONLY

        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        _bind_store(monkeypatch, factory)
        visibility = FrameVisibilityProxy(HubComposition.display_port())
        result = SceneListing(factory.display, visibility).read(HUB_ONLY)
        assert isinstance(result, SceneList)
        assert result.scenes == []
        # With no window there is no resident to whom the Hub may disclose this.
        assert list_scenes() == OpError(
            code="rejected", reason="Room access unavailable"
        )
        assert result.frames == []


class TestScreenshotTool:
    @staticmethod
    def _display_fault() -> str:
        """Check the Display's diagnostic before the Room guard redacts it."""
        port = HubDisplayConnection(
            is_running=DisplayPaths().is_running, clients=peripherals.require(DISPLAY)
        )
        result = port.query("screenshot", {"room_id": ROOM}).resolve()
        assert isinstance(result, OpError)
        return render_screenshot_fault(result).text

    def test_unplaced_caller_never_reaches_the_display(self) -> None:
        with (
            unplaced_caller(),
            patch.object(DisplayPaths, "is_running", return_value=True),
            patch.object(peripherals.require(DISPLAY), "asks") as asks,
        ):
            with pytest.raises(ToolError, match="Room access unavailable"):
                screenshot()
            asks.assert_not_called()

    @placed_caller()
    @patch.object(peripherals.require(DISPLAY), "asks")
    @patch.object(DisplayPaths, "is_running", return_value=True)
    def test_resident_cannot_receive_an_unlabelled_desktop_picture(
        self, mock_running: MagicMock, mock_get: MagicMock
    ) -> None:
        port = mock_get.return_value
        port.connection_id = "d1"
        port.query.return_value = QueryResponse(
            id=1, method="screenshot", result=picture_payload()
        )
        with pytest.raises(ToolError, match=r"^error: Room capture unavailable$"):
            screenshot()
        port.query.assert_called_once_with("screenshot", {"room_id": ROOM})

    @placed_caller()
    @patch.object(peripherals.require(DISPLAY), "asks")
    @patch.object(DisplayPaths, "is_running", return_value=True)
    def test_screenshot_returns_the_picture_the_display_painted(
        self, mock_running: MagicMock, mock_get: MagicMock
    ) -> None:
        client = _mock_client()
        client.asks().connection_id = "d1"  # the dial the reply is attributed to
        client.asks().query.return_value = QueryResponse(
            id=1,
            method="screenshot",
            result={**picture_payload(), "room_number": 1, "room_name": "Studio"},
        )
        mock_get.return_value = client.asks()

        image, line = screenshot().content
        assert isinstance(image, ImageContent)
        assert image.data == picture().png
        assert isinstance(line, TextContent)
        assert line.text == "Lux, 4 x 2, Room 1 Studio"
        client.asks().query.assert_called_once_with("screenshot", {"room_id": ROOM})

    @placed_caller()
    @patch.object(peripherals.require(DISPLAY), "asks")
    @patch.object(DisplayPaths, "is_running", return_value=True)
    def test_screenshot_redacts_the_displays_refusal(
        self, mock_running: MagicMock, mock_get: MagicMock
    ) -> None:
        client = _mock_client()
        client.asks().connection_id = "d1"
        client.asks().query.return_value = QueryResponse(
            id=1, method="screenshot", error="a screenshot is already waiting"
        )
        mock_get.return_value = client.asks()

        assert self._display_fault() == "error: a screenshot is already waiting"
        with pytest.raises(ToolError, match=r"^error: Room capture unavailable$"):
            screenshot()

    @placed_caller()
    @patch.object(DisplayPaths, "is_running", return_value=False)
    def test_stopped_display_advice_stays_local(self, mock_running: MagicMock) -> None:
        assert "Run `lux display start` on its machine" in self._display_fault()
        with pytest.raises(ToolError, match=r"^error: Room capture unavailable$"):
            screenshot()

    @placed_caller()
    @patch.object(peripherals.require(DISPLAY), "asks")
    @patch.object(DisplayPaths, "is_running", return_value=True)
    def test_late_reply_advice_stays_local(
        self, mock_running: MagicMock, mock_get: MagicMock
    ) -> None:
        client = _mock_client()
        client.asks().connection_id = "d1"
        client.asks().query.return_value = None  # no reply within the wait
        mock_get.return_value = client.asks()

        assert self._display_fault() == "The screenshot took too long. Try again."
        with pytest.raises(ToolError, match=r"^error: Room capture unavailable$"):
            screenshot()


class TestSessionKey:
    def test_default_is_local(self) -> None:
        assert _session_key.get() == "local"

    def test_set_and_reset(self) -> None:
        token = _session_key.set("ws-42")
        try:
            assert _session_key.get() == "ws-42"
        finally:
            _session_key.reset(token)
        assert _session_key.get() == "local"
