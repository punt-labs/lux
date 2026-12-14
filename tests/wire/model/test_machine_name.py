"""MachineName: the name a Hub gives its machine, never an address."""

from __future__ import annotations

import logging
import socket

import pytest

from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.machine_name import MachineName


@pytest.mark.parametrize(
    "name",
    [
        "1.0.0.127.in-addr.arpa",
        "1.0.0.127.IN-ADDR.ARPA.",
        "1.0.0.127.in-addr.arpa.",
        "1.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.0.ip6.arpa",
        "127.0.0.1",
        "127.0.0.1.",
        "::1",
    ],
)
def test_an_address_or_its_reverse_name_is_not_a_machine(name: str) -> None:
    assert MachineName._is_address(name)  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize("name", ["okinos", "okinos.lan", "okinos.example.com."])
def test_a_host_name_is_a_machine(name: str) -> None:
    assert not MachineName._is_address(name)  # pyright: ignore[reportPrivateUsage]


def test_a_resolvable_fqdn_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket, "getfqdn", lambda: "okinos.lan")

    assert MachineName.resolve() == "okinos.lan"


def test_an_address_falls_back_to_the_plain_name_and_logs_once(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(socket, "getfqdn", lambda: "1.0.0.127.in-addr.arpa")
    monkeypatch.setattr(socket, "gethostname", lambda: "okinos")

    with caplog.at_level(logging.INFO, logger="punt_lux.wire.model.machine_name"):
        name = MachineName.resolve()

    assert (name, len(caplog.records)) == ("okinos", 1)


def test_an_empty_fqdn_falls_back_to_the_plain_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(socket, "getfqdn", lambda: "")
    monkeypatch.setattr(socket, "gethostname", lambda: "okinos")

    assert MachineName.resolve() == "okinos"


def test_a_non_ascii_machine_name_becomes_one_the_hub_id_accepts(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(socket, "getfqdn", lambda: "127.0.0.1")
    monkeypatch.setattr(socket, "gethostname", lambda: "münchen")

    with caplog.at_level(logging.INFO, logger="punt_lux.wire.model.machine_name"):
        name = MachineName.resolve()

    assert (HubId(name, 1).hostname, len(caplog.records)) == ("xn--mnchen-3ya", 2)


def test_a_non_ascii_name_punycode_cannot_encode_falls_back_to_localhost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(socket, "getfqdn", lambda: "")
    monkeypatch.setattr(socket, "gethostname", lambda: "é" * 70)

    assert HubId(MachineName.resolve(), 1).hostname == "localhost"
