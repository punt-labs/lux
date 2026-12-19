"""ClientQueries -- every question a client asks is answered through the handoff."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from punt_lux.display.client_queries import ClientQueries
from punt_lux.display.connection.client_generation import ClientGeneration
from punt_lux.display.window_settings import WindowSettings
from punt_lux.wire.model import (
    IntrospectRequest,
    IntrospectResponse,
    ListScenesRequest,
    ListScenesResponse,
    QueryRequest,
    QueryResponse,
)

_GEN = ClientGeneration(5)


def _queries(
    answers: dict[str, SimpleNamespace] | None = None,
) -> tuple[ClientQueries, MagicMock, MagicMock]:
    handoff, router = MagicMock(), MagicMock()

    def answer_for(method: str, _params: object) -> SimpleNamespace:
        return (answers or {})[method]

    router.handle_query.side_effect = answer_for
    queries = ClientQueries(
        handoff=handoff,
        query_router=router,
        scenes=MagicMock(),
        geometry=MagicMock(),
        settings=WindowSettings(),
        screenshot_dir=Path("/nonexistent/never-written"),
    )
    return queries, handoff, router


def _answer(result: dict[str, object] | None = None, error: str | None = None):
    return SimpleNamespace(result=result or {}, error=error)


class TestTheHandlersItRegisters:
    def test_the_router_is_told_who_answers_each_generic_query(self) -> None:
        _, _handoff, router = _queries()

        registered = {call.args[0] for call in router.register_handler.call_args_list}

        assert registered == {
            "inspect_scene",
            "get_display_info",
            "get_window_settings",
            "get_theme",
            "set_frame_state",
        }


class TestEveryAnswerLeavesByTheHandoff:
    def test_an_introspection_returns_the_elements(self) -> None:
        queries, handoff, _router = _queries(
            {"inspect_scene": _answer({"elements": [{"id": "e"}]})}
        )

        queries.answer(IntrospectRequest(scene_id="s"), _GEN)

        ((_, reply),) = [c.args for c in handoff.reply.call_args_list]
        assert isinstance(reply, IntrospectResponse)
        assert reply.elements == [{"id": "e"}]

    def test_an_introspection_that_failed_carries_the_error(self) -> None:
        queries, handoff, _router = _queries(
            {"inspect_scene": _answer(error="no such scene")}
        )

        queries.answer(IntrospectRequest(scene_id="s"), _GEN)

        ((_, reply),) = [c.args for c in handoff.reply.call_args_list]
        assert isinstance(reply, IntrospectResponse)
        assert reply.error == "no such scene"

    def test_a_scene_listing_returns_the_scenes_and_frames(self) -> None:
        queries, handoff, _router = _queries(
            {"list_scenes": _answer({"scenes": [{"id": "s"}], "frames": []})}
        )

        queries.answer(ListScenesRequest(), _GEN)

        ((_, reply),) = [c.args for c in handoff.reply.call_args_list]
        assert isinstance(reply, ListScenesResponse)
        assert reply.scenes == [{"id": "s"}]

    def test_a_scene_listing_that_failed_says_so_and_is_never_an_empty_success(
        self,
    ) -> None:
        queries, handoff, _router = _queries({"list_scenes": _answer(error="boom")})

        queries.answer(ListScenesRequest(), _GEN)

        ((_, reply),) = [c.args for c in handoff.reply.call_args_list]
        assert isinstance(reply, ListScenesResponse)
        assert reply.error == "boom"

    def test_a_generic_query_is_dispatched_by_its_method(self) -> None:
        response = QueryResponse(method="m", result={"k": 1})
        queries, handoff, router = _queries()
        router.handle_query.side_effect = None
        router.handle_query.return_value = response

        queries.answer(QueryRequest(method="m", params={"a": 1}), _GEN)

        router.handle_query.assert_called_once_with("m", {"a": 1})
        handoff.reply.assert_called_once_with(_GEN, response)


class TestTheQuestionsThatAreNotAnswered:
    def test_a_screenshot_query_waits_for_the_next_swap_not_the_router(
        self,
    ) -> None:
        queries, handoff, router = _queries()

        queries.answer(QueryRequest(method="screenshot"), _GEN)

        handoff.reply.assert_not_called()
        router.handle_query.assert_not_called()

    def test_a_second_screenshot_while_one_waits_is_refused_at_once(self) -> None:
        queries, handoff, _router = _queries()

        queries.answer(QueryRequest(method="screenshot"), _GEN)
        queries.answer(QueryRequest(method="screenshot"), _GEN)

        ((_, busy),) = [c.args for c in handoff.reply.call_args_list]
        assert isinstance(busy, QueryResponse)
        assert busy.method == "screenshot"
        assert busy.error is not None
