"""A repository where Lux is enabled reaches Files without any command."""

from __future__ import annotations

import pytest

from tests.files.rig import unlisted_rig
from tests.live_luxd import until

pytestmark = pytest.mark.integration


def test_a_connected_client_brings_its_repository_into_the_menu() -> None:
    with unlisted_rig() as rig:
        rig.mark(rig.repo)
        with rig.connected(rig.repo):
            rig.start()

            until(rig.has_entry)
