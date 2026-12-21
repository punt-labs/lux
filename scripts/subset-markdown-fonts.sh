#!/usr/bin/env bash
# Subset DejaVu Sans Regular to the glyphs Lux's markdown renderer needs, the one
# fallback file merged under rich_md's own font. Dev-time only: run once when the source
# fonts change, then commit the subsetted TTFs. fontTools is pulled ephemerally via
# `uv run --with`, so there is no runtime or install-time dependency.
#
# Source: DejaVu Sans (full) — e.g. TeX Live's public/dejavu, or a DejaVu release.
# Kept ranges: Basic Latin / Latin-1 / Latin Extended-A & B, then General Punctuation
# through Miscellaneous Technical (dashes, arrows U+2190-21FF, math), Box Drawing and
# Geometric Shapes, Miscellaneous Symbols and Arrows, Dingbats (check marks), and the
# Mathematical Alphanumeric Symbols (double-struck letters).
set -euo pipefail

src="${1:-/usr/local/texlive/2025/texmf-dist/fonts/truetype/public/dejavu}"
dst="$(cd "$(dirname "$0")/.." && pwd)/src/punt_lux/display/fonts/dejavu"
ranges="U+0000-024F,U+2000-23FF,U+2500-25FF,U+2700-27BF,U+2B00-2BFF,U+1D400-1D7FF"

subset() {
  uv run --with fonttools python -m fontTools.subset "$src/$1" \
    --output-file="$dst/$2" --unicodes="$ranges" \
    --layout-features='*' --glyph-names --notdef-outline --recalc-bounds
}

subset DejaVuSans.ttf DejaVu-Regular.ttf
echo "subsetted the fallback -> $dst"
