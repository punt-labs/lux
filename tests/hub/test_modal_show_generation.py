"""A modal's close names the showing it closes; the Hub drops any other."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.wire.model.agent_factory import agent_element_factory
from punt_lux.wire.model.container_interaction import ModalClosed
from punt_lux.wire.model.elements.dialog import DialogElement
from punt_lux.wire.model.elements.modal import ModalElement
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.operations import Scope
from tests.hub_harness import IsolatedHub

if TYPE_CHECKING:
    from punt_lux.kernel.connection_id import ConnectionId

_SCENE = SceneId("s1")
_ID = ElementId("m")


@pytest.fixture(autouse=True)
def _dispatcher_installed() -> None:
    """Build the agent factory: it installs the container decode dispatcher."""
    agent_element_factory()


def _modal() -> ModalElement:
    return ModalElement.from_dict(
        {"kind": "modal", "id": "m", "title": "t", "open": True, "children": []}
    )


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch) -> IsolatedHub:
    return IsolatedHub(monkeypatch)


@pytest.fixture
def owner(hub: IsolatedHub) -> ConnectionId:
    return hub.connect("agent-1")


def _show(hub: IsolatedHub, owner: ConnectionId) -> ModalElement:
    """Show a fresh modal as the Hub does, replacing the scene's roots."""
    modal = _modal()
    hub.display.replace_scene(Scope.in_process(owner), _SCENE, [modal])
    return modal


def _close(hub: IsolatedHub, generation: object) -> None:
    hub.click(_SCENE, _ID, event_kind="modal_closed", value=generation)


def _alive(hub: IsolatedHub) -> bool:
    return bool(hub.display.scene_roots(_SCENE))


def test_t3_a_close_of_the_current_showing_removes_the_modal_and_repushes(
    hub: IsolatedHub, owner: ConnectionId
) -> None:
    modal = _show(hub, owner)

    _close(hub, modal.generation)

    assert not _alive(hub)
    assert hub.dirtied() == [_SCENE]


def test_t4_a_close_of_an_older_showing_is_dropped(
    hub: IsolatedHub, owner: ConnectionId
) -> None:
    old = _show(hub, owner)
    _show(hub, owner)  # the same id, shown again

    _close(hub, old.generation)

    assert _alive(hub)
    assert hub.dirtied() == [_SCENE]  # the Display resyncs to the current showing


def test_a_close_of_a_showing_the_hub_never_made_is_refused_without_a_resync(
    hub: IsolatedHub, owner: ConnectionId, caplog: pytest.LogCaptureFixture
) -> None:
    current = _show(hub, owner)

    with caplog.at_level("WARNING"):
        _close(hub, current.generation + 1)

    assert _alive(hub)
    assert hub.dirtied() == []
    assert "hub dispatch denied" in caplog.text


@pytest.mark.parametrize("missing", [None, "1", True, 1.5])
def test_t4_a_close_with_no_integer_generation_is_dropped(
    hub: IsolatedHub, owner: ConnectionId, missing: object
) -> None:
    _show(hub, owner)

    _close(hub, missing)

    assert _alive(hub)
    assert hub.dirtied() == []


def test_t2_the_old_close_arriving_after_a_reshow_leaves_the_new_modal(
    hub: IsolatedHub, owner: ConnectionId
) -> None:
    old = _show(hub, owner)
    _close(hub, old.generation)  # the user's dismissal: the Hub removes it
    assert not _alive(hub)
    new = _show(hub, owner)

    _close(hub, old.generation)  # the same close, delivered a second time

    assert _alive(hub)
    assert new.open


def test_each_showing_gets_a_generation_no_earlier_showing_had(
    hub: IsolatedHub, owner: ConnectionId
) -> None:
    seen = [_show(hub, owner).generation for _ in range(3)]

    assert len(set(seen)) == 3


def test_a_modal_nested_in_a_scene_root_is_stamped_too(
    hub: IsolatedHub, owner: ConnectionId
) -> None:
    modal = ModalElement.from_dict(
        {
            "kind": "modal",
            "id": "a",
            "open": True,
            "children": [{"kind": "modal", "id": "b", "open": True, "children": []}],
        }
    )

    hub.display.replace_scene(Scope.in_process(owner), _SCENE, [modal])

    (inner,) = modal.children
    assert isinstance(inner, ModalElement)
    assert inner.generation > 0


def test_the_close_event_carries_the_generation_it_was_given() -> None:
    event = ModalClosed.from_wire(
        scene_id=_SCENE,
        element_id=_ID,
        owner_id=ClientId("c"),
        value=7,
    )

    assert event.generation == 7


# -- the same contract for a dialog ---------------------------------------------


def _show_dialog(hub: IsolatedHub, owner: ConnectionId) -> DialogElement:
    dialog = DialogElement.from_dict({"kind": "dialog", "id": "m", "title": "t"})
    hub.display.replace_scene(Scope.in_process(owner), _SCENE, [dialog])
    return dialog


def _close_dialog(hub: IsolatedHub, generation: object) -> None:
    hub.click(_SCENE, _ID, event_kind="dialog_closed", value=generation)


def test_a_dialog_close_of_the_current_showing_removes_the_dialog_and_repushes(
    hub: IsolatedHub, owner: ConnectionId
) -> None:
    dialog = _show_dialog(hub, owner)

    _close_dialog(hub, dialog.generation)

    assert not _alive(hub)
    assert hub.dirtied() == [_SCENE]


def test_a_dialog_close_of_an_older_showing_is_dropped(
    hub: IsolatedHub, owner: ConnectionId
) -> None:
    old = _show_dialog(hub, owner)
    _show_dialog(hub, owner)

    _close_dialog(hub, old.generation)

    assert _alive(hub)
    assert hub.dirtied() == [_SCENE]


@pytest.mark.parametrize("missing", [None, "1", True])
def test_a_dialog_close_with_no_integer_generation_is_dropped(
    hub: IsolatedHub, owner: ConnectionId, missing: object
) -> None:
    _show_dialog(hub, owner)

    _close_dialog(hub, missing)

    assert _alive(hub)
    assert hub.dirtied() == []


def test_a_dialog_generation_roundtrips_through_the_wire() -> None:
    dialog = DialogElement.from_dict(
        {"kind": "dialog", "id": "d", "title": "t", "generation": 6}
    )

    assert DialogElement.from_dict(dialog.to_dict()).generation == 6
