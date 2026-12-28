"""The game skill's board, shown to the real Hub and played by clicks.

The JSON blocks in ``plugin/skills/scene-three-in-a-row/SKILL.md`` are what an
agent copies, so these tests send them through the Hub's own validation and read
the events an agent would receive.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, Self, cast, final

import pytest
from fastmcp.exceptions import ToolError
from imgui_bundle import imgui

from punt_lux.display.interface_face import InterfaceFace
from punt_lux.display.point_size import PointSize
from punt_lux.hub import hub, hub_display, hub_lifecycle
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.hub.inbox import bind_inbox, drop_session, ensure_writer, inbox_depth_for
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.display_port import DisplayPort
from punt_lux.operations.ports import HubPorts
from punt_lux.operations.pubsub import PubSubOperations
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.tools import write_tools
from punt_lux.tools.server import bind_session
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements import DrawElement
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.messages.remote_invocation import (
    RemoteEventHandlerInvocation,
)
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations import OpError, RenderRequest
from punt_lux.wire.operations.pubsub import BusEvent, Received
from punt_lux.wire.operations.recv_wait import RecvWait
from punt_lux.wire.operations.scene_results import SceneShown

_NAME = "scene-three-in-a-row"
_SKILL = Path(__file__).parents[2] / "plugin" / "skills" / _NAME / "SKILL.md"
_TOPIC = "three.0a1b2c3d"
_SCENE = "three-in-a-row"
_UPDATE_LIMIT = 160


def _source(skill: str, heading: str) -> str:
    """Return the first JSON block under ``heading``, placeholders filled in."""
    section = re.split(rf"\n###? {heading}\n", skill, maxsplit=1)[1]
    found = re.search(r"```json\n(.*?)```", section, re.DOTALL)
    assert found, heading
    return found.group(1).replace("<random>", "0a1b2c3d").replace("<name>", "Claude")


def _block(skill: str, heading: str) -> dict[str, object]:
    return cast("dict[str, object]", json.loads(_source(skill, heading)))


def _score_command(skill: str) -> dict[str, object]:
    """Return the opening board's one score text command."""
    elements = cast("list[dict[str, Any]]", _block(skill, "Open the board")["elements"])
    header = cast("list[dict[str, Any]]", elements[0]["children"])
    score = next(e for e in header if e["id"] == "score")
    return cast("dict[str, object]", score["commands"][0])


@final
class _Marker:
    def mark_dirty(self, scene_id: object) -> None:
        """Ignore scene marks."""

    def mark_menus(self) -> None:
        """Ignore menu marks."""


@final
class _Game:
    """One agent session holding the skill's board on the process Hub."""

    _scope: Scope
    _scenes: SceneOperations
    _bus: PubSubOperations
    __slots__ = ("_bus", "_scenes", "_scope")

    def __new__(cls, scope: Scope) -> Self:
        self = super().__new__(cls)
        self._scope = scope
        ensure_writer(scope.connection_id, scope.client_host)
        ports = HubPorts(
            element_factory=hub_element_factory,
            ensure_writer=ensure_writer,
            bind_inbox=bind_inbox,
            inbox_depth=inbox_depth_for,
            display_port=cast("DisplayPort", object()),
        )
        self._bus = PubSubOperations(hub, hub_lifecycle, ports)
        self._scenes = SceneOperations(
            SceneOperationsDeps(hub_display, _Marker(), hub_element_factory, hub)
        )
        return self

    def open(self, call: dict[str, object]) -> None:
        self._bus.subscribe(_TOPIC, scope=self._scope)
        request = RenderRequest.parse(
            {
                "scene_id": call["scene_id"],
                "title": call["title"],
                "elements": call["elements"],
                "frame": {
                    "flags": call["frame_flags"],
                    "lifetime": call["frame_lifetime"],
                    "end_action": call["frame_end_action"],
                },
            }
        )
        assert not isinstance(request, OpError), request
        shown = self._scenes.render(request, scope=self._scope)
        assert isinstance(shown, SceneShown), shown

    def close(self) -> None:
        """Take the board off the process Hub, which later tests share."""
        cleared = self._scenes.clear(scope=self._scope)
        assert not isinstance(cleared, OpError), cleared

    def update(self, call: dict[str, object]) -> None:
        """Send the call through the ``scene_update`` tool, as this session."""
        patches = cast("list[dict[str, Any]]", call["patches"])
        binding = bind_session(str(self._scope.connection_id), UNOBSERVED)
        try:
            write_tools.update(_SCENE, patches)
        finally:
            binding.release()

    def element(self, element_id: str) -> DrawElement:
        element = hub_display.resolve(self._scene(), ElementId(element_id))
        assert isinstance(element, DrawElement)
        return element

    @property
    def board(self) -> DrawElement:
        return self.element("board")

    def open_squares(self) -> list[str]:
        """Return the squares that take a click now."""
        return [region.id for region in self.board.open_regions]

    def marks(self) -> dict[str, str]:
        """Return the mark the board paints on each square that has one."""
        props = self.board.to_dict()
        marked = dict(cast("dict[str, str]", props.get("marked", {})))
        if (picked := props.get("picked")) is not None:
            marked[str(picked)] = str(props["pick_mark"])
        return marked

    def click(self, square: str, wire_value: str | None = None) -> None:
        """Deliver what the Display sends for a click on the square."""
        HubInteractionDispatch.dispatch(
            RemoteEventHandlerInvocation(
                element_id="board",
                action="click",
                event_kind="region_selected",
                scene_id=str(self._scene()),
                value=wire_value or self.board.selection_value(square),
            )
        )

    def press_new_game(self) -> None:
        HubInteractionDispatch.dispatch(
            RemoteEventHandlerInvocation(
                element_id="new",
                action="click",
                event_kind="button_clicked",
                scene_id=str(self._scene()),
            )
        )

    def press_close(self) -> None:
        """Do what the window's close button does."""
        frames, frame = hub_display.frames, str(self._scene())
        frames.end_frame(frame, self._scene(), frames.generation_of(frame))

    def receive(self) -> BusEvent | None:
        result = asyncio.run(self._bus.receive(scope=self._scope, wait=RecvWait(0.0)))
        assert isinstance(result, Received), result
        return result.event

    def _scene(self) -> SceneId:
        return SceneId(
            ConnectionScopedId.compose(self._scope.connection_id, str(_SCENE))
        )


@pytest.fixture(scope="module")
def skill() -> str:
    return _SKILL.read_text(encoding="utf-8")


@pytest.fixture
def game(skill: str) -> Iterator[_Game]:
    connection = ConnectionId("anchor-three-in-a-row")
    playing = _Game(Scope.in_process(connection))
    playing.open(_block(skill, "Open the board"))
    yield playing
    playing.close()
    hub.on_disconnect(connection)
    drop_session(connection)


def test_a_click_shows_the_x_at_once_and_reaches_the_agent(game: _Game) -> None:
    assert game.open_squares() == [str(n) for n in range(9)]

    game.click("4")

    assert game.marks() == {"4": "x"}
    event = game.receive()
    assert event is not None
    assert event.topic == _TOPIC
    assert event.payload["element_id"] == "board"
    assert event.payload["value"] == "4"


def test_a_second_click_waits_for_the_agents_move(game: _Game) -> None:
    early = game.board.selection_value("8")
    game.click("4")
    game.receive()

    assert game.open_squares() == []
    game.click("8", early)

    assert game.marks() == {"4": "x"}
    assert game.receive() is None


def test_a_reply_names_every_taken_square_and_reopens_the_board(
    game: _Game, skill: str
) -> None:
    game.click("4")
    game.receive()

    game.update(_block(skill, "Play a turn"))

    assert game.marks() == {"4": "x", "0": "o"}
    assert game.open_squares() == [str(n) for n in (1, 2, 3, 5, 6, 7, 8)]


def test_a_turn_is_short_enough_to_write_quickly(skill: str) -> None:
    turn = json.dumps(_block(skill, "Play a turn"), separators=(",", ":"))

    assert len(turn) < _UPDATE_LIMIT


def test_a_finished_game_is_lit_scored_and_takes_no_more_marks(
    game: _Game, skill: str
) -> None:
    finish = _block(skill, "When the game ends")

    game.update(finish)

    marks = game.marks()
    assert [square for square, mark in marks.items() if mark == "X"] == ["2", "4", "6"]
    assert _score_command(skill)["text"] == "0   :   0"
    assert game.element("score").commands[0].to_dict() == {
        **_score_command(skill),
        "text": "1   :   0",
    }
    game.click("8")
    assert game.marks() == marks


def test_new_game_empties_the_board_and_marks_clicks_again(
    game: _Game, skill: str
) -> None:
    game.update(_block(skill, "When the game ends"))

    game.update(_block(skill, "New game"))

    assert game.marks() == {}
    assert game.open_squares() == [str(n) for n in range(9)]
    game.click("8")
    assert game.marks() == {"8": "x"}


def test_every_mark_fits_a_square_and_a_win_only_adds_a_glow(
    game: _Game, skill: str
) -> None:
    elements = cast("list[dict[str, Any]]", _block(skill, "Open the board")["elements"])
    marks = next(e for e in elements if e["id"] == "board")["marks"]

    assert set(marks) == {"x", "o", "X", "O"}
    assert marks["X"][1:] == marks["x"]
    assert marks["O"][1:] == marks["o"]
    assert marks["X"][0] == marks["O"][0]
    for region in game.board.regions:
        low, high = region.to_dict()["min"], region.to_dict()["max"]
        assert isinstance(low, list)
        assert isinstance(high, list)
        assert [b - a for a, b in zip(low, high, strict=True)] == [132, 132]


def test_the_new_game_button_publishes_to_the_games_topic(game: _Game) -> None:
    game.press_new_game()

    event = game.receive()
    assert event is not None
    assert event.topic == _TOPIC
    assert event.payload["element_id"] == "new"


def test_closing_the_board_tells_the_agent_what_the_skill_quotes(
    game: _Game, skill: str
) -> None:
    game.press_close()

    event = game.receive()
    assert event is not None
    assert event.topic == "lux.frame"
    assert event.payload["event"] == "closed"
    assert event.payload["frame_id"] == _SCENE
    quoted = f'event:lux.frame:{{"event": "closed", "frame_id": "{_SCENE}", ...}}'
    closed = " ".join(skill.split("\n## Closed board", 1)[1].split())
    assert f"`{quoted}`" in closed
    with pytest.raises(ToolError) as refused:
        game.update(_block(skill, "Play a turn"))
    assert f"`{refused.value}`" in closed


def test_the_skill_says_how_to_wait_and_how_the_game_ends(skill: str) -> None:
    assert f"name: {_NAME}\n" in skill
    prose = " ".join(skill.split())
    closed = prose.split("## Closed board", 1)[1]
    assert skill.count("topic_recv(timeout_seconds=15)") == 1
    assert "timeout_seconds=60" not in skill
    assert "up to four in a row, and end your turn after the fourth `none`" in prose
    assert "An event you ignore does not use up a call" in prose
    assert "reaches you only between calls" in prose
    assert "Wait only after a `scene_show` or `scene_update` that succeeded" in prose
    assert "never wait on a closed board" in prose.split("## Waiting", 1)[1]
    assert "Tell the user in one line that the game is over" in closed
    assert "end your turn; never wait on a closed board" in closed
    assert "never show it again" in closed
    assert closed.count("then [wait](#waiting)") == 1
    assert closed.count("topic_unsubscribe(") == 2
    assert "`topic_recv()` without `timeout_seconds`, which never waits" in skill
    assert "answer it straight away" in skill
    assert "say your move" in skill
    assert "mcp__lux__scene_update" in skill


@pytest.fixture
def text_width() -> Iterator[Callable[[str], float]]:
    """Measure text in the Display's face, in canvas units.

    Text and canvas are scaled together, so the answer holds at any text size.
    """
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(800.0, 600.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    face = InterfaceFace.named("inter").files.regular
    font = io.fonts.add_font_from_file_ttf(str(face.path), PointSize.INTERFACE.pixels)

    def measure(text: str) -> float:
        imgui.new_frame()
        imgui.push_font(font, PointSize.INTERFACE.pixels)
        width = imgui.calc_text_size(text).x
        imgui.pop_font()
        imgui.render()
        return width

    yield measure
    imgui.destroy_context()


def _span(
    command: dict[str, Any], text_width: Callable[[str], float]
) -> tuple[float, float]:
    """Return the leftmost and rightmost canvas x a header command paints."""
    match command["cmd"]:
        case "text":
            left = command["pos"][0]
            return left, left + text_width(command["text"])
        case "circle":
            reach = command["radius"] + command["thickness"] / 2
            return command["center"][0] - reach, command["center"][0] + reach
        case _:
            ends = sorted((command["p1"][0], command["p2"][0]))
            return ends[0], ends[1]


@pytest.mark.parametrize("name", ["you", "score", "them"])
def test_each_header_drawing_is_centred_over_its_squares(
    skill: str, text_width: Callable[[str], float], name: str
) -> None:
    elements = cast("list[dict[str, Any]]", _block(skill, "Open the board")["elements"])
    drawing = next(e for e in elements[0]["children"] if e["id"] == name)
    spans = [_span(command, text_width) for command in drawing["commands"]]

    left, right = min(a for a, _ in spans), max(b for _, b in spans)

    assert (left + right) / 2 == pytest.approx(drawing["width"] / 2, abs=1.5)
    assert left >= 0
    assert right <= drawing["width"]
