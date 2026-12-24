"""SPIKE: run luxd-pty with a different select timeout, without editing the source.

    SPIKE_TICK=0.0005 python tick_probe.py --socket PATH

Patches PtyServer.tick's default timeout in this process only.
"""

from __future__ import annotations

import os

from punt_lux.pty import server
from punt_lux.pty.__main__ import PtyEntryPoint

_ORIGINAL = server.PtyServer.tick
_TICK = float(os.environ["SPIKE_TICK"])


def _tick(self: server.PtyServer, timeout: float = _TICK) -> bool:
    return _ORIGINAL(self, timeout)


server.PtyServer.tick = _tick  # type: ignore[method-assign]

if __name__ == "__main__":
    PtyEntryPoint.main()
