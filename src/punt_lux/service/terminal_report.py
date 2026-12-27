"""What a running terminal daemon holds, as its own build reports it."""

from __future__ import annotations

import asyncio
import sys
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.kernel.peer_text import PeerText

if TYPE_CHECKING:
    from pathlib import Path


@final
class TerminalReport:
    """Run the census of the daemon on one socket and relay its sentence."""

    # Longer than the census's own limits on the daemon and the Hub together.
    TIMEOUT_S: ClassVar[float] = 30.0

    _socket: Path

    def __new__(cls, socket: Path) -> Self:
        self = super().__new__(cls)
        self._socket = socket
        return self

    def sentence(self) -> str:
        """Return the census, or say plainly why there is none."""
        try:
            return asyncio.run(self._read())
        except TimeoutError:
            return (
                f"the terminal service did not answer within {self.TIMEOUT_S:.0f} "
                "seconds, so how many terminals it holds is not known"
            )
        except OSError as error:
            return self._unknown(str(error))

    async def _read(self) -> str:
        """Run the census process; its own last words explain a failure.

        Raises:
            OSError: It could not be started.
            TimeoutError: It did not finish in time, and was killed.
        """
        census = await asyncio.create_subprocess_exec(
            sys.executable,
            "-P",  # the user's directory must not shadow an installed module
            "-m",
            "punt_lux.pty.census_entry",
            str(self._socket),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(census.communicate(), self.TIMEOUT_S)
        except TimeoutError:
            census.kill()
            await census.wait()
            raise
        if census.returncode != 0:
            said = err.decode(errors="replace").strip().splitlines()
            return self._unknown(said[-1] if said else f"status {census.returncode}")
        return out.decode(errors="replace").strip()

    @staticmethod
    def _unknown(reason: str) -> str:
        said = PeerText(reason).line(200)
        return (
            "how many terminals it holds is not known "
            f"(this install cannot read them: {said})"
        )
