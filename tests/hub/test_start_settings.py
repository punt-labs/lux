"""StartSettings applies the Hub operator's environment to the process's settings."""

from __future__ import annotations

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import hub_grace
from punt_lux.hub.start_settings import StartSettings
from punt_lux.kernel.connection_id import ConnectionId
from tests.hub.owned_frame_rig import Rig

_VARIABLE = GracePeriod.ENVIRONMENT


def test_the_operators_period_governs_removal_after_apply() -> None:
    rig = Rig(GracePeriod.default())
    StartSettings(rig.grace).apply({_VARIABLE: "7"})
    owner = ConnectionId("a")
    leg = rig.connect(owner)
    rig.show(owner, "s1")

    rig.disconnect(owner, leg)

    rig.clock.now = 6.0
    assert rig.sweep() == frozenset(), "removed before the operator's period"
    rig.clock.now = 7.0
    assert rig.sweep() != frozenset(), "held past the operator's period"


def test_no_setting_applies_the_default() -> None:
    setting = GraceSetting(GracePeriod(5.0))

    StartSettings(setting).apply({})

    assert setting.seconds == GracePeriod.default().seconds


def test_a_bad_setting_leaves_the_period_unchanged() -> None:
    setting = GraceSetting(GracePeriod(5.0))

    with pytest.raises(ValueError, match=_VARIABLE):
        StartSettings(setting).apply({_VARIABLE: "soon"})

    assert setting.seconds == 5.0


def test_the_process_settings_act_on_the_process_store_setting() -> None:
    original = hub_grace.seconds
    try:
        StartSettings.for_process().apply({_VARIABLE: "11"})

        assert hub_grace.seconds == 11.0
    finally:
        hub_grace.use(GracePeriod(original))
