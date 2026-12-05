"""JsonDecodeSentinel -- the Display's JSON decoder fails loud and is installed."""

from __future__ import annotations

import pytest

from punt_lux.display.json_decode_sentinel import JsonDecodeSentinel
from punt_lux.wire.model.elements.container_dispatch import dispatch


@pytest.fixture(autouse=True)
def _restore_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    # install() rebinds the process-wide decode target; put it back afterwards.
    monkeypatch.setattr(dispatch, "_from_dict", dispatch._from_dict)


def test_the_factory_is_installed_as_the_containers_decode_target() -> None:
    factory = JsonDecodeSentinel.install()

    assert dispatch.from_dict == factory.element_from_dict


def test_an_element_decoded_through_it_cannot_be_rendered() -> None:
    factory = JsonDecodeSentinel.install()
    element = factory.element_from_dict({"kind": "button", "id": "b", "label": "Go"})

    with pytest.raises(RuntimeError, match="cannot be rendered on this tier"):
        element.render()


def test_a_container_decoded_through_it_cannot_render_its_children() -> None:
    factory = JsonDecodeSentinel.install()
    group = factory.element_from_dict(
        {
            "kind": "group",
            "id": "g",
            "children": [{"kind": "button", "id": "b", "label": "Go"}],
        }
    )

    with pytest.raises(RuntimeError, match="cannot be rendered on this tier"):
        group.children[0].render()
