"""``WaitCall`` -- one ``topic_recv`` call parked on its waiter."""

from __future__ import annotations

import asyncio

import pytest

from punt_lux.hub.inbox_waiter import RecvWaiter
from punt_lux.hub.wait_call import WaitCall
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.messages.observer import ObserverMessage

_CONN = ConnectionId("wait-call-test")
_RESULT = ObserverMessage(topic="t", payload={})


async def _run_to_timeout() -> tuple[ObserverMessage | None, list[str]]:
    calls: list[str] = []
    waiter = RecvWaiter(asyncio.get_running_loop(), _CONN)

    def conclude(_: RecvWaiter) -> ObserverMessage | None:
        calls.append("conclude")
        return _RESULT

    def abandon(_: RecvWaiter) -> None:
        calls.append("abandon")

    call = WaitCall(waiter, abandon, conclude)
    return await call.run(0.01), calls


def test_a_timed_out_call_returns_what_conclude_returns() -> None:
    result, calls = asyncio.run(_run_to_timeout())

    assert result is _RESULT
    assert calls == ["conclude"]


async def _run_woken() -> ObserverMessage | None:
    waiter = RecvWaiter(asyncio.get_running_loop(), _CONN)
    call = WaitCall(waiter, lambda _: None, lambda _: _RESULT)
    asyncio.get_running_loop().call_later(0.01, waiter.end)
    return await call.run(5.0)


def test_a_woken_call_returns_before_its_timeout() -> None:
    assert asyncio.run(_run_woken()) is _RESULT


async def _run_cancelled() -> list[str]:
    calls: list[str] = []
    waiter = RecvWaiter(asyncio.get_running_loop(), _CONN)

    def conclude(_: RecvWaiter) -> ObserverMessage | None:
        calls.append("conclude")
        return None

    def abandon(_: RecvWaiter) -> None:
        calls.append("abandon")

    task = asyncio.ensure_future(WaitCall(waiter, abandon, conclude).run(5.0))
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    return calls


def test_a_cancelled_call_abandons_its_waiter_and_reraises() -> None:
    assert asyncio.run(_run_cancelled()) == ["abandon"]


async def _run_failing(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []
    waiter = RecvWaiter(asyncio.get_running_loop(), _CONN)

    async def failing_wait(*_: object, **__: object) -> None:
        raise RuntimeError("the wait itself failed")

    monkeypatch.setattr(asyncio, "wait", failing_wait)
    call = WaitCall(waiter, lambda _: calls.append("abandon"), lambda _: _RESULT)
    with pytest.raises(RuntimeError, match="the wait itself failed"):
        await call.run(5.0)
    return calls


def test_a_call_that_fails_for_any_other_reason_still_abandons_its_waiter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert asyncio.run(_run_failing(monkeypatch)) == ["abandon"]
