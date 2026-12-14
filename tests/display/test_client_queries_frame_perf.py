"""ClientQueries answers the ``frame_perf`` query from the meter's readout."""

from __future__ import annotations

from unittest.mock import Mock

from punt_lux.display.client_queries import ClientQueries
from punt_lux.display.query_dispatcher import QueryRouter
from punt_lux.display.replica import SceneReplica
from punt_lux.display.replica.popup_ledger import PopupLedger


def test_the_registered_readout_answers_frame_perf() -> None:
    router = QueryRouter(
        SceneReplica(popups=PopupLedger(), on_scene_replaced=lambda _i: None)
    )
    queries = ClientQueries(
        sender=Mock(),
        query_router=router,
        scenes=Mock(),
        geometry=Mock(),
        settings=Mock(),
        screenshot_dir=Mock(),
    )

    queries.serve_frame_perf(lambda: {"frames": 7})
    resp = router.handle_query("frame_perf", {})

    assert resp.error is None
    assert resp.result == {"frames": 7}
