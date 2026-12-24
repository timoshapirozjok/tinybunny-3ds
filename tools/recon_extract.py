#!/usr/bin/env python3
"""Разведка Tiny Bunny: найти лицензионную копию, вытащить скрипты .rpyc,
составить инвентарь архива.

Использование:
  python3 tools/recon_extract.py            # авто-поиск Steam-копии
  python3 tools/recon_extract.py --archive /path/archive.rpa
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rpa import Rpa

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECON = os.path.join(HERE, "recon")


def find_archive() -> str | None:
    steam = os.path.expanduser("~/.local/share/Steam/steamapps")
    cands = [
        os.path.join(steam, "common/TinyBunny/game/archive.rpa"),
        os.path.join(steam, "downloading/1421250/game/archive.rpa"),
    ]
    for c in cands:
        if not os.path.isfile(c):
            continue
        try:
            r = Rpa(c)  # проверяет, что индекс уже дописан
            r.close()
            return c
        except Exception as e:
            print(f"пропускаю {c}: {e}")
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive")
    ap.add_argument("--out", default=RECON)
    args = ap.parse_args()

    arc = args.archive or find_archive()
    if not arc:
        sys.exit("Лицензионный архив Tiny Bunny не найден (Steam ещё качает?).")
    os.makedirs(args.out, exist_ok=True)
    rpa = Rpa(arc)
    print(f"архив: {arc}")
    print(f"файлов в индексе: {len(rpa.index)}")

    inv = {}
    ext_stats = collections.defaultdict(lambda: [0, 0])
    top_stats = collections.defaultdict(lambda: [0, 0])
    for name, (off, length, prefix) in rpa.index.items():
        inv[name] = {"size": length, "offset": off}
        ext = os.path.splitext(name)[1].lower() or "(no ext)"
        ext_stats[ext][0] += 1
        ext_stats[ext][1] += length
        parts = name.replace("\\", "/").split("/")
        top = "/".join(parts[:2]) if len(parts) > 1 else parts[0]
        top_stats[top][0] += 1
        top_stats[top][1] += length

    with open(os.path.join(args.out, "rpa_inventory.json"), "w") as f:
        json.dump(inv, f, indent=0, ensure_ascii=False)

    lines = []
    lines.append("== по расширениям ==")
    for ext, (n, sz) in sorted(ext_stats.items(), key=lambda kv: -kv[1][1]):
        lines.append(f"{ext:12s} {n:6d} шт  {sz/1048576:9.1f} МиБ")
    lines.append("\n== по каталогам ==")
    for top, (n, sz) in sorted(top_stats.items(), key=lambda kv: -kv[1][1])[:40]:
        lines.append(f"{top:40s} {n:6d} шт  {sz/1048576:9.1f} МиБ")
    report = "\n".join(lines)
    with open(os.path.join(args.out, "rpa_stats.txt"), "w") as f:
        f.write(report + "\n")
    print(report)

    # Скрипты и данные (без renpy/common и картинок/звука)
    out_dir = os.path.join(args.out, "rpyc")
    n = 0
    for name in sorted(rpa.index):
        low = name.replace("\\", "/")
        if not low.endswith(".rpyc"):
            continue
        if low.startswith("renpy/"):
            continue
        rel = low.lstrip("/")
        if ".." in rel.split("/"):
            continue
        dst = os.path.join(out_dir, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        data = rpa.read(name)
        with open(dst, "wb") as f:
            f.write(data)
        n += 1
    print(f"\nвытащено .rpyc (без renpy/): {n} -> {out_dir}")

    # Список файлов game/ верхнего уровня для ориентира
    names = sorted(rpa.index)
    with open(os.path.join(args.out, "rpa_files.txt"), "w") as f:
        for name in names:
            f.write(f"{rpa.index[name][1]:10d} {name}\n")
    rpa.close()


if __name__ == "__main__":
    main()
