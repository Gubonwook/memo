#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DEST_DIR="${CHECKPOINT_DIR:-${SCRIPT_DIR}/weights}"

usage() {
  printf 'Usage: bash %s {equflashv2-oam|equflashv2-omat24|esen-30m-oam|bam-v2-athena|all}\n' "$0"
  printf 'Destination: %s (override with CHECKPOINT_DIR)\n' "$DEST_DIR"
}

download_file() {
  local filename="$1" url="$2" dest="${DEST_DIR}/$1"
  if [[ -s "$dest" ]]; then
    printf 'Already exists: %s\n' "$dest"
    return
  fi
  if ! command -v curl >/dev/null 2>&1; then
    printf 'Error: curl is required.\n' >&2
    return 1
  fi
  printf 'Downloading %s\n' "$filename"
  curl --fail --location --retry 3 --continue-at - --output "${dest}.part" "$url"
  mv -- "${dest}.part" "$dest"
  printf 'Saved: %s\n' "$dest"
}

download_esen() {
  if ! command -v hf >/dev/null 2>&1; then
    printf 'Install the Hugging Face CLI: python -m pip install -U huggingface_hub\n' >&2
    return 1
  fi
  printf 'First accept the conditions at https://huggingface.co/facebook/OMAT24 and run: hf auth login\n'
  hf download facebook/OMAT24 esen_30m_oam.pt --local-dir "$DEST_DIR"
}

main() {
  if [[ $# -ne 1 ]]; then usage; return 2; fi
  mkdir -p -- "$DEST_DIR"
  case "$1" in
    equflashv2-oam)
      download_file equflashv2_oam.pt 'https://figshare.com/ndownloader/files/65435007' ;;
    equflashv2-omat24)
      download_file equflashv2_omat24.pt 'https://figshare.com/ndownloader/files/66275102' ;;
    esen-30m-oam)
      download_esen ;;
    bam-v2-athena)
      download_file race-v2.1-9m-oam-replay-weights.pkl 'https://github.com/myung-group/BAM_V2/releases/download/race-v2.1/race-v2.1-9m-oam-replay-weights.pkl' ;;
    all)
      download_file equflashv2_oam.pt 'https://figshare.com/ndownloader/files/65435007'
      download_file race-v2.1-9m-oam-replay-weights.pkl 'https://github.com/myung-group/BAM_V2/releases/download/race-v2.1/race-v2.1-9m-oam-replay-weights.pkl'
      download_esen ;;
    *) usage; return 2 ;;
  esac
}

main "$@"
