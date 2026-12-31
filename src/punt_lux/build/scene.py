"""The results frame and the rerun actions it can publish."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.wire.operations.render import FrameFlags, FrameSpec, RenderRequest

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.build.results import BuildState, TestRecord

type Element = dict[str, object]


@final
class BuildScene:
    """Render live results and resolve clicks against the current result set."""

    __slots__ = ("_frame_id", "_state", "_title")
    _frame_id: str
    _state: BuildState
    _title: str

    def __new__(cls, frame_id: str, title: str, state: BuildState) -> Self:
        """Bind the scene to a fixed frame and its authoritative results."""
        self = super().__new__(cls)
        self._frame_id = frame_id
        self._title = title
        self._state = state
        return self

    @property
    def topic(self) -> str:
        """Name the connection-scoped topic published by result buttons."""
        return "build.rerun"

    def render(self, *, interactive: bool) -> RenderRequest:
        """Build a replacement scene without changing its frame identity."""
        state = self._state
        failed = state.count("failed")
        errors = state.count("error")
        summary = (
            f"{state.status.upper()}  |  {state.count('passed')} passed"
            f"  |  {failed} failed  |  {errors} errors"
            f"  |  {state.count('skipped')} skipped"
        )
        elements = [self._text("summary", summary)]
        if state.detail:
            elements.append(self._text("run-detail", state.detail))
        active = interactive and state.status != "running"
        if interactive:
            actions = [self._button("all", "Rerun All", enabled=active)]
            if state.failed_nodes:
                actions.append(self._button("failed", "Rerun Failed", enabled=active))
            elements.append(self._columns("actions", actions))
        elements.extend(
            self._row(index, record, interactive=interactive, active=active)
            for index, record in enumerate(state.records)
        )
        return RenderRequest(
            scene_id=self._frame_id,
            title=self._title,
            layout="rows",
            elements=elements,
            frame=FrameSpec(frame_id=self._frame_id, flags=FrameFlags(floating=False)),
        )

    def resolve(
        self, topic: str, payload: Mapping[str, object]
    ) -> tuple[str, ...] | None:
        """Return current local selectors, or no action for a stale or foreign click."""
        state = self._state
        if not self._is_current_click(topic, payload):
            return None
        clicked = payload.get("element_id")
        if clicked == "all":
            return ()
        if clicked == "failed" and state.failed_nodes:
            return state.failed_nodes
        for index, record in enumerate(state.records):
            if clicked == f"rerun-{index}" and record.failed:
                return (record.node_id,)
        return None

    def _is_current_click(self, topic: str, payload: Mapping[str, object]) -> bool:
        return (
            topic == self.topic
            and payload.get("kind") == "button_clicked"
            and payload.get("scene_id") == self._frame_id
            and payload.get("revision") == self._state.revision
            and self._state.status != "running"
        )

    def _button(self, element_id: str, label: str, *, enabled: bool) -> Element:
        return {
            "kind": "button",
            "id": element_id,
            "label": label,
            "disabled": not enabled,
            "publish": {
                "topic": self.topic,
                "payload": {
                    "kind": "button_clicked",
                    "scene_id": self._frame_id,
                    "revision": self._state.revision,
                    "element_id": element_id,
                },
            },
        }

    def _row(
        self, index: int, record: TestRecord, *, interactive: bool, active: bool
    ) -> Element:
        label = f"{record.status.upper()}  {record.node_id}"
        if record.detail:
            label += f"  —  {record.detail}"
        line = self._text(f"result-{index}", label)
        if interactive and record.failed:
            return self._columns(
                f"row-{index}",
                [self._button(f"rerun-{index}", "Rerun", enabled=active), line],
            )
        return line

    @staticmethod
    def _text(element_id: str, content: str) -> Element:
        return {"kind": "text", "id": element_id, "content": content}

    @staticmethod
    def _columns(element_id: str, children: list[Element]) -> Element:
        return {
            "kind": "group",
            "id": element_id,
            "layout": "columns",
            "children": children,
        }
