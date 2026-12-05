"""The terminal service stays registered while its connection lives."""

from __future__ import annotations

import asyncio
import logging
from unittest.mock import AsyncMock, Mock, patch

import pytest

from punt_lux.pty.service_registration import RegistrationLoop, ServiceRegistration
from punt_lux.wire.operations import OpError

SLEEP = "punt_lux.pty.service_registration.asyncio.sleep"
REAL_SLEEP = asyncio.sleep  # patching SLEEP replaces asyncio.sleep itself


async def _yield(_delay: float) -> None:
    """Stand in for a back-off sleep that still hands control to other tasks."""
    await REAL_SLEEP(0)


def refusal(code: str = "rejected", *, retryable: bool = True) -> OpError:
    return OpError(
        code=code,  # type: ignore[arg-type]
        reason="another connection serves it",
        retryable=retryable,
    )


def run(register: AsyncMock, service: str = "terminal") -> ServiceRegistration:
    registration = ServiceRegistration(service)

    async def scenario() -> None:
        registration.start(register)
        await registration.settled()

    asyncio.run(scenario())
    return registration


def test_a_held_service_is_retried_until_it_is_accepted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    register = AsyncMock(side_effect=[refusal()] * 3 + [Mock()])
    with (
        patch(SLEEP, new=AsyncMock()),
        caplog.at_level(logging.INFO, logger="punt_lux.pty.service_registration"),
    ):
        run(register)
    assert register.await_count == 4
    assert caplog.text.count("retrying") == 1  # logged at the first refusal only
    assert "registered after 4 attempts" in caplog.text


def test_the_registration_names_the_service_it_was_given() -> None:
    register = AsyncMock(return_value=Mock())
    with patch(SLEEP, new=AsyncMock()):
        run(register, "album")
    register.assert_awaited_once_with("album")


def test_a_service_held_for_longer_than_any_fixed_budget_is_still_retried() -> None:
    register = AsyncMock(side_effect=[refusal()] * 40 + [Mock()])
    with patch(SLEEP, new=AsyncMock()):
        run(register)
    assert register.await_count == 41


def test_the_retry_delay_doubles_to_a_cap() -> None:
    register = AsyncMock(side_effect=[refusal()] * 9 + [Mock()])
    with patch(SLEEP, new=AsyncMock()) as sleep:
        run(register)
    assert [c.args[0] for c in sleep.await_args_list] == [
        0.5,
        1.0,
        2.0,
        4.0,
        8.0,
        16.0,
        30.0,
        30.0,
        30.0,
    ]


def test_a_refusal_that_persists_is_logged_again_at_the_cap_with_the_count(
    caplog: pytest.LogCaptureFixture,
) -> None:
    register = AsyncMock(side_effect=[refusal()] * 25 + [Mock()])
    with (
        patch(SLEEP, new=AsyncMock()),
        caplog.at_level(logging.WARNING, logger="punt_lux.pty.service_registration"),
    ):
        run(register)
    counts = [r.args[1] for r in caplog.records]  # type: ignore[index]
    assert counts == [1, 6, 10, 20]


@pytest.mark.parametrize("code", ["push_required", "identification_required"])
def test_a_refusal_that_can_never_pass_is_reported_once_with_its_code(
    code: str, caplog: pytest.LogCaptureFixture
) -> None:
    register = AsyncMock(return_value=refusal(code, retryable=False))
    with (
        patch(SLEEP, new=AsyncMock()),
        caplog.at_level(logging.ERROR, logger="punt_lux.pty.service_registration"),
    ):
        run(register)
    assert register.await_count == 1
    assert code in caplog.text


def test_a_hub_that_cannot_be_reached_is_retried_like_a_held_key(
    caplog: pytest.LogCaptureFixture,
) -> None:
    register = AsyncMock(side_effect=[OSError("refused"), OSError("refused"), Mock()])
    with (
        patch(SLEEP, new=AsyncMock()),
        caplog.at_level(logging.INFO, logger="punt_lux.pty.service_registration"),
    ):
        run(register)
    assert register.await_count == 3
    assert "could not be reached" in caplog.text


def test_the_hubs_reason_is_logged_as_one_bounded_escaped_line(
    caplog: pytest.LogCaptureFixture,
) -> None:
    hostile = OpError(
        code="rejected", reason="bad\nforged line‮" + "y" * 4000, retryable=False
    )
    with (
        patch(SLEEP, new=AsyncMock()),
        caplog.at_level(logging.ERROR, logger="punt_lux.pty.service_registration"),
    ):
        run(AsyncMock(return_value=hostile))
    (record,) = caplog.records
    assert "\n" not in record.getMessage()
    assert "‮" not in record.getMessage()
    assert len(record.getMessage()) < 600


def test_cancelling_ends_the_attempt() -> None:
    registration = ServiceRegistration("terminal")
    register = AsyncMock(return_value=refusal())

    async def scenario() -> bool:
        registration.start(register)
        await asyncio.sleep(0)
        registration.cancel()
        await registration.settled()
        task = registration._task
        assert task is not None
        return task.cancelled()

    with patch(SLEEP, new=AsyncMock(side_effect=_yield)):
        assert asyncio.run(scenario())


def test_starting_again_replaces_the_earlier_attempt() -> None:
    registration = ServiceRegistration("terminal")

    async def scenario() -> tuple[bool, bool]:
        registration.start(AsyncMock(return_value=refusal()))
        first = registration._task
        await asyncio.sleep(0)
        registration.start(AsyncMock(return_value=Mock()))
        await registration.settled()
        assert first is not None
        await asyncio.gather(first, return_exceptions=True)
        return first.cancelled(), registration._task is not first

    with patch(SLEEP, new=AsyncMock(side_effect=_yield)):
        assert asyncio.run(scenario()) == (True, True)


def test_a_failure_that_is_not_a_transport_error_ends_the_attempt_and_logs_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Only a transport failure is worth retrying; anything else is a bug."""
    register = AsyncMock(side_effect=ValueError("bug"))
    with (
        patch(SLEEP, new=AsyncMock()),
        caplog.at_level(logging.ERROR, logger="punt_lux.pty.service_registration"),
    ):
        run(register)
    assert register.await_count == 1
    stopped = [r for r in caplog.records if "stopped" in r.getMessage()]
    assert len(stopped) == 1
    assert stopped[0].exc_info is not None


def test_the_interval_logged_at_the_cap_is_the_wait_that_follows(
    caplog: pytest.LogCaptureFixture,
) -> None:
    register = AsyncMock(side_effect=[refusal()] * 6 + [Mock()])
    with (
        patch(SLEEP, new=AsyncMock()),
        caplog.at_level(logging.WARNING, logger="punt_lux.pty.service_registration"),
    ):
        run(register)
    cap_record = caplog.records[-1]
    assert cap_record.args[1] == 6  # type: ignore[index]
    assert cap_record.args[2] == 30  # type: ignore[index]


def test_the_loop_runs_to_a_decision_on_its_own() -> None:
    """The retry loop needs no task: it returns once the Hub accepts."""
    register = AsyncMock(side_effect=[refusal(), Mock()])
    with patch(SLEEP, new=AsyncMock()):
        asyncio.run(RegistrationLoop("album").run(register))
    assert [c.args[0] for c in register.await_args_list] == ["album", "album"]


def test_an_unreachable_hub_log_keeps_the_error_text_that_names_the_address(
    caplog: pytest.LogCaptureFixture,
) -> None:
    register = AsyncMock(
        side_effect=[OSError(111, "Connection refused: 127.0.0.1:8430"), Mock()]
    )
    with (
        patch(SLEEP, new=AsyncMock()),
        caplog.at_level(logging.WARNING, logger="punt_lux.pty.service_registration"),
    ):
        run(register)
    assert "127.0.0.1:8430" in caplog.text
