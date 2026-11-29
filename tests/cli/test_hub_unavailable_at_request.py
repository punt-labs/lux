"""A Hub that stalls mid-request ends a display command in one clean error line."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from typer.testing import CliRunner

from punt_lux.cli.__main__ import app as cli_app
from punt_lux.client.rest_transport import HubUnavailableError
from tests.rest._fakes import DEFAULT_IDENTITY_MODEL

if TYPE_CHECKING:
    from punt_lux.wire.model.client_identity import ClientIdentity

_STALL = "luxd is not reachable on port 8430 -- timed out"


class _StalledHub:
    """An ops object whose every request raises, as a stalled loopback does."""

    def get_display_perf(self) -> object:
        raise HubUnavailableError(_STALL)

    def get_display_info(self) -> object:
        raise HubUnavailableError(_STALL)


def _run(monkeypatch: pytest.MonkeyPatch, *args: str) -> tuple[int, str, object]:
    def connect(**_kw: object) -> _StalledHub:
        return _StalledHub()

    def resolve(override: str | None = None) -> ClientIdentity:
        del override
        return DEFAULT_IDENTITY_MODEL

    monkeypatch.setattr("punt_lux.cli.display.connect_perf", connect)
    monkeypatch.setattr("punt_lux.cli.display.connect_client", connect)
    monkeypatch.setattr("punt_lux.cli._shared.CliIdentity.resolve", resolve)
    result = CliRunner().invoke(cli_app, ["display", *args])
    return result.exit_code, result.output, result.exception


@pytest.mark.parametrize("verb", ["perf", "info"])
def test_a_stalled_hub_is_one_error_line_not_a_traceback(
    monkeypatch: pytest.MonkeyPatch, verb: str
) -> None:
    code, output, exception = _run(monkeypatch, verb)

    assert code == 1
    assert _STALL in output
    assert "Traceback" not in output
    assert isinstance(exception, SystemExit)
