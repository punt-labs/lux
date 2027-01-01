#!/usr/bin/env bash
# Subset the icon face the terminal bundles: Symbols Nerd Font Mono, private-use
# characters only. Dev-time only: run once when the source font changes, then commit the
# subsetted TTF. fontTools is pulled ephemerally via `uv run --with`, so there is no
# runtime or install-time dependency.
#
# Source: SymbolsNerdFontMono-Regular.ttf from NerdFontsSymbolsOnly.zip, in a release of
# github.com/ryanoasis/nerd-fonts. When it changes, check the ranges below against that
# release's font-patcher, and NOTICE.txt beside the font against its license-audit.md.
#
# Left out: Pomicons (U+E000-E00A) and Weather Icons (U+E300-E3E3), for their licences,
# and the ordinary symbols (U+23FB-2B58), which other faces draw. A character in a range
# below that the source lacks is skipped.
set -euo pipefail

if [ $# -ne 1 ]; then
  echo "usage: $0 <SymbolsNerdFontMono-Regular.ttf>" >&2
  exit 2
fi
src="$1"
dst="$(cd "$(dirname "$0")/../.." && pwd)/src/punt_lux/display/fonts/nerd_symbols"

ranges="U+E0A0-E0D7"          # Powerline Symbols, Powerline Extra
ranges+=",U+E200-E2A9"        # Font Awesome Extension
ranges+=",U+E5FA-E6FF"        # Seti-UI and Nerd Fonts' own
ranges+=",U+E700-E9FF"        # Devicons
ranges+=",U+EA60-EC84"        # Codicons
ranges+=",U+ED00-F2FF"        # Font Awesome, progress indicators
ranges+=",U+F300-F3FF"        # Font Logos
ranges+=",U+F400-F533"        # Octicons
ranges+=",U+F0001-F1AF0"      # Material Design Icons

uv run --no-project --with fonttools python -m fontTools.subset "$src" \
  --output-file="$dst/SymbolsNerdFontMono-Regular.ttf" --unicodes="$ranges" \
  --notdef-outline --recalc-bounds --no-hinting

echo "subsetted the terminal's icons -> $dst"
