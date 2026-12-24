#!/usr/bin/env bash
# Скачивает makerom и bannertool в tools/bin (локально, не в git).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN="$ROOT/tools/bin"
mkdir -p "$BIN"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
if [ ! -x "$BIN/makerom" ]; then
  echo "Скачиваю makerom..."
  # 0.18.4 совместим с glibc Debian 12 (контейнер devkitPro).
  curl -L --fail -o "$TMP/makerom.zip" \
    "https://github.com/3DSGuy/Project_CTR/releases/download/makerom-v0.18.4/makerom-v0.18.4-ubuntu_x86_64.zip"
  unzip -q "$TMP/makerom.zip" -d "$TMP/makerom"
  cp "$(find "$TMP/makerom" -name makerom -type f | head -1)" "$BIN/makerom"
  chmod +x "$BIN/makerom"
fi
if [ ! -x "$BIN/bannertool" ]; then
  echo "Скачиваю bannertool..."
  # 1.2.0 собран под старую glibc и работает в контейнере devkitPro (Debian 12).
  curl -L --fail -o "$TMP/bannertool.zip" \
    "https://github.com/diasurgical/bannertool/releases/download/1.2.0/bannertool.zip"
  unzip -q "$TMP/bannertool.zip" -d "$TMP/bannertool"
  cp "$(find "$TMP/bannertool" -path '*linux-x86_64/bannertool' -type f | head -1)" "$BIN/bannertool"
  chmod +x "$BIN/bannertool"
fi
echo "Готово: $BIN/makerom, $BIN/bannertool"
