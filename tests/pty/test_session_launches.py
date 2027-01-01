"""Menu starts and watcher events arrive independently."""

import asyncio

from punt_lux.client.window_launch import WindowLaunch
from punt_lux.pty.session_launches import SessionLaunches


def test_an_early_announcement_waits_for_its_own_session() -> None:
    async def exercise() -> None:
        launches = SessionLaunches()
        with WindowLaunch("first").serving(), launches.starting():
            early = asyncio.create_task(launches.take("one"))
            await asyncio.sleep(0)
            assert not early.done()
            with WindowLaunch("second").serving(), launches.starting():
                launches.started("two")
            launches.started("one")
        assert (await early).headers({}) == {"X-Lux-Launch": "first"}
        assert (await launches.take("two")).headers({}) == {"X-Lux-Launch": "second"}
        assert not await launches.take("one")
        assert not WindowLaunch.current()

    asyncio.run(exercise())
