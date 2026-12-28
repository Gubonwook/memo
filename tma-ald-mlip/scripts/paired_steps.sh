#!/usr/bin/env bash
# One checkpoint at a time. Run from the tma-ald-mlip directory.
set -euo pipefail
stage=${1:?usage: bash scripts/paired_steps.sh cells|first|saturate|water|anneal}
root=${ROOT:-work/paired}
case "$stage" in
    cells) exec tma-start --material both --until build --geometry-only --out "$root/cells" ;;
    first) previous=cells ;;
    saturate) previous=first ;;
    water) previous=saturate ;;
    anneal) previous=water ;;
    *) echo "Unknown stage: $stage" >&2; exit 2 ;;
esac
args=(--model "${MODEL:?set MODEL to your SevenNet checkpoint}" --device "${DEVICE:-cuda}")
if [[ -n "${MODAL:-}" ]]; then args+=(--modal "$MODAL"); fi
if [[ "$stage" == first || "$stage" == saturate ]]; then
    args+=(--trials "${TRIALS:-24}" --region "${REGION:-crop}" --radius "${RADIUS:-5}" --buffer "${BUFFER:-7}")
fi
for mat in Al2O3 SiO2; do
    input="$root/$previous/$mat/final.xyz"
    if [[ "$stage" == first ]]; then input="$root/cells/$mat/surface.xyz"; fi
    dest="$root/$stage/$mat"
    if [[ -f "$dest/final.xyz" ]]; then
        echo "Existing checkpoint: $dest/final.xyz (skipped)"
        continue
    fi
    tma-step "$stage" "$input" --out "$dest" "${args[@]}"
done
