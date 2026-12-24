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
  curl -L --fail -o "$TMP/makerom.zip" \
    "https://github.com/3DSGuy/Project_CTR/releases/download/makerom-v0.19.0/makerom-v0.19.0-ubuntu_x86_64.zip"
  unzip -q "$TMP/makerom.zip" -d "$TMP/makerom"
  cp "$(find "$TMP/makerom" -name makerom -type f | head -1)" "$BIN/makerom"
  chmod +x "$BIN/makerom"
fi
if [ ! -x "$BIN/bannertool" ]; then
  echo "Скачиваю bannertool..."
  curl -L --fail -o "$TMP/bannertool.tar.gz" \
    "https://github.com/carstene1ns/3ds-bannertool/releases/download/1.2.3/bannertool-1.2.3-linux.tar.gz"
  tar -xzf "$TMP/bannertool.tar.gz" -C "$TMP"
  cp "$(find "$TMP" -name bannertool -type f | head -1)" "$BIN/bannertool"
  chmod +x "$BIN/bannertool"
fi
echo "Готово: $BIN/makerom, $BIN/bannertool"
