"""HostMenuNames: names numbered within each machine and held between reads."""

from __future__ import annotations

from punt_lux.wire.model.host_menu_names import HostMenuNames


def test_the_same_name_on_two_machines_is_not_numbered() -> None:
    names: HostMenuNames[str] = HostMenuNames()

    labels = names.sync({"a": ("mac", "lux"), "b": ("pc", "lux")})

    assert labels == {"a": "lux", "b": "lux"}


def test_the_same_name_twice_on_one_machine_is_numbered() -> None:
    names: HostMenuNames[str] = HostMenuNames()

    labels = names.sync({"a": ("mac", "lux"), "b": ("mac", "lux")})

    assert labels == {"a": "lux", "b": "lux (2)"}


def test_a_key_keeps_its_label_while_another_machine_comes_and_goes() -> None:
    names: HostMenuNames[str] = HostMenuNames()
    names.sync({"a": ("mac", "lux"), "b": ("mac", "lux"), "c": ("mac", "lux")})
    names.sync({"a": ("mac", "lux"), "c": ("mac", "lux")})

    labels = names.sync({"a": ("mac", "lux"), "c": ("mac", "lux"), "d": ("pc", "lux")})

    assert labels == {"a": "lux", "c": "lux (3)", "d": "lux"}


def test_a_machine_with_nothing_wanted_is_forgotten() -> None:
    names: HostMenuNames[str] = HostMenuNames()
    names.sync({"a": ("mac", "lux"), "b": ("pc", "lux")})
    names.sync({"b": ("pc", "lux")})

    labels = names.sync({"b": ("pc", "lux"), "c": ("mac", "lux")})

    assert labels == {"b": "lux", "c": "lux"}


def test_a_departed_key_frees_its_label_for_the_senior_holder() -> None:
    names: HostMenuNames[str] = HostMenuNames()
    names.sync({"a": ("mac", "lux"), "b": ("mac", "lux")})

    labels = names.sync({"b": ("mac", "lux")})

    assert labels == {"b": "lux"}


def test_nothing_wanted_holds_nothing() -> None:
    assert HostMenuNames[str]().sync({}) == {}
