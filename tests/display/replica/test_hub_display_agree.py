"""The Display's Projects titles match the Hub's, through reconnects and restarts."""

from __future__ import annotations

import random

import pytest

from punt_lux.hub.project_labels import ProjectLabels
from punt_lux.wire.model.identity import HubId
from tests.display.replica.test_projects_tree import _bar, _item, _send
from tests.hub.test_project_labels import _groups, _session
from tests.menu_doubles import make_menu_replica, wire_menu

_PATHS = ["/x/lux", "/y/lux", "/z/lux", "/w/vox"]


def _run(seed: int, *, restart: bool, reconnect: bool) -> list[tuple[int, list[str]]]:
    """Churn one Hub's sessions; return the steps where the Display disagrees."""
    rng = random.Random(seed)  # noqa: S311 - a test shuffle, not a secret
    labels = ProjectLabels()
    manager = make_menu_replica()
    live: dict[str, str] = {}
    wrong: list[tuple[int, list[str]]] = []
    for step in range(40):
        if live and rng.random() < 0.4:
            live.pop(rng.choice(sorted(live)))
        else:
            live[f"s{step:03d}"] = rng.choice(_PATHS)
        groups = _groups(**{k: _session(p) for k, p in live.items()})
        titles = labels.of(groups)
        payload = [
            wire_menu(
                title,
                [_item("A", g.key.identity)],
                host=g.host,
                project=g.key.identity,
                base=g.project,
            )
            for g, title in zip(groups, titles, strict=True)
        ]
        if restart and step == 20:
            manager = make_menu_replica()
        if reconnect and step % 7 == 0:
            manager.forget_hub(HubId("h", 1))
        _send(manager, HubId("h", 1), *payload)
        shown = list(_bar(manager).labels_under("Projects"))
        if shown != titles:
            wrong.append((step, titles))
    return wrong


def test_a_reconnect_does_not_swap_two_projects() -> None:
    labels, manager = ProjectLabels(), make_menu_replica()

    def push(live: dict[str, str]) -> list[str]:
        groups = _groups(**{k: _session(p) for k, p in live.items()})
        titles = labels.of(groups)
        _send(
            manager,
            HubId("h", 1),
            *[
                wire_menu(
                    t,
                    [_item("A", g.key.identity)],
                    host=g.host,
                    project=g.key.identity,
                    base=g.project,
                )
                for g, t in zip(groups, titles, strict=True)
            ],
        )
        return titles

    push({"x": "/x/lux", "y": "/y/lux"})
    push({"y": "/y/lux"})
    push({"y": "/y/lux", "z": "/z/lux"})
    manager.forget_hub(HubId("h", 1))
    hub = push({"y": "/y/lux", "z": "/z/lux"})

    assert list(_bar(manager).labels_under("Projects")) == hub == ["lux (2)", "lux"]


@pytest.mark.parametrize("seed", range(40))
def test_the_display_agrees_with_the_hub(seed: int) -> None:
    assert _run(seed, restart=False, reconnect=False) == []


@pytest.mark.parametrize("seed", range(40))
def test_the_display_agrees_after_a_restart_midway(seed: int) -> None:
    assert _run(seed, restart=True, reconnect=False) == []


@pytest.mark.parametrize("seed", range(40))
def test_the_display_agrees_after_reconnects(seed: int) -> None:
    assert _run(seed, restart=False, reconnect=True) == []
