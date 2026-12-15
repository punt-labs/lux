"""A modal's show generation survives the wire; its close echoes it."""

from __future__ import annotations

import pytest

from punt_lux.wire.model.agent_factory import agent_element_factory
from punt_lux.wire.model.container_interaction import ModalClosed
from punt_lux.wire.model.elements.modal import ModalElement
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation


@pytest.fixture(autouse=True)
def _dispatcher_installed() -> None:
    """Build the agent factory: it installs the container decode dispatcher."""
    agent_element_factory()


def _modal(**extra: object) -> ModalElement:
    return ModalElement.from_dict(
        {"kind": "modal", "id": "m", "open": True, "children": [], **extra}
    )


def test_a_generation_roundtrips_through_the_wire() -> None:
    modal = _modal(generation=5)

    assert ModalElement.from_dict(modal.to_dict()).generation == 5


def test_a_modal_never_shown_has_generation_zero() -> None:
    assert _modal().generation == 0


def test_the_encoder_emits_the_generation() -> None:
    assert _modal(generation=3).to_dict()["generation"] == 3


def test_the_display_copys_close_sends_its_generation() -> None:
    modal = _modal(generation=9)
    sent: list[RemoteEventHandlerInvocation] = []
    modal.wrap_handlers_for_remote(sent.append)

    modal.fire(
        ModalClosed(
            scene_id=SceneId("s"),
            element_id=ElementId("m"),
            owner_id=ClientId("c"),
            generation=modal.generation,
        )
    )

    assert [m.value for m in sent] == [9]
