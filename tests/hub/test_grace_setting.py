"""GraceSetting holds the period the Hub arms departures with."""

from __future__ import annotations

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting


def test_a_setting_starts_at_the_period_it_was_built_with() -> None:
    assert GraceSetting(GracePeriod(5.0)).seconds == 5.0


def test_use_replaces_the_period() -> None:
    setting = GraceSetting(GracePeriod(5.0))

    setting.use(GracePeriod(9.0))

    assert setting.seconds == 9.0


def test_two_settings_do_not_share_a_period() -> None:
    first = GraceSetting(GracePeriod(5.0))
    second = GraceSetting(GracePeriod(5.0))

    first.use(GracePeriod(9.0))

    assert second.seconds == 5.0
