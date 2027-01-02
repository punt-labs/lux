"""SplitPositions -- where the person left each split's divider.

One ``display.toml`` entry per split, so a save changes only the dividers moved
and every other rule of the settings file holds for each of them.

An entry is named by the scene id its program chose. The connection that the
Display's scene id is namespaced by is left out: it need not be the same after a
restart, and the person's choice has to be.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.settings.setting import NumberSetting
from punt_lux.display.settings.store import SettingsStore
from punt_lux.wire.model.id_separator import ID_SEPARATOR

if TYPE_CHECKING:
    from punt_lux.display.settings.choice import Choice

__all__ = ["SplitPositions"]


@final
class SplitPositions:
    """The first pane's share of each split, by scene and element."""

    # Outside what a drag can reach, so it can stand for "never moved".
    _UNMOVED = 0.0
    _FAMILY = "split:"

    _choices: dict[str, Choice[float]]
    _store: SettingsStore
    __slots__ = ("_choices", "_store")

    def __new__(cls, store: SettingsStore) -> Self:
        self = super().__new__(cls)
        self._choices = {}
        self._store = store
        # A divider's entry is asked for when its split is first painted.
        store.claim(cls._FAMILY)
        return self

    def for_capture(self) -> Self:
        """Copy painted dividers to a private store with no settings file."""
        result = type(self)(SettingsStore())
        for key, choice in self._choices.items():
            copied = result._store.choice(NumberSetting(key, self._UNMOVED, 0.0, 1.0))
            copied.restore(choice.value)
            result._choices[key] = copied
        return result

    def ratio(self, scene_id: str, element_id: str, default: float) -> float:
        """Return where the person left this divider, else ``default``."""
        chosen = self._choice(scene_id, element_id).value
        return default if chosen == self._UNMOVED else chosen

    def keep(self, scene_id: str, element_id: str, ratio: float) -> None:
        """Remember where the person left this divider."""
        self._choice(scene_id, element_id).choose(ratio)

    def _choice(self, scene_id: str, element_id: str) -> Choice[float]:
        chosen_name = scene_id.rpartition(ID_SEPARATOR)[2]
        key = f"{self._FAMILY}{chosen_name}/{element_id}"
        if key not in self._choices:
            setting = NumberSetting(key, self._UNMOVED, 0.0, 1.0)
            self._choices[key] = self._store.choice(setting)
        return self._choices[key]
