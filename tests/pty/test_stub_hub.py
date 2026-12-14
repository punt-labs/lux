"""The stub Hub accepts exactly the calls the terminal menu makes on a real one."""

from __future__ import annotations

import inspect

from punt_lux.pty.menu_clients import TerminalClients
from tests.pty.stub_hub import StubHub


def test_stub_listener_takes_the_parameters_the_real_listener_takes() -> None:
    real = inspect.signature(TerminalClients.listener)
    stub = inspect.signature(StubHub.listener)
    assert list(stub.parameters) == list(real.parameters)
