"""Discover Unicode fonts and load the Display's shared and terminal atlases."""

from __future__ import annotations

import logging
import platform
from pathlib import Path
from typing import ClassVar, Self, final

logger = logging.getLogger(__name__)
__all__ = ["FontLoader"]
# ImGuiFreeTypeLoaderFlags_ForceAutoHint: FreeType's own hinter keeps stems crisp
# where the font's native hinting blurs them at this size.
_FORCE_AUTO_HINT = 1 << 2


@final
class FontLoader:
    """Atlas loading backed by platform-specific candidate groups."""

    __slots__ = ()
    # Interface text and markdown body: 10.5 pt, which is 14 px at Linux's 96 per
    # inch; macOS draws points as pixels, so it takes 13.
    BODY_SIZES: ClassVar[dict[str, float]] = {"Darwin": 13.0, "Linux": 14.0}
    BODY_SIZE: ClassVar[float] = BODY_SIZES.get(platform.system(), BODY_SIZES["Linux"])
    _FONTS: ClassVar[Path] = Path(__file__).parent / "fonts"
    # Inter, the interface and markdown face, and the DejaVu glyphs it lacks.
    INTER: ClassVar[Path] = _FONTS / "inter" / "Inter-Regular.ttf"
    SYMBOLS: ClassVar[Path] = _FONTS / "dejavu" / "DejaVu-Regular.ttf"
    # Primary, symbols, mathematical alphanumerics: first available in each.
    _CANDIDATES: ClassVar[dict[str, tuple[tuple[str, ...], ...]]] = {
        "Darwin": (
            (
                "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
                "/System/Library/Fonts/Helvetica.ttc",
            ),
            ("/System/Library/Fonts/Apple Symbols.ttf",),
            (
                "/System/Library/Fonts/Supplemental/STIXTwoMath.otf",
                "/Library/Fonts/STIXTwoMath.otf",
            ),
        ),
        "Linux": (
            (
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "/usr/share/fonts/TTF/DejaVuSans.ttf",
                "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",
                "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
                "/usr/share/fonts/noto/NotoSans-Regular.ttf",
            ),
            (
                "/usr/share/fonts/truetype/noto/NotoSansSymbols2-Regular.ttf",
                "/usr/share/fonts/noto/NotoSansSymbols2-Regular.ttf",
            ),
            (
                "/usr/share/fonts/truetype/noto/NotoSansMath-Regular.ttf",
                "/usr/share/fonts/noto/NotoSansMath-Regular.ttf",
            ),
        ),
    }

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def load(self) -> None:
        """Load primary text, symbol fallbacks, then the terminal font."""
        primary, merge_fonts = self._find()
        if primary is None:
            logger.error("No Unicode font found -- using ImGui default (Latin-only)")
        else:
            self._load_font(primary, is_merge=False)
            for path in merge_fonts:
                self._load_font(path, is_merge=True)
        self._load_terminal_font()

    @staticmethod
    def _load_font(path: str, *, is_merge: bool) -> None:
        """Load ``path`` into the atlas, merged into the previous font when asked."""
        from imgui_bundle import hello_imgui

        params = hello_imgui.FontLoadingParams()
        params.inside_assets = False
        params.merge_to_last_font = is_merge
        params.font_config.font_loader_flags = _FORCE_AUTO_HINT
        hello_imgui.load_font(path, FontLoader.BODY_SIZE, params)
        logger.info("Loaded %s font: %s", "symbol" if is_merge else "primary", path)

    @staticmethod
    def _load_terminal_font() -> None:
        from punt_lux.display.terminal.font import TerminalFont

        TerminalFont.load()

    def _find(self) -> tuple[str | None, list[str]]:
        """Choose the first existing font from each platform candidate group."""
        candidates = self._CANDIDATES.get(platform.system(), self._CANDIDATES["Linux"])
        primary = self._first_existing(str(self.INTER), *candidates[0])
        extras = [self._first_existing(*group) for group in candidates[1:]]
        symbols = self._first_existing(str(self.SYMBOLS))
        return primary, [path for path in [symbols, *extras] if path is not None]

    @staticmethod
    def _first_existing(*candidates: str) -> str | None:
        for path in candidates:
            if Path(path).is_file():
                return path
        return None
