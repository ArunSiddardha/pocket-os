#!/bin/sh
# build_pocketos.sh device|sim|crash1|crash2   Compiles only. Never uploads. The crash builds are for the recovery drill.
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd -P)
export PLATFORMIO_CORE_DIR="$ROOT/.pio-core"
export PATH="$ROOT/.venv/bin:/opt/homebrew/bin:$PATH"
case "${1:-}" in
  device) E=pocketos-x4pro ;;
  sim | crash1 | crash2) E=pocketos-$1 ;;
  *) echo "use: device, sim, crash1 or crash2"; exit 2 ;;
esac
"$ROOT/.venv/bin/pio" run -d "$ROOT/firmware" -e "$E" -j 8
if [ "$E" != pocketos-sim ]; then
  OUT="$ROOT/build-output/pocketos"
  mkdir -p "$OUT"
  cp "$ROOT/firmware/.pio/build/$E/firmware.bin" "$OUT/$E.bin"
  python3 -I "$ROOT/tools/check_image.py" "$OUT/$E.bin"
  if [ "$1" = device ]; then     # the Mac service offers a file with this name to the reader
    V=$(sed -n 's/.*VERSION = "\(Pocket OS [0-9.]*\)".*/\1/p' "$ROOT/firmware/src/pocketos/core/Config.h")
    cp "$OUT/$E.bin" "$OUT/$V.bin"
    echo "Built $OUT/$V.bin"
  fi
fi
