#!/usr/bin/env bash
# Сборка устанавливаемого .cia из engine/tinybunny3ds.elf.
# CIA содержит только движок; игровые данные остаются на SD в /3ds/tinybunny3ds.
# Использование:
#   tools/package_cia.sh [output.cia]
# Переменные окружения:
#   TITLEID=0x0B0B01   уникальный ID (по умолчанию)
#   TB_PLAIN_ASSETS=1  нейтральный баннер/иконка (для публичной сборки без арта)
#   SKIP_BUILD=1       не пересобирать .elf
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
if [ "${SKIP_BUILD:-0}" != "1" ]; then
  (cd engine && make -j"$(nproc 2>/dev/null || echo 4)")
fi
if [ ! -x tools/bin/makerom ] || [ ! -x tools/bin/bannertool ]; then
  bash tools/setup_cia_tools.sh
fi
if [ ! -f engine/tinybunny3ds.elf ]; then
  echo "Нет engine/tinybunny3ds.elf — сначала соберите движок" >&2
  exit 1
fi
ASSETS="build/cia_assets"
ASSET_ARGS=()
if [ "${TB_PLAIN_ASSETS:-0}" = "1" ]; then ASSET_ARGS+=(--plain); fi
python3 tools/make_cia_assets.py --out "$ASSETS" "${ASSET_ARGS[@]}"
mkdir -p build/cia
if [ -f "$ASSETS/banner_audio.wav" ]; then
  BANNER_AUDIO="$ASSETS/banner_audio.wav"
else
  BANNER_AUDIO="$ASSETS/silent.wav"
fi
tools/bin/bannertool makecwav -i "$BANNER_AUDIO" -o build/cia/banner.cwav -l true
tools/bin/bannertool makebanner -i "$ASSETS/banner.png" -ca build/cia/banner.cwav -o build/cia/banner.bnr
tools/bin/bannertool makesmdh \
  -s "Tiny Bunny 3DS" \
  -l "Native port of Tiny Bunny by timoshapirozjok (requires game data on SD)" \
  -p "timoshapirozjok" \
  -i "$ASSETS/icon.png" -o build/cia/icon.icn
TITLEID="${TITLEID:-0x0B0B01}"
OUT="${1:-$ROOT/build/tinybunny3ds.cia}"
mkdir -p "$(dirname "$OUT")"
tools/bin/makerom -f cia -target t -o "$OUT" \
  -rsf tools/cia_template.rsf -DTITLEID="$TITLEID" \
  -elf engine/tinybunny3ds.elf \
  -icon build/cia/icon.icn -banner build/cia/banner.bnr \
  -desc app:4 -exefslogo
ls -lh "$OUT"
