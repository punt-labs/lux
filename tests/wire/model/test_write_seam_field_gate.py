"""The field gate refuses every child-bearing field on both write paths.

A structural field carries child Elements, so replacing its value would install a
new child set and evict the old one — work only ``show`` performs. Two seams must
refuse it: the batch ``update`` path (:class:`HubSceneWriter`) and the D21 store
primitive (:meth:`WriteSeam.set_property`). The child-bearing fields are exactly
``{children, tabs}``; ``tabs`` is easy to miss because a ``tab_bar`` names its
children neither ``children`` nor ``pages``.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

from punt_lux.hub.deferral_errors import StructuralFieldWriteError
from punt_lux.hub.field_gate import FieldGate
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_display import HubDisplay, UnknownElementError
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.scene_writer import HubSceneWriter, SceneScope
from punt_lux.hub.write_result import WriteRejected
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.elements import Tab, TabBarElement, TextElement
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.update import AddElement
from punt_lux.wire.model.write_errors import ImmutableFieldError

_SCENE = SceneId("gate-scene")
_CONN = ConnectionId("gate-conn")
_TAB_BAR_ID = ElementId("tb")

# Pinning a child to this seed disables hash randomization, and under it the
# pre-fix ``next(iter(SET & keys))`` names the wrong field. The fixed-precedence
# gate must still name the right one, so a reintroduced set-iteration is caught
# deterministically rather than on only the seeds where the order happens to flip.
_ADVERSARIAL_HASHSEED = "0"


def _assert_gate_names_field_under_adversarial_seed(
    *, set_name: str, error_module: str, error_name: str, keys: str, expected: str
) -> None:
    """Run the gate in a child pinned to a seed the pre-fix bug fails under.

    The child first asserts the seed is adversarial — the naive set-iteration names
    something other than ``expected`` — so if a future interpreter changes that
    order the guard fails loud instead of passing vacuously. It then asserts the
    gate names ``expected``, which a reintroduced ``next(iter(...))`` would not.
    """
    script = textwrap.dedent(f"""
        from punt_lux.hub.field_gate import FieldGate, {set_name} as _set
        from {error_module} import {error_name}
        from punt_lux.wire.model.ids import ElementId

        keys = {keys}
        assert next(iter(_set & keys.keys())) != {expected!r}
        try:
            FieldGate.reject(ElementId("x"), keys)
        except {error_name} as exc:
            assert exc.field == {expected!r}, exc.field
        else:
            raise AssertionError("gate did not reject")
    """)
    result = subprocess.run(
        [sys.executable, "-c", script],
        env=os.environ | {"PYTHONHASHSEED": _ADVERSARIAL_HASHSEED},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def _seed_tab_bar() -> HubDisplay:
    """Install a ``TabBarElement`` root whose tab holds a child."""
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    hub_display = factory.display
    lifecycle = factory.lifecycle
    lifecycle.arrive(_CONN, UNOBSERVED)
    bar = TabBarElement(
        id=str(_TAB_BAR_ID),
        tabs=(
            Tab(
                tab_id="tab-1",
                label="One",
                children=(TextElement(id="old-child", content="s"),),
            ),
        ),
        active_tab="tab-1",
    )
    hub_display.apply(
        Scope.in_process(_CONN),
        AddElement(scene_id=_SCENE, element=bar, parent_id=None),
    )
    return hub_display


def test_update_set_tabs_is_rejected() -> None:
    """A ``set`` of ``tabs`` on a tab_bar root defers to ``show``.

    Without ``tabs`` in the structural set the write would slip past the gate and
    rebind the root's tab list — the new tab children never installed, the old
    never evicted. The gate refuses it whole, leaving the stored root untouched.
    """
    hub_display = _seed_tab_bar()
    writer = HubSceneWriter(hub_display)

    result = writer.apply(
        SceneScope(Scope.in_process(_CONN), _SCENE),
        [
            {
                "id": str(_TAB_BAR_ID),
                "set": {
                    "tabs": [
                        {
                            "label": "New",
                            "children": [{"id": "new-child", "kind": "text"}],
                        }
                    ]
                },
            }
        ],
    )

    assert isinstance(result, WriteRejected)
    assert "tabs" in result.reason
    assert "show" in result.reason

    stored = hub_display.resolve(_SCENE, _TAB_BAR_ID)
    assert isinstance(stored, TabBarElement)
    assert stored.tabs[0].label == "One"
    with pytest.raises(UnknownElementError):
        hub_display.resolve(_SCENE, ElementId("new-child"))


def test_set_property_structural_field_is_rejected_fail_loud() -> None:
    """The D21 store primitive refuses a structural field before touching storage.

    ``set_property`` is safe today only because no migrated element exposes a
    ``_set_tabs`` setter. The gate makes that safety explicit: a structural field
    can never reach the store primitive, so a later composite gaining a setter
    cannot reopen the desync.
    """
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    hub_display = factory.display
    lifecycle = factory.lifecycle
    lifecycle.arrive(_CONN, UNOBSERVED)
    bar = TabBarElement(
        id=str(_TAB_BAR_ID),
        tabs=(Tab(tab_id="tab-1", label="One", children=()),),
        active_tab="tab-1",
    )
    hub_display.apply(
        Scope.in_process(_CONN),
        AddElement(scene_id=_SCENE, element=bar, parent_id=None),
    )

    with pytest.raises(StructuralFieldWriteError):
        hub_display.write_seam.set_property(_SCENE, _TAB_BAR_ID, "tabs", [])


def test_reject_names_highest_precedence_immutable_field() -> None:
    """With ``id`` and ``kind`` both present, the gate always names ``id``.

    Set-intersection yielded whichever field the set happened to iterate first,
    so the reason varied across runs. A fixed precedence makes it deterministic.
    The child pinned to an adversarial hash seed turns the contract into a
    guaranteed regression guard against a reintroduced ``next(iter(...))``.
    """
    with pytest.raises(ImmutableFieldError) as caught:
        FieldGate.reject(ElementId("x"), {"kind": "text", "id": "new"})
    assert caught.value.field == "id"

    _assert_gate_names_field_under_adversarial_seed(
        set_name="_IMMUTABLE_FIELDS",
        error_module="punt_lux.wire.model.write_errors",
        error_name="ImmutableFieldError",
        keys='{"kind": "text", "id": "new"}',
        expected="id",
    )


def test_reject_names_highest_precedence_structural_field() -> None:
    """With every structural field present, the gate always names ``children``.

    The adversarial-seed child makes the fixed precedence a guaranteed guard: a
    reintroduced set-iteration would name ``tabs`` under that seed, not ``children``.
    """
    fields: dict[str, object] = {"tabs": [], "children": []}
    with pytest.raises(StructuralFieldWriteError) as caught:
        FieldGate.reject(ElementId("x"), fields)
    assert caught.value.field == "children"

    _assert_gate_names_field_under_adversarial_seed(
        set_name="_STRUCTURAL_FIELDS",
        error_module="punt_lux.hub.deferral_errors",
        error_name="StructuralFieldWriteError",
        keys='{"tabs": [], "children": []}',
        expected="children",
    )


def test_set_property_non_structural_field_still_applies() -> None:
    """The gate blocks only structural fields — a scalar set still commits."""
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    hub_display = factory.display
    lifecycle = factory.lifecycle
    lifecycle.arrive(_CONN, UNOBSERVED)
    bar = TabBarElement(
        id=str(_TAB_BAR_ID),
        tabs=(
            Tab(tab_id="tab-1", label="One", children=()),
            Tab(tab_id="tab-2", label="Two", children=()),
        ),
        active_tab="tab-1",
    )
    hub_display.apply(
        Scope.in_process(_CONN),
        AddElement(scene_id=_SCENE, element=bar, parent_id=None),
    )

    hub_display.write_seam.set_property(_SCENE, _TAB_BAR_ID, "active_tab", "tab-2")

    stored = hub_display.resolve(_SCENE, _TAB_BAR_ID)
    assert isinstance(stored, TabBarElement)
    assert stored.active_tab == "tab-2"
