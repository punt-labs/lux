"""EarlierFontScale -- the interface size as versions before the Fonts menu kept it."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, final

from punt_lux.display.settings.setting import INTERFACE_SIZE, NumberSetting

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["EarlierFontScale"]


@final
class EarlierFontScale:
    """Read a ``font_scale``, a multiple of the default size, as a size in points."""

    _KEPT: ClassVar[NumberSetting] = NumberSetting("font_scale", 1.0, 0.5, 3.0)

    __slots__ = ()

    @classmethod
    def as_size(cls, held: Mapping[str, object]) -> dict[str, object]:
        """Return ``held`` with a font scale put as the interface size it stands for.

        A size chosen since is the one that counts. A scale no version could have
        kept is left as it is, a key that is no setting.
        """
        try:
            scale = cls._KEPT.accept(held.get(cls._KEPT.key))
        except ValueError:
            return dict(held)
        half_points = round(INTERFACE_SIZE.default * scale * 2.0)
        size = INTERFACE_SIZE.nearest(half_points / 2.0)
        rest = {key: held[key] for key in held if key != cls._KEPT.key}
        return {INTERFACE_SIZE.key: size, **rest}
