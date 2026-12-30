"""A query that outlives its timeout costs its caller only, not the connection.

The Hub's real link dials a real connection thread; the Display's render side is
the slow part, which paints only when the test says so, as a covered window does.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import patch

import imgui_bundle
import pytest

from punt_lux.display.connection.raw_frame import RawFrame
from punt_lux.hub.clients import ClientRegistry
from punt_lux.wire.model.scene_presentation import ScenePresentation
from tests.display.rendered_display import RenderedDisplay
from tests.link_access import generation_of, writer_of
from tests.wire.model.display_double import Call

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.hub.display_link import DisplayLink
    from punt_lux.wire.model import QueryResponse

pytestmark = pytest.mark.integration

_READ = "punt_lux.display.screenshot_queue.FramebufferCapture.read_frame"
_SHORT = 0.3


class _Covered:
    """A linked Hub and a Display that paints only on :meth:`answer`."""

    def __init__(self, display: RenderedDisplay) -> None:
        self.display = display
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
    with RenderedDisplay() as display, patch(_READ, return_value=frame):
        monkeypatch.setenv("LUX_SOCKET", str(display.served.path))
        yield _Covered(display)


@pytest.mark.parametrize("method", ["screenshot", "get_theme"])
def test_a_query_that_times_out_leaves_the_connection_in_use(
    covered: _Covered, method: str
) -> None:
    dial = generation_of(covered.link)

    covered.give_up_on(method)

    assert covered.registry.asks().ping(timeout=3.0) is not None
    writer_of(covered.link).send_scene(
        ScenePresentation(frame_id="after").message("after", [])
    )
    assert covered.registry.asks().await_acks(timeout=3.0)
    assert covered.ask(method).error is None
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
    covered.give_up_on("screenshot")

    assert covered.ask("screenshot").error is None
    covered.display.swap()  # a frame may always follow the one that answered
