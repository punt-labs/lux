"""Added launchers, their refusals, the pasted table and the ``hosts`` key."""

from __future__ import annotations

from pathlib import Path

import pytest

from punt_lux.pty.launcher import Launcher
from punt_lux.pty.launcher_catalogue import LauncherCatalogue
from punt_lux.pty.launcher_file import FileReading, LauncherFile
from punt_lux.pty.session_refusal import SessionNotFoundError, SessionRejectedError
from punt_lux.wire.stream.control_fields import ControlError

ON = "allow_runtime_launchers = true\n"
HTOP = '[[launcher]]\nname = "htop"\ncommand = "htop"\n'


def listed(tmp_path: Path, text: str, host: str = "pembroke") -> LauncherCatalogue:
    path = tmp_path / "terminals.toml"
    path.write_text(text)
    return LauncherCatalogue(LauncherFile(path), host=host)


def names(catalogue: LauncherCatalogue) -> list[str]:
    return [entry.name for entry in catalogue.listing()]


@pytest.mark.parametrize(
    ("host", "offered"),
    [("pembroke", ["htop", "x"]), ("PEMBROKE", ["htop", "x"]), ("other", ["x"])],
)
def test_hosts_limits_where_an_entry_is_offered(
    tmp_path: Path, host: str, offered: list[str]
) -> None:
    catalogue = listed(
        tmp_path, f'{HTOP}hosts = ["pembroke"]\n[[launcher]]\nname = "x"\n', host
    )

    assert names(catalogue) == offered


def test_an_entry_for_another_host_does_not_start(tmp_path: Path) -> None:
    catalogue = listed(tmp_path, f'{HTOP}hosts = ["pembroke"]\n', "other")

    with pytest.raises(SessionNotFoundError):
        catalogue.resolve("htop")


@pytest.mark.parametrize(
    "launcher",
    [
        Launcher("claude", "claude"),
        Launcher('a "b" \\c', "printf '%s\\n' \"$HOME\"\ttab\nline\x7f\x01é", "~/x"),
        Launcher("logs", "tail -f log", "/var/log", ("pembroke", "other")),
    ],
    ids=["plain", "quoting", "hosts"],
)
def test_the_printed_table_loads_as_the_same_launcher(
    tmp_path: Path, launcher: Launcher
) -> None:
    path = tmp_path / "terminals.toml"
    path.write_text(launcher.to_toml())

    reading = LauncherFile(path).read(FileReading())

    assert (reading.entries, reading.problems) == ((launcher,), ())


def test_the_switch_below_a_table_says_to_move_it_up(tmp_path: Path) -> None:
    catalogue = listed(tmp_path, f"{HTOP}{ON}")

    assert "above the first [[launcher]]" in catalogue.problems[0]


def test_a_switch_that_is_not_true_or_false_is_a_problem(tmp_path: Path) -> None:
    catalogue = listed(tmp_path, 'allow_runtime_launchers = "yes"\n')

    assert catalogue.problems == ("allow_runtime_launchers must be true or false",)
    with pytest.raises(SessionRejectedError, match="must be true or false"):
        catalogue.add("x", "x")


def test_the_report_counts_the_added_names(tmp_path: Path) -> None:
    catalogue = listed(tmp_path, ON + HTOP)
    catalogue.add("claude", "claude")

    report = catalogue.report()

    assert (report.names, report.added) == (("htop", "claude"), ("claude",))


@pytest.mark.parametrize(
    ("name", "command", "refusal"),
    [
        ("htop", "other", "edit the file to change it"),
        (
            "claude",
            "other",
            "already added with a different command or directory; remove it first",
        ),
    ],
)
def test_add_of_a_taken_name_is_refused(
    tmp_path: Path, name: str, command: str, refusal: str
) -> None:
    catalogue = listed(tmp_path, ON + HTOP)
    catalogue.add("claude", "claude")

    with pytest.raises(SessionRejectedError, match=refusal):
        catalogue.add(name, command)


def test_adding_the_same_launcher_again_changes_nothing(tmp_path: Path) -> None:
    catalogue = listed(tmp_path, ON)

    catalogue.add("claude", "claude")
    catalogue.add("claude", "claude")

    assert names(catalogue) == ["claude"]


def test_add_of_an_unusable_name_is_an_invalid_request(tmp_path: Path) -> None:
    with pytest.raises(ControlError, match='"New terminal" is taken'):
        listed(tmp_path, ON).add("New terminal", "x")


@pytest.mark.parametrize("text", [ON + HTOP, HTOP])
def test_remove_of_a_file_entry_says_to_edit_the_file(
    tmp_path: Path, text: str
) -> None:
    with pytest.raises(SessionRejectedError, match="edit the file to remove it"):
        listed(tmp_path, text).remove("htop")


def test_remove_of_an_unknown_name_is_not_found(tmp_path: Path) -> None:
    with pytest.raises(SessionNotFoundError, match="no added launcher"):
        listed(tmp_path, ON).remove("x")


def test_a_broken_file_hides_added_launchers_until_it_reads(tmp_path: Path) -> None:
    catalogue = listed(tmp_path, ON)
    catalogue.add("claude", "claude")

    (tmp_path / "terminals.toml").write_text("nonsense =")
    assert names(catalogue) == []
    with pytest.raises(SessionRejectedError, match="fix it, then try again"):
        catalogue.add("x", "x")
    with pytest.raises(SessionRejectedError, match="fix it, then try again"):
        catalogue.remove("claude")

    (tmp_path / "terminals.toml").write_text(ON)
    assert names(catalogue) == ["claude"]


def test_a_name_the_file_takes_over_leaves_the_added_list(tmp_path: Path) -> None:
    catalogue = listed(tmp_path, ON)
    catalogue.add("htop", "htop -d 5")

    (tmp_path / "terminals.toml").write_text(ON + HTOP)
    assert catalogue.resolve("htop").command == "htop"
    (tmp_path / "terminals.toml").write_text(ON)

    assert names(catalogue) == []


def test_deleting_the_file_drops_added_launchers(tmp_path: Path) -> None:
    catalogue = listed(tmp_path, ON)
    catalogue.add("claude", "claude")

    (tmp_path / "terminals.toml").unlink()

    assert names(catalogue) == []


def test_one_name_for_two_hosts_is_two_entries(tmp_path: Path) -> None:
    text = (
        f'{HTOP}hosts = ["pembroke"]\n'
        '[[launcher]]\nname = "htop"\ncommand = "btop"\nhosts = ["okinos"]\n'
    )

    for host, command in (("pembroke", "htop"), ("OKINOS", "btop")):
        catalogue = listed(tmp_path, text, host)
        assert catalogue.problems == ()
        assert names(catalogue) == ["htop"]
        assert catalogue.resolve("htop").command == command


@pytest.mark.parametrize("hosts", ["", 'hosts = ["PEMBROKE"]\n'])
def test_one_name_offered_twice_by_a_host_is_a_duplicate(
    tmp_path: Path, hosts: str
) -> None:
    catalogue = listed(tmp_path, f'{HTOP}hosts = ["pembroke"]\n{HTOP}{hosts}')

    assert "used twice" in catalogue.problems[0]


def test_add_of_a_name_listed_for_another_host_says_so(tmp_path: Path) -> None:
    catalogue = listed(tmp_path, f'{ON}{HTOP}hosts = ["okinos"]\n')

    with pytest.raises(SessionRejectedError, match="for another host"):
        catalogue.add("htop", "htop")


def test_the_report_counts_what_hosts_leaves_out(tmp_path: Path) -> None:
    catalogue = listed(tmp_path, f'{HTOP}hosts = ["okinos"]\n')

    report = catalogue.report()

    assert (report.elsewhere_count, report.host) == (1, "pembroke")


def test_hidden_characters_are_written_as_escapes(tmp_path: Path) -> None:
    hidden = "a\u200b\u202e\u2800\U000e0100\x9bb"
    launcher = Launcher("x", f"echo {hidden}")
    table = launcher.to_toml()
    path = tmp_path / "terminals.toml"
    path.write_text(table)

    assert table.isascii()
    assert "\\u202e" in table and "\\U000e0100" in table
    assert LauncherFile(path).read(FileReading()).entries == (launcher,)


def test_a_misplaced_switch_is_named_by_the_add_refusal(tmp_path: Path) -> None:
    with pytest.raises(SessionRejectedError, match="move allow_runtime_launchers"):
        listed(tmp_path, f"{HTOP}{ON}").add("x", "x")


def test_remove_of_an_unknown_name_points_at_ls(tmp_path: Path) -> None:
    with pytest.raises(SessionNotFoundError, match="no added launcher is called"):
        listed(tmp_path, ON).remove("x")
