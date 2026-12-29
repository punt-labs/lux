"""MachineName: the machine's name as a Hub declares it, from the real ``getfqdn``."""

from __future__ import annotations

import logging
import socket
import threading
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.machine_name import MachineName, RememberedName

_LOGGER = "punt_lux.wire.model.machine_name"


@pytest.fixture(autouse=True)
def quick_host_lookup() -> None:
    """Leave the real ``getfqdn`` in place: these tests cover the lookup."""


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
        (r.levelname, "'xn--caf-dma'" in r.getMessage()) for r in caplog.records
    ] == [("WARNING", True)]


@pytest.mark.parametrize(
    "fqdn",
    ["127.0.0.1", "okinos.lan", "Jim's MacBook", "in-addr.arpa.example"],
)
def test_a_name_the_fqdn_gave_and_a_hub_could_always_declare_is_kept(
    monkeypatch: pytest.MonkeyPatch, fqdn: str
) -> None:
    monkeypatch.setattr(socket, "getfqdn", lambda: fqdn)

    assert MachineName.resolve() == fqdn


@pytest.mark.parametrize(
    "fqdn",
    ["1.0.0.127.in-addr.arpa", "1.0.0.127.IN-ADDR.ARPA.", f"1.{'0.' * 31}ip6.arpa"],
)
def test_an_address_written_backwards_is_not_the_machines_name(
    monkeypatch: pytest.MonkeyPatch, fqdn: str
) -> None:
    monkeypatch.setattr(socket, "getfqdn", lambda: fqdn)
    _host_named(monkeypatch, "okinos")

    assert MachineName.resolve() == "okinos"


def test_a_lookup_that_raises_on_a_long_label_falls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse() -> str:
        raise UnicodeError("label too long")

    monkeypatch.setattr(socket, "getfqdn", refuse)
    monkeypatch.setattr(socket, "gethostname", lambda: "okinos")

    assert MachineName.resolve() == "okinos"


def test_a_lookup_that_raised_is_logged_as_raised_not_as_empty(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def refuse() -> str:
        raise UnicodeError("label too long")

    monkeypatch.setattr(socket, "getfqdn", refuse)
    monkeypatch.setattr(socket, "gethostname", lambda: "okinos")

    with caplog.at_level(logging.WARNING, logger=_LOGGER):
        MachineName.resolve()

    (record,) = caplog.records
    assert ("label too long" in record.getMessage(), "''" in record.getMessage()) == (
        True,
        False,
    )


def test_a_failed_punycode_is_named_in_the_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    _host_named(monkeypatch, "é" + "a" * 70)

    with caplog.at_level(logging.WARNING, logger=_LOGGER):
        MachineName.resolve()

    assert "punycode" in caplog.records[-1].getMessage()


def test_two_threads_asking_at_once_share_one_lookup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[None] = []
    entered, release = threading.Event(), threading.Event()

    def slow_fqdn() -> str:
        calls.append(None)
        entered.set()
        release.wait(5.0)
        return "okinos.example"

    monkeypatch.setattr(socket, "getfqdn", slow_fqdn)
    names: list[str] = []
    first, second = (
        threading.Thread(target=lambda: names.append(MachineName.held()))
        for _ in range(2)
    )
    first.start()
    assert entered.wait(5.0)
    second.start()
    second.join(0.1)  # time enough to start a second lookup if nothing stops it
    release.set()
    first.join(5.0)
    second.join(5.0)

    assert (len(calls), names) == (1, ["okinos.example"] * 2)


def test_a_process_looks_its_name_up_once(monkeypatch: pytest.MonkeyPatch) -> None:
    answers = iter(["first.example", "second.example"])
    monkeypatch.setattr(socket, "getfqdn", lambda: next(answers))

    assert [HubId.current().hostname for _ in range(2)] == ["first.example"] * 2


def test_a_lookup_that_failed_is_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail() -> str:
        raise OSError("no hostname")

    monkeypatch.setattr(socket, "getfqdn", fail)
    with pytest.raises(OSError, match="no hostname"):
        MachineName.held()
    monkeypatch.setattr(socket, "getfqdn", lambda: "okinos.example")

    assert MachineName.held() == "okinos.example"


class TestRememberedName:
    """The name a Hub keeps on disk for the next one to start."""

    @pytest.fixture
    def path(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        _host_named(monkeypatch, "okinos")
        return tmp_path / "machine-name"

    @staticmethod
    def _lookup_gives(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
        monkeypatch.setattr(socket, "getfqdn", lambda: name)

    def _previous_run(
        self, monkeypatch: pytest.MonkeyPatch, path: Path, found: str
    ) -> None:
        self._lookup_gives(monkeypatch, found)
        MachineName.learn(RememberedName(path), "")
        MachineName.forget()

    def test_what_one_start_found_is_held_by_the_next_with_no_lookup(
        self, monkeypatch: pytest.MonkeyPatch, path: Path
    ) -> None:
        self._previous_run(monkeypatch, path, "okinos.example")
        monkeypatch.setattr(socket, "getfqdn", MagicMock(side_effect=AssertionError))

        assert MachineName.recall(RememberedName(path)) == "okinos.example"
        assert MachineName.held() == "okinos.example"
        assert path.stat().st_mode & 0o777 == 0o600

    def test_a_new_answer_is_for_the_next_start_only(
        self, monkeypatch: pytest.MonkeyPatch, path: Path
    ) -> None:
        self._previous_run(monkeypatch, path, "okinos.example")
        recalled = MachineName.recall(RememberedName(path))
        self._lookup_gives(monkeypatch, "okinos.moved.example")

        MachineName.learn(RememberedName(path), recalled)

        assert MachineName.held() == "okinos.example"
        assert RememberedName(path).read("okinos") == "okinos.moved.example"

    def test_a_renamed_machine_ignores_the_remembered_name(
        self, monkeypatch: pytest.MonkeyPatch, path: Path
    ) -> None:
        self._previous_run(monkeypatch, path, "okinos.example")
        _host_named(monkeypatch, "pembroke")

        assert MachineName.recall(RememberedName(path)) == ""

    def test_a_failed_lookup_does_not_replace_a_full_name(
        self, monkeypatch: pytest.MonkeyPatch, path: Path
    ) -> None:
        self._previous_run(monkeypatch, path, "okinos.example")
        recalled = MachineName.recall(RememberedName(path))
        self._lookup_gives(monkeypatch, "okinos")  # what getfqdn gives without DNS

        MachineName.learn(RememberedName(path), recalled)

        assert RememberedName(path).read("okinos") == "okinos.example"

    @pytest.mark.parametrize(
        ("found", "said"),
        [
            ("okinos.moved.example", ["next start"]),
            ("okinos", ["keeping", "delete"]),
            ("okinos.example", []),
        ],
        ids=["another-full-name", "plain", "agreement"],
    )
    def test_a_lookup_that_disagrees_with_the_held_name_says_what_follows(
        self,
        monkeypatch: pytest.MonkeyPatch,
        path: Path,
        caplog: pytest.LogCaptureFixture,
        found: str,
        said: list[str],
    ) -> None:
        self._previous_run(monkeypatch, path, "okinos.example")
        recalled = MachineName.recall(RememberedName(path))
        self._lookup_gives(monkeypatch, found)

        with caplog.at_level(logging.INFO, logger=_LOGGER):
            MachineName.learn(RememberedName(path), recalled)

        lines = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
        assert len(lines) == bool(said)
        for line in lines:
            assert all(word in line for word in [*said, "okinos.example", found])

    @pytest.mark.parametrize(
        "content",
        [b"", b"okinos\n", b"\xff\xfe", b"okinos\nbad\x1bname\n"],
        ids=["empty", "one-line", "not-utf-8", "undeclarable"],
    )
    def test_a_bad_file_is_ignored_with_one_line(
        self, path: Path, caplog: pytest.LogCaptureFixture, content: bytes
    ) -> None:
        path.write_bytes(content)

        assert MachineName.recall(RememberedName(path)) == ""
        (record,) = caplog.records
        line = record.getMessage()
        # The file's path is named; its content never reaches the log.
        assert str(path) in line
        assert "bad" not in line.replace(str(path), "")

    def test_a_backwards_address_saved_earlier_is_replaced_at_the_next_start(
        self, monkeypatch: pytest.MonkeyPatch, path: Path
    ) -> None:
        path.write_text("okinos\n1.0.0.127.in-addr.arpa\n", encoding="utf-8")
        self._lookup_gives(monkeypatch, "1.0.0.127.in-addr.arpa")
        memory = RememberedName(path)

        MachineName.learn(memory, MachineName.recall(memory))

        assert MachineName.held() == "okinos"
        assert memory.read("okinos") == "okinos"

    def test_no_file_is_nothing_remembered_and_not_worth_a_line(
        self, path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        assert MachineName.recall(RememberedName(path)) == ""
        assert caplog.records == []

    def test_a_failed_write_is_logged_and_the_name_still_held(
        self,
        monkeypatch: pytest.MonkeyPatch,
        path: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        self._lookup_gives(monkeypatch, "okinos.example")

        MachineName.learn(RememberedName(path / "no-such-directory" / "name"), "")

        assert MachineName.held() == "okinos.example"
        assert "could not remember" in caplog.text
