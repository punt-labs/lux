"""GracePeriod validates its seconds and reads the Hub operator's setting."""

from __future__ import annotations

import pytest

from punt_lux.hub.grace_period import GracePeriod

_VARIABLE = GracePeriod.ENVIRONMENT


def test_the_default_is_five_minutes() -> None:
    assert GracePeriod.default().seconds == 300.0


@pytest.mark.parametrize("seconds", [0.0, -1.0, float("inf"), float("nan")])
def test_a_period_must_be_positive_and_finite(seconds: float) -> None:
    with pytest.raises(ValueError, match="positive number of seconds"):
        GracePeriod(seconds)


def test_a_hub_with_no_setting_runs_the_default_period() -> None:
    assert GracePeriod.from_environment({}).seconds == GracePeriod.default().seconds


def test_the_hubs_environment_sets_the_period() -> None:
    assert GracePeriod.from_environment({_VARIABLE: "2.5"}).seconds == 2.5


@pytest.mark.parametrize("raw", ["soon", "", "0", "-1", "inf", "nan"])
def test_an_unusable_setting_names_the_setting_and_its_value(raw: str) -> None:
    with pytest.raises(ValueError, match=_VARIABLE) as raised:
        GracePeriod.from_environment({_VARIABLE: raw})

    assert repr(raw) in str(raised.value)
