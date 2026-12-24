#!/usr/bin/env python3
"""Допереводит строки английского сценария, отсутствующие в tl/english.

Читает уже собранные build/days_en/day*/film.txt, находит строки с
кириллицей в TEXT/MENU/OPT/CHOICE/WAIT/END и переводит их через публичный
endpoint Google Translate (нужна сеть). Результат сохраняется в
recon/rpyc/en_extra_en.json (игнорируется git, содержит игровые строки).

После запуска пересоберите английский сценарий:
  python3 tools/build_full.py --build --lang en
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "recon/rpyc/en_extra_en.json"


def has_cyr(s: str) -> bool:
    return any("\u0400" <= c <= "\u04ff" for c in s)


def collect() -> list[str]:
    found = collections.Counter()
    for day in range(1, 6):
        p = ROOT / f"build/days_en/day{day}/film.txt"
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = line.split("\t")
            if not parts:
                continue
            typ = parts[0]
            if typ == "TEXT":
                for s in parts[2:3]:
                    if has_cyr(s):
                        found[s] += 1
            elif typ == "OPT":
                if len(parts) > 1 and has_cyr(parts[1]):
                    found[parts[1]] += 1
            elif typ == "MINI":
                for s in parts[2:4]:
                    if has_cyr(s):
                        found[s] += 1
            elif typ in ("MENU", "CHOICE", "WAIT", "END"):
                if len(parts) > 1 and has_cyr(parts[1]):
                    found[parts[1]] += 1
    return [k for k, _ in found.most_common()]


def protect(s: str):
    toks: list[str] = []

    def repl(m):
        toks.append(m.group(0))
        return f" \u27e6{len(toks) - 1}\u27e7 "

    s = re.sub(r"\[[A-Za-z0-9_]+\]|\{[^}]*\}|\\n", repl, s)
    return s, toks


def restore(s: str, toks: list[str]) -> str:
    for i, t in enumerate(toks):
        s = re.sub(r"\s*\u27e6\s*" + str(i) + r"\s*\u27e7\s*", lambda m, t=t: " " + t + " ", s)
    return s


def gtranslate(s: str) -> str:
    src, toks = protect(s)
    url = ("https://translate.googleapis.com/translate_a/single"
           "?client=gtx&sl=ru&tl=en&dt=t&q=" + urllib.parse.quote(src))
    for attempt in range(4):
        try:
            data = json.loads(urllib.request.urlopen(url, timeout=15).read().decode())
            out = "".join(seg[0] for seg in data[0])
            out = restore(out, toks)
            out = re.sub(r"\s+([,.;:!?])", r"\1", out)
            out = out.replace("\n", "\\n").strip()
            return out
        except Exception:
            time.sleep(1.5 * (attempt + 1))
    return s


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="перевести даже уже сохранённые строки")
    args = ap.parse_args()
    keys = collect()
    if not keys:
        print("Кириллических строк в build/days_en не найдено")
        return
    result = {}
    if OUT.exists() and not args.force:
        try:
            result = json.loads(OUT.read_text(encoding="utf-8"))
        except Exception:
            result = {}
    todo = [k for k in keys if args.force or k not in result]
    print(f"Найдено строк: {len(keys)}, к переводу: {len(todo)}")
    for i, k in enumerate(todo, 1):
        letters = [c for c in k if c.isalpha()]
        is_upper = bool(letters) and all(not c.islower() for c in letters)
        tr = gtranslate(k)
        if is_upper:
            tr = tr.upper()
        # латинские двойники, случайно оставшиеся в английском тексте
        tr = "".join({"а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "і": "i"}.get(c, c)
                     for c in tr)
        result[k] = tr
        if i % 20 == 0 or i == len(todo):
            print(f"  {i}/{len(todo)}")
            OUT.parent.mkdir(parents=True, exist_ok=True)
            OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Сохранено в {OUT}")
    print("Теперь: python3 tools/prepare_en.py && python3 tools/build_full.py --build --lang en")


if __name__ == "__main__":
    main()
