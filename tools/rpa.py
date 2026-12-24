#!/usr/bin/env python3
"""Минимальный читатель/распаковщик архивов Ren'Py RPA-3.0 (Tiny Bunny).

Формат:
  RPA-3.0 <hex_offset> <hex_key>\n
  <поток данных файлов>
  <offset>: zlib(pickle(dict[name] = [(off^key, len^key, prefix), ...]))>

Использование:
  python3 tools/rpa.py list   <archive.rpa>
  python3 tools/rpa.py extract <archive.rpa> <out_dir> [--only .rpyc,.rpy]
  python3 tools/rpa.py cat    <archive.rpa> <name>
"""
from __future__ import annotations

import argparse
import os
import pickle
import sys
import zlib


def unmunge(data: bytes) -> bytes:
    return bytes((b ^ 0x8B) & 0xFF for b in data)


class Rpa:
    def __init__(self, path: str):
        self.path = path
        self.fh = open(path, "rb")
        header = self.fh.readline()
        parts = header.split()
        if not parts or parts[0] != b"RPA-3.0":
            raise SystemExit(f"не RPA-3.0: {header[:40]!r}")
        self.index_offset = int(parts[1], 16)
        self.key = 0
        for sub in parts[2:]:
            self.key ^= int(sub, 16)
        size = os.fstat(self.fh.fileno()).st_size
        if size < self.index_offset:
            raise SystemExit(
                f"архив недокачан: {size} из минимум {self.index_offset} байт"
            )
        self.fh.seek(self.index_offset)
        raw = zlib.decompress(self.fh.read())
        idx = pickle.loads(raw)
        self.index: dict[str, tuple[int, int, bytes]] = {}
        for name, entries in idx.items():
            # Индекс хранит цепочку кусков; у Ren'Py 8 обычно один элемент.
            off, length, prefix = entries[0]
            off ^= self.key
            length ^= self.key
            self.index[name] = (off, length, prefix)

    def read(self, name: str) -> bytes:
        off, length, prefix = self.index[name]
        self.fh.seek(off)
        rest = self.fh.read(length - len(prefix))
        return unmunge(prefix) + rest if prefix else rest

    def close(self):
        self.fh.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["list", "extract", "cat"])
    ap.add_argument("archive")
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--only", default="", help="через запятую: .rpyc,.rpy")
    args = ap.parse_args()

    rpa = Rpa(args.archive)
    if args.cmd == "list":
        for name in sorted(rpa.index):
            off, length, prefix = rpa.index[name]
            print(f"{length:10d}  {name}")
        return

    if args.cmd == "cat":
        if args.arg not in rpa.index:
            raise SystemExit(f"нет файла {args.arg}")
        sys.stdout.buffer.write(rpa.read(args.arg))
        return

    out_dir = args.arg
    if not out_dir:
        raise SystemExit("нужен out_dir")
    only = tuple(x.strip() for x in args.only.split(",") if x.strip())
    n = 0
    total = 0
    for name in sorted(rpa.index):
        if only and not name.endswith(only):
            continue
        # защита от path traversal
        rel = name.replace("\\", "/").lstrip("/")
        if ".." in rel.split("/"):
            continue
        dst = os.path.join(out_dir, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        data = rpa.read(name)
        with open(dst, "wb") as f:
            f.write(data)
        n += 1
        total += len(data)
    print(f"извлечено {n} файлов, {total / 1048576:.1f} МиБ -> {out_dir}")


if __name__ == "__main__":
    main()
