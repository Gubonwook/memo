#!/usr/bin/env bash
# One stage at a time, for the same two starting cells.
set -euo pipefail
stage=${1:?usage: bash scripts/paired_steps.sh cells|compare|saturate|water|anneal}
root=${ROOT:-work/paired}
method=${METHOD:-standalone}
case "$method" in
    sequential|batch|standalone) ;;
    *) echo "METHOD must be sequential, batch or standalone" >&2; exit 2 ;;
esac
case "$stage" in
    cells) exec tma-start --material both --until build --geometry-only --out "$root/cells" ;;
    first|compare|saturate|water|anneal) ;;
    *) echo "Unknown stage: $stage" >&2; exit 2 ;;
esac
args=(--model "${MODEL:?set MODEL to your SevenNet checkpoint}" --device "${DEVICE:-cuda}" --seed "${SEED:-7}")
if [[ -n "${MODAL:-}" ]]; then args+=(--modal "$MODAL"); fi
case "$stage" in
    first|compare|saturate)
        args+=(--trials "${TRIALS:-24}" --region "${REGION:-crop}" --radius "${RADIUS:-5}" --buffer "${BUFFER:-7}")
        if [[ -n "${MAX_EVENTS:-}" ]]; then args+=(--max-events "$MAX_EVENTS"); fi
        if [[ -n "${BATCH_SIZE:-}" && "$stage" != first ]]; then args+=(--batch-size "$BATCH_SIZE"); fi ;;
esac
for mat in Al2O3 SiO2; do
    dest="$root/$stage/$mat"
    case "$stage" in
        first|compare|saturate) input="$root/cells/$mat/surface.xyz" ;;
        water|anneal)
            previous=saturate
            if [[ "$stage" == anneal ]]; then previous=water; fi
            input="$root/$previous/$mat/final.xyz"
            if [[ "$method" != standalone ]]; then
                dest="$root/compare/$mat/$method/$stage"
                input="$root/compare/$mat/$method/final.xyz"
                if [[ "$stage" == anneal ]]; then input="$root/compare/$mat/$method/water/final.xyz"; fi
            fi ;;
    esac
    if [[ -f "$dest/final.xyz" || ( "$stage" == compare && -f "$dest/sequential/final.xyz" && -f "$dest/batch/final.xyz" && -f "$dest/comparison.csv" && ! -f "$dest/failure.json" ) ]]; then
        echo "Existing results: $dest (skipped)"
        continue
    fi
    tma-step "$stage" "$input" --out "$dest" "${args[@]}"
done
