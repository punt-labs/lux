"""ProjectLabels: a project's title is its name, numbered within its machine."""

from __future__ import annotations

from typing import final

from punt_lux.hub.client_roster import ClientRoster
from punt_lux.hub.client_session import ClientSession
from punt_lux.hub.named_sessions import NamedGroup, NamedSessions
from punt_lux.hub.project_labels import ProjectLabels
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.session_callback import SessionCallback


@final
class _SilentLeg:
    def wake(self) -> None:
        """Nothing to push."""


def _session(repo: str, host: str = "mac") -> ClientSession:
    return (
        ClientSession(0.0)
        .with_identity(
            ClientIdentity(kind="mcp-session", name="claude", repo=repo, host=host)
        )
        .attached(_SilentLeg())
        .with_callback(SessionCallback(id="b", label="Beads"))
    )


def _groups(**live: ClientSession) -> list[NamedGroup]:
    named = NamedSessions.over(
        {ConnectionId(cid): s for cid, s in live.items()}, ClientRoster()
    )
    return list(named.commanding_groups())


def test_two_checkouts_of_one_name_are_numbered() -> None:
    titles = ProjectLabels().of(_groups(a=_session("/x/lux"), b=_session("/y/lux")))

    assert titles == ["lux", "lux (2)"]


def test_the_same_name_on_two_machines_is_not_numbered() -> None:
    titles = ProjectLabels().of(
        _groups(a=_session("/x/lux", "mac"), b=_session("/x/lux", "linux"))
    )

    assert titles == ["lux", "lux"]


def test_the_first_session_leaving_does_not_swap_two_checkouts() -> None:
    labels = ProjectLabels()
    labels.of(
        _groups(a1=_session("/x/lux"), b=_session("/y/lux"), a2=_session("/x/lux"))
    )

    read = labels.of(_groups(b=_session("/y/lux"), a2=_session("/x/lux")))

    assert read == ["lux (2)", "lux"]


def test_a_checkout_leaving_frees_its_title_for_the_next_newcomer() -> None:
    labels = ProjectLabels()
    labels.of(_groups(a=_session("/x/lux"), b=_session("/y/lux")))
    labels.of(_groups(b=_session("/y/lux")))

    read = labels.of(_groups(b=_session("/y/lux"), c=_session("/z/lux")))

    assert read == ["lux (2)", "lux"]
