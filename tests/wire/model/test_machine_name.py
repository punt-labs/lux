"""MachineName: the machine's name as a Hub declares it, from the real ``getfqdn``."""

from __future__ import annotations

import logging
import socket
from collections.abc import Iterator

import pytest

from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.machine_name import MachineName

_LOGGER = "punt_lux.wire.model.machine_name"


@pytest.fixture(autouse=True)
def _fresh_cache() -> Iterator[None]:
    MachineName.fallback.cache_clear()
    yield
    MachineName.fallback.cache_clear()


def _host_named(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    # Only the OS hostname is faked; getfqdn is the real one, as on a user's machine.
    monkeypatch.setattr(socket, "gethostname", lambda: name)


@pytest.mark.parametrize(
    "name",
    [
        "café",
        "\U0001f600mac",
        "Jim\u2019s MacBook",
        "é" + "a" * 70,
        "a" * 64,
        "ma\x1bc",
    ],
)
def test_a_hub_can_declare_the_name_of_a_machine_that_does_not_resolve(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    _host_named(monkeypatch, name)

    declared = HubId.current().hostname

    assert declared.isascii() and declared.isprintable() and declared != ""


@pytest.mark.parametrize("name", ["é" + "a" * 70, "a" * 64, "ma\x1bc"])
def test_a_name_that_cannot_be_declared_becomes_localhost(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    _host_named(monkeypatch, name)

    assert MachineName.resolve() == "localhost"


def test_a_non_ascii_name_is_declared_as_punycode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _host_named(monkeypatch, "café")

    assert MachineName.resolve() == "xn--caf-dma"


def test_the_fallback_is_logged_once_at_warning_with_the_name_used(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    _host_named(monkeypatch, "café")

    with caplog.at_level(logging.INFO, logger=_LOGGER):
        MachineName.resolve()
        MachineName.resolve()

    assert [
        (r.levelname, r.getMessage().rsplit(" ", 1)[-1]) for r in caplog.records
    ] == [("WARNING", "'xn--caf-dma'")]


@pytest.mark.parametrize(
    "fqdn",
    ["1.0.0.127.in-addr.arpa", "127.0.0.1", "okinos.lan", "Jim's MacBook"],
)
def test_a_name_the_fqdn_gave_and_a_hub_could_always_declare_is_kept(
    monkeypatch: pytest.MonkeyPatch, fqdn: str
) -> None:
    monkeypatch.setattr(socket, "getfqdn", lambda: fqdn)

    assert MachineName.resolve() == fqdn


def test_a_lookup_that_raises_on_a_long_label_falls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse() -> str:
        raise UnicodeError("label too long")

    monkeypatch.setattr(socket, "getfqdn", refuse)
    monkeypatch.setattr(socket, "gethostname", lambda: "okinos")

    assert MachineName.resolve() == "okinos"
