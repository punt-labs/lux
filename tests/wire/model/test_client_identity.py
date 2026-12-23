"""ClientIdentity — what a client declares itself to be.

ClientIdentity validates what a client declares (a real kind, a name, an absolute
repo when present) and round-trips through its wire dict. The session record that
holds an identity across its lease is :class:`ClientSession`, tested separately.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.identity_headers import ClientHeaders
from tests.headered_peer import HeaderedPeer


def test_full_identity_round_trips_through_its_wire_dict() -> None:
    identity = ClientIdentity(
        kind="mcp-session", name="claude", repo="/w/lux", agent="claude"
    )
    assert ClientIdentity.model_validate(identity.model_dump()) == identity


def test_headless_identity_has_no_repo_or_agent() -> None:
    identity = ClientIdentity(kind="cli", name="lux-cli")
    assert identity.repo is None
    assert identity.agent is None


def test_connection_id_is_stable_across_equivalent_identities() -> None:
    """Two constructions of the same declared fields resolve to one connection."""
    first = ClientIdentity(kind="cli", name="lux-cli", repo="/w/lux")
    second = ClientIdentity(kind="cli", name="lux-cli", repo="/w/lux")
    assert first.connection_id == second.connection_id


def test_connection_id_differs_across_distinct_identities() -> None:
    a = ClientIdentity(kind="cli", name="lux-cli", repo="/w/lux")
    b = ClientIdentity(kind="cli", name="lux-cli", repo="/w/vox")
    assert a.connection_id != b.connection_id


def test_a_client_is_named_for_the_repository_it_works_in() -> None:
    """The menu calls a client after where it works, not what it declared."""
    identity = ClientIdentity(
        kind="applet", name="lux · lux · #4b97 · lux-notes", repo="/w/lux"
    )
    assert identity.menu_label == "lux"


def test_a_client_with_no_repository_is_named_for_itself() -> None:
    assert ClientIdentity(kind="app", name="voxd").menu_label == "voxd"


def test_a_trailing_slash_still_reads_as_the_directory() -> None:
    identity = ClientIdentity(kind="cli", name="lux-cli", repo="/w/lux/")
    assert identity.menu_label == "lux"


@pytest.mark.parametrize("repo", ["/", "//", "/.", "/./", "/ "])
def test_a_repository_that_names_no_directory_falls_back_to_the_name(repo: str) -> None:
    """A root path is absolute, so it is accepted — and it has no basename.

    The label it once produced was blank, which the Menu model rejects, so one
    client running from ``/`` threw where the Clients menu was composed and took
    every other client's entry down with it.
    """
    assert ClientIdentity(kind="cli", name="lux-cli", repo=repo).menu_label == "lux-cli"


@pytest.mark.parametrize("repo", ["/", "//", "/.", "/./"])
def test_a_root_repository_is_the_checkout_slash(repo: str) -> None:
    assert ClientIdentity(kind="cli", name="lux-cli", repo=repo).checkout == "/"


@pytest.mark.parametrize(
    "repo", [None, "/w/lux", "/w/lux/", "/", "//", "/.", "/./", "/ ", "/w/ lux "]
)
def test_no_identity_the_registry_can_hold_has_a_blank_label(repo: str | None) -> None:
    """The label is total: every accepted identity has one a menu can carry."""
    label = ClientIdentity(kind="cli", name="lux-cli", repo=repo).menu_label
    assert label == label.strip() != ""


def test_bad_kind_is_rejected_by_name() -> None:
    with pytest.raises(ValidationError) as exc:
        ClientIdentity(kind="daemon", name="x")  # type: ignore[arg-type]
    assert "kind" in str(exc.value)


def test_empty_name_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ClientIdentity(kind="cli", name="")


def test_whitespace_only_name_is_rejected() -> None:
    # A blank-after-strip label is not a real attribution — reject it, don't store it.
    with pytest.raises(ValidationError) as exc:
        ClientIdentity(kind="cli", name="   ")
    assert "name" in str(exc.value)


def test_relative_repo_is_rejected() -> None:
    with pytest.raises(ValidationError) as exc:
        ClientIdentity(kind="cli", name="lux", repo="relative/path")
    assert "repo" in str(exc.value)


def test_a_windows_style_path_is_relative_here_and_is_rejected() -> None:
    """POSIX is the flavour luxd resolves paths in, so ``C:\\w`` is not absolute."""
    with pytest.raises(ValidationError) as exc:
        ClientIdentity(kind="cli", name="lux", repo="C:\\w\\lux")
    assert "repo" in str(exc.value)


def test_blank_repo_is_rejected_rather_than_read_as_headless() -> None:
    with pytest.raises(ValidationError):
        ClientIdentity(kind="cli", name="lux", repo="")


def test_blank_agent_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ClientIdentity(kind="mcp-session", name="claude", repo="/w/lux", agent="")


def test_a_nul_in_name_is_rejected() -> None:
    """name is the field most exposed to caller-supplied content, e.g. via headers."""
    with pytest.raises(ValidationError) as exc:
        ClientIdentity(kind="app", name="foo\x00bar")
    assert "NUL" in str(exc.value)


def test_a_nul_in_repo_is_rejected() -> None:
    with pytest.raises(ValidationError) as exc:
        ClientIdentity(kind="cli", name="lux", repo="/tmp\x00/x")
    assert "NUL" in str(exc.value)


def test_a_nul_in_agent_is_rejected() -> None:
    with pytest.raises(ValidationError) as exc:
        ClientIdentity(kind="mcp-session", name="claude", agent="me\x00you")
    assert "NUL" in str(exc.value)


def test_unknown_field_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ClientIdentity(kind="cli", name="lux", role="admin")  # type: ignore[call-arg]


def test_absent_lease_ttl_is_none_the_kind_default() -> None:
    # Absence is the documented "use my kind's default" state, not a give-up.
    assert ClientIdentity(kind="app", name="voxd").lease_ttl is None


def test_a_declared_lease_ttl_in_bounds_is_kept() -> None:
    identity = ClientIdentity(kind="app", name="voxd", lease_ttl=30.0)
    assert identity.lease_ttl == 30.0
    assert ClientIdentity.model_validate(identity.model_dump()) == identity


def test_a_lease_ttl_below_the_floor_is_rejected() -> None:
    with pytest.raises(ValidationError) as exc:
        ClientIdentity(kind="app", name="voxd", lease_ttl=1.0)
    assert "lease_ttl" in str(exc.value)


def test_a_lease_ttl_above_the_cap_is_rejected() -> None:
    with pytest.raises(ValidationError) as exc:
        ClientIdentity(kind="cli", name="cron", lease_ttl=7200.0)
    assert "lease_ttl" in str(exc.value)


def test_the_cron_twenty_minute_cadence_is_within_bounds() -> None:
    # The operator's example: a cron client declares a 20-minute lease.
    assert ClientIdentity(kind="cli", name="cron", lease_ttl=1200.0).lease_ttl == 1200.0


class TestAppletShape:
    """An applet name must match the four-part format the grouping composer parses.

    The model validator is what stops a wire-decoded or hand-constructed applet
    identity with an unparseable name from silently degrading to per-connection
    grouping — a program with the format separator in it, a repo directory that
    contains the separator, a truncated legacy payload all raise here at
    construction rather than surface as ghost submenus at render time.
    """

    def test_a_missing_program_part_is_rejected(self) -> None:
        with pytest.raises(ValidationError, match="applet name must match"):
            ClientIdentity(kind="applet", name="lux · foo · #1234", repo="/w/foo")

    def test_a_non_hex_pid_part_is_rejected(self) -> None:
        with pytest.raises(ValidationError, match="applet name must match"):
            ClientIdentity(
                kind="applet", name="lux · foo · #xyz · notes", repo="/w/foo"
            )

    def test_a_program_containing_the_separator_is_rejected(self) -> None:
        """The regex uses ``[^·]+`` — a program with ``·`` breaks the shape."""
        composed = "lux · lux · #4b97 · has · dots"
        with pytest.raises(ValidationError, match="applet name must match"):
            ClientIdentity(kind="applet", name=composed, repo="/w/lux")

    def test_a_repo_containing_the_separator_is_rejected(self) -> None:
        """A repo directory with ``·`` composes into a name the parser refuses."""
        composed = "lux · foo · bar · #4b97 · notes"
        with pytest.raises(ValidationError, match="applet name must match"):
            ClientIdentity(kind="applet", name=composed, repo="/w/foo · bar")

    def test_a_missing_leading_tool_is_rejected(self) -> None:
        with pytest.raises(ValidationError, match="applet name must match"):
            ClientIdentity(kind="applet", name="foo · #4b97 · notes", repo="/w/foo")

    def test_a_valid_four_part_name_is_accepted(self) -> None:
        ClientIdentity(kind="applet", name="lux · foo · #4b97 · notes", repo="/w/foo")

    def test_non_applet_kinds_do_not_go_through_the_regex(self) -> None:
        """A CLI whose declared name happens to have separators is left alone."""
        ClientIdentity(kind="cli", name="anything · at · all", repo="/w/foo")


@pytest.mark.parametrize(
    "host", ["a\nb", "a\tb", "a\rb", "a\x1bb", "a\x00b", "x" * 254]
)
def test_a_host_with_a_control_character_or_over_253_characters_is_rejected(
    host: str,
) -> None:
    with pytest.raises(ValidationError):
        ClientIdentity(kind="cli", name="x", host=host)


@pytest.mark.parametrize("host", ["okinos", "büro-mac", "10.0.0.7", "::1", "x" * 253])
def test_a_printable_host_up_to_253_characters_is_accepted(host: str) -> None:
    assert ClientIdentity(kind="cli", name="x", host=host).host == host


def test_a_host_header_that_decodes_to_a_newline_is_no_identity() -> None:
    # X-Lux-Client-Host: a%0Ab percent-decodes to "a\nb" on the Hub's read path.
    headers = {"X-Lux-Client-Name": "tool", "X-Lux-Client-Host": "a%0Ab"}
    assert ClientHeaders.identity_from(HeaderedPeer(headers)) is None


@pytest.mark.parametrize("encoded", ["a%0A", "%0Aa", "a%0D", "%0Aa%0A"])
def test_a_host_header_with_an_edge_control_character_is_no_identity(
    encoded: str,
) -> None:
    # A newline at the edge must not be stripped away into a clean-looking host.
    headers = {"X-Lux-Client-Name": "tool", "X-Lux-Client-Host": encoded}
    assert ClientHeaders.identity_from(HeaderedPeer(headers)) is None


def test_a_ten_thousand_character_host_header_is_no_identity() -> None:
    headers = {"X-Lux-Client-Name": "tool", "X-Lux-Client-Host": "h" * 10_000}
    assert ClientHeaders.identity_from(HeaderedPeer(headers)) is None


def test_a_directory_named_by_a_space_is_not_the_root() -> None:
    identity = ClientIdentity(kind="cli", name="lux-cli", repo="/work/ ")

    assert identity.checkout == "/work/ "


def test_a_root_checkout_is_named_by_its_path() -> None:
    identity = ClientIdentity(kind="mcp-session", name="claude", repo="/")

    assert identity.project_name == "/"


def test_a_friendly_name_with_a_nul_is_rejected() -> None:
    with pytest.raises(ValidationError) as exc:
        ClientIdentity(kind="app", name="voxd", friendly="Vox\x00Player")
    assert "NUL" in str(exc.value)


def test_a_blank_friendly_name_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ClientIdentity(kind="app", name="voxd", friendly="   ")


def test_a_friendly_name_does_not_change_the_connection_id() -> None:
    plain = ClientIdentity(kind="app", name="voxd", host="mac")
    named = ClientIdentity(kind="app", name="voxd", host="mac", friendly="Vox Player")

    assert plain.connection_id == named.connection_id
