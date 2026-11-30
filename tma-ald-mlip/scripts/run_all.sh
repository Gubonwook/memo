#!/usr/bin/env bash
set -euo pipefail

# Run ONLY after inspecting/changing the initial slab geometry. Model weights
# are downloaded on first use. This script never fakes or fills in energies.
if [[ $# -lt 4 ]]; then
  printf 'Usage: bash scripts/run_all.sh BACKEND MODEL DEVICE WORKDIR\n'
  printf 'Example: bash scripts/run_all.sh mace medium-mpa-0 cuda work/mace_run1\n'
  exit 2
fi

backend="$1"
model="$2"
device="$3"
workdir="$4"

tma-ald generate --out examples --repeat 2
tma-ald relax-refs --inputs examples --work "$workdir" \
  --backend "$backend" --model "$model" --device "$device" --fmax 0.05 --steps 600
tma-ald assemble --work "$workdir"
tma-ald relax-complexes --work "$workdir" --device "$device" --fmax 0.05 --steps 600
tma-ald analyze --work "$workdir"

