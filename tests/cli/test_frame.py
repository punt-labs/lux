"""CLI-adapter tests for ``lux frame`` -- the remove and end verbs."""

from __future__ import annotations

from unittest.mock import patch

from typer.testing import CliRunner

from punt_lux.cli.__main__ import app
from punt_lux.wire.operations import Ok, OpError
from punt_lux.wire.operations.common import DISPLAY_NOT_RUNNING
from punt_lux.wire.operations.frame_end import FrameEndResult

runner = CliRunner()


class _FrameClient:
    """Fake sync-ops FrameOps client -- one preset outcome for remove."""

    def __init__(self, remove_result: Ok | OpError | None = None) -> None:
        self._remove_result = remove_result
        self.calls: list[tuple[str, str]] = []

    @property
    def sync(self) -> _FrameClient:
        return self

    def remove_frame(self, frame_id: str, *, scope: object) -> Ok | OpError:
        del scope  # the fake asserts routing by call args, not the scope value
        self.calls.append(("remove_frame", frame_id))
        assert self._remove_result is not None
        return self._remove_result


class TestFrameRemove:
    def test_remove_tears_down_a_frame(self) -> None:
        client = _FrameClient(remove_result=Ok())
        with patch(
            "punt_lux.client.facade.LuxClient.for_identity", return_value=client
        ):
            result = runner.invoke(app, ["frame", "remove", "f1"])
        assert result.exit_code == 0
        assert client.calls == [("remove_frame", "f1")]

    def test_remove_maps_display_unavailable_to_exit_1(self) -> None:
        client = _FrameClient(
            remove_result=OpError(
                code="display_unavailable", reason=DISPLAY_NOT_RUNNING
            ),
        )
        with patch(
            "punt_lux.client.facade.LuxClient.for_identity", return_value=client
        ):
            result = runner.invoke(app, ["frame", "remove", "f1"])
        assert result.exit_code == 1


class _EndClient:
    """Fake sync-ops client whose ``end_frame`` returns one preset outcome."""

    def __init__(self, end_result: FrameEndResult | OpError) -> None:
        self._end_result = end_result
        self.calls: list[str] = []

    @property
    def sync(self) -> _EndClient:
        return self

    def end_frame(self, frame_id: str, *, scope: object) -> FrameEndResult | OpError:
        del scope
        self.calls.append(frame_id)
        return self._end_result


class TestFrameEnd:
    def test_end_runs_the_frames_end_action(self) -> None:
        client = _EndClient(FrameEndResult(frame_id="f1", outcome="removed"))
        with patch(
            "punt_lux.client.facade.LuxClient.for_identity", return_value=client
        ):
            result = runner.invoke(app, ["frame", "end", "f1"])
        assert (result.exit_code, client.calls) == (0, ["f1"])

    def test_end_of_an_end_action_none_frame_exits_1(self) -> None:
        client = _EndClient(OpError(code="rejected", reason="not endable"))
        with patch(
            "punt_lux.client.facade.LuxClient.for_identity", return_value=client
        ):
            result = runner.invoke(app, ["frame", "end", "f1"])
        assert result.exit_code == 1
