#!/usr/bin/env bash
# Subset the fonts Lux bundles: Inter (the interface and markdown face: Regular, Bold,
# Italic, Bold Italic, as TrueType) and DejaVu Sans Regular (the symbol fallback merged
# under it). Dev-time only: run once when the source
# fonts change, then commit the subsetted TTFs. fontTools is pulled ephemerally via
# `uv run --with`, so there is no runtime or install-time dependency.
#
# Sources: Inter's OpenType files (fonts-inter, /usr/share/fonts/opentype/inter, or a
# release from github.com/rsms/inter), and DejaVu Sans (full) — e.g. TeX Live's public/dejavu, or a DejaVu release.
# Kept ranges: Basic Latin / Latin-1 / Latin Extended-A & B, then General Punctuation
# through Miscellaneous Technical (dashes, arrows U+2190-21FF, math), Box Drawing and
# Geometric Shapes, Miscellaneous Symbols and Arrows, Dingbats (check marks), and the
# Mathematical Alphanumeric Symbols (double-struck letters).
set -euo pipefail

src="${1:-/usr/local/texlive/2025/texmf-dist/fonts/truetype/public/dejavu}"
dst="$(cd "$(dirname "$0")/../.." && pwd)/src/punt_lux/display/fonts/dejavu"
ranges="U+0000-024F,U+2000-23FF,U+2500-25FF,U+2700-27BF,U+2B00-2BFF,U+1D400-1D7FF"

subset() {
  uv run --with fonttools python -m fontTools.subset "$src/$1" \
    --output-file="$dst/$2" --unicodes="$ranges" \
    --layout-features='*' --glyph-names --notdef-outline --recalc-bounds
}

subset DejaVuSans.ttf DejaVu-Regular.ttf

inter_src="${2:-/usr/share/fonts/opentype/inter}"
inter_dst="$dst/../inter"
inter_ranges="U+0000-024F,U+0370-03FF,U+0400-04FF,U+1E00-1EFF,U+2000-206F,U+20A0-20CF,U+2100-214F,U+2190-21FF,U+2200-22FF"
work="$(mktemp -d)"

# rich_md reads <base>-Regular, -Bold, -RegularItalic and -BoldItalic .ttf files.
for pair in Regular:Regular Bold:Bold Italic:RegularItalic BoldItalic:BoldItalic; do
  from="${pair%%:*}"
  to="${pair##*:}"
  uv run --with fonttools python -m fontTools.subset "$inter_src/Inter-$from.otf" \
    --output-file="$work/Inter-$to.otf" --unicodes="$inter_ranges" \
    --layout-features='*' --glyph-names --notdef-outline --recalc-bounds
  uv run --with fonttools python "$(dirname "$0")/otf_to_ttf.py" \
    "$work/Inter-$to.otf" "$inter_dst/Inter-$to.ttf"
done
rm -r "$work"
echo "subsetted the fallback and Inter -> $dst, $inter_dst"
