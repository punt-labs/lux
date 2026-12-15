"""The folder-open loop of a lazy tree, through the business-event-loop harness.

Skipped until the tree branch that adds ``node_toggled`` is on this
branch; remove the marker then and move the scenario into ``SCENARIOS``.
"""

from __future__ import annotations

import pytest

from .conftest import LoopHarness
from .invariants import LoopInvariants
from .scenario import Scenario

pytestmark = pytest.mark.integration


@pytest.mark.skip(
    reason="PL-2186: needs node_toggled from the PL-2185 tree branch; unskip on merge"
)
def test_opening_an_unloaded_folder_reaches_the_agent(loop_env: LoopHarness) -> None:
    """The open crosses the boundary once, is recorded Hub-side, and is published."""
    scenario = Scenario.tree_folder_open_loads_children()
    observation = loop_env.agent("files-agent").run(scenario)
    LoopInvariants(scenario, observation).assert_all()
