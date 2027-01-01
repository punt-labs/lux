"""A query that outlives its timeout costs its caller only, not the connection.

The Hub's real link dials a real connection thread; the Display's render side is
the slow part, which paints only when the test says so, as a covered window does.
"""

from __future__ import annotations

from threading import Event
from typing import TYPE_CHECKING
from unittest.mock import patch

import imgui_bundle
import pytest

from punt_lux.display.connection.raw_frame import RawFrame, RoomFrame
from punt_lux.display.framebuffer_capture import FramebufferCapture
from punt_lux.hub.clients import ClientRegistry
from punt_lux.wire.model.scene_presentation import ScenePresentation
from tests.display.rendered_display import RenderedDisplay
from tests.link_access import generation_of, writer_of
from tests.wire.model.display_double import Call

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from punt_lux.hub.display_link import DisplayLink
    from punt_lux.wire.model import QueryResponse

pytestmark = pytest.mark.integration

_SHORT = 0.3


class _Covered:
    """A linked Hub and a Display that paints only on :meth:`answer`."""

    def __init__(self, display: RenderedDisplay) -> None:
        self.display = display
        rooms = display.loop._tiles._layout.rooms
        self.blue, self.gold = rooms.room(1), rooms.room(2)
        self.blue.rename("Blue")
        self.gold.rename("Gold")
        self.registry = ClientRegistry()
        self.registry.asks()

    @property
    def link(self) -> DisplayLink:
        link = self.registry._client  # test seam
        assert link is not None
        return link

    def answer[T](self, call: Call[T]) -> T:
        """Paint frames until ``call`` has its answer."""
        for _ in range(300):
            if call.wait(0.01):
                break
            self.display.frame()
            self.display.swap()
        return call.result

    def ask(self, method: str, **params: object) -> QueryResponse:
        asked = Call(
            lambda: self.registry.asks().query(method, dict(params), timeout=3.0)
        )
        response = self.answer(asked)
        assert response is not None
        return response

    def give_up_on(self, method: str, **params: object) -> None:
        """Ask while the Display paints nothing, until the caller times out."""
        asked = Call(
            lambda: self.registry.asks().query(method, dict(params), timeout=_SHORT)
        )
        assert asked.wait()
        assert asked.result is None


@pytest.fixture
def covered(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Covered]:
    frame = RawFrame(4, 2, bytes(32))
    # The frame meter asks the running window whether it idles; none runs here.
    params = imgui_bundle.hello_imgui.RunnerParams()
    monkeypatch.setattr(imgui_bundle.hello_imgui, "get_runner_params", lambda: params)
    with (
        RenderedDisplay() as display,
        patch.object(FramebufferCapture, "offscreen", return_value=frame),
    ):
        monkeypatch.setenv("LUX_SOCKET", str(display.served.path))
        yield _Covered(display)


@pytest.mark.parametrize("method", ["screenshot", "get_theme"])
def test_a_query_that_times_out_leaves_the_connection_in_use(
    covered: _Covered, method: str
) -> None:
    dial = generation_of(covered.link)

    params = {"room_id": covered.blue.id} if method == "screenshot" else {}
    covered.give_up_on(method, **params)

    assert covered.registry.asks().ping(timeout=3.0) is not None
    writer_of(covered.link).send_scene(
        ScenePresentation(frame_id="after").message("after", [])
    )
    assert covered.registry.asks().await_acks(timeout=3.0)
    assert covered.ask(method, **params).error is None
    assert generation_of(covered.link) is dial


def test_a_late_answer_is_not_handed_to_the_next_query_of_its_method(
    covered: _Covered,
) -> None:
    dial = generation_of(covered.link)

    covered.give_up_on("inspect_scene", scene_id="first-asked")
    response = covered.ask("inspect_scene", scene_id="second-asked")

    assert "second-asked" in (response.error or "")
    assert generation_of(covered.link) is dial


def test_a_screenshot_works_after_one_given_up_on_with_no_frame_between(
    covered: _Covered,
) -> None:
    covered.give_up_on("screenshot", room_id=covered.blue.id)

    response = covered.ask("screenshot", room_id=covered.gold.id)
    assert response.error is None
    assert response.result["room_number"] == 2
    assert response.result["room_name"] == "Gold"
    covered.display.swap()  # a frame may always follow the one that answered


def test_late_blue_encode_cannot_answer_a_waiting_gold_request(
    covered: _Covered,
) -> None:
    dial = generation_of(covered.link)
    encoding, release = Event(), Event()
    encode = RoomFrame.payload
    painted: list[str] = []
    gold = RawFrame(4, 2, bytes((255, 215, 0, 255)) * 8)

    def delayed(frame: RoomFrame) -> dict[str, object]:
        painted.append(frame.room_name)
        if frame.room_number == 1:
            encoding.set()
            assert release.wait(3.0)
        return encode(frame)

    def paint_gold(paint: Callable[[], None]) -> RawFrame:
        paint()
        release.set()
        return gold

    with patch.object(RoomFrame, "payload", delayed):
        covered.give_up_on("screenshot", room_id=covered.blue.id)
        assert covered.registry.asks().await_acks(timeout=3.0)
        covered.display.frame()
        covered.display.swap()
        assert encoding.wait(3.0)
        # Release the late answer only after Gold has crossed the socket and
        # reached the renderer. The encoder processes both pictures in order.
        with patch.object(FramebufferCapture, "offscreen", side_effect=paint_gold):
            response = covered.ask("screenshot", room_id=covered.gold.id)

    assert painted == ["Blue", "Gold"]
    assert response.error is None
    assert response.result["room_name"] == "Gold"
    assert response.result["png"] == gold.screenshot().png
    assert generation_of(covered.link) is dial
