#!/usr/bin/env python3
"""Подготавливает английские скрипты и строки интерфейса из tl/english.

Использует декомпилятор unrpyc (tools/vendor/unrpyc) для применения
существующего английского перевода Ren'Py к базовым сценам и извлечения
таблицы строк интерфейса. Результаты кладутся в build/ (не в git).
"""
from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECON = ROOT / "recon/rpyc"
UNRPYC = ROOT / "tools/vendor/unrpyc/unrpyc.py"
OUT_SCENES = ROOT / "build/en_scripts/scene"
OUT_STRINGS = ROOT / "build/en_strings.json"


def run_unrpyc(work: Path, translate: bool) -> None:
    cmd = [sys.executable, str(UNRPYC), "-c", "-p", "1"]
    if translate:
        cmd += ["-t", "english"]
    cmd.append(str(work))
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout[-2000:])
        sys.stderr.write(proc.stderr[-2000:])
        raise SystemExit(f"unrpyc failed ({proc.returncode})")


def parse_strings(path: Path, mapping: dict) -> None:
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    in_strings = False
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if s == "translate english strings:":
            in_strings = True
            i += 1
            continue
        if in_strings and s.startswith("translate ") and s.endswith(":"):
            in_strings = False
        if in_strings and s.startswith("old "):
            mo = re.match(r'^old\s+(".*")$', s)
            if mo:
                try:
                    old = ast.literal_eval(mo.group(1))
                except Exception:
                    old = None
                new = None
                j = i + 1
                while j < len(lines) and not lines[j].strip():
                    j += 1
                if j < len(lines):
                    mn = re.match(r'^new\s+(".*")$', lines[j].strip())
                    if mn:
                        try:
                            new = ast.literal_eval(mn.group(1))
                        except Exception:
                            new = None
                        i = j
                if old and new and new.strip():
                    mapping[old] = new
                    clean = re.sub(r"\{#[^}]*\}", "", old).strip()
                    if clean and clean not in mapping:
                        mapping[clean] = new
        i += 1


def main() -> None:
    base_scene = RECON / "scripts/scene"
    tl_scene = RECON / "tl/english/scripts/scene"
    if not base_scene.exists() or not tl_scene.exists():
        print("Английские tl-скрипты не найдены — пропускаю prepare_en")
        return
    OUT_SCENES.mkdir(parents=True, exist_ok=True)
    work_root = ROOT / "build/en_work"
    for d in range(1, 6):
        name = f"scene_day_{d}"
        base_rpyc = base_scene / f"{name}.rpyc"
        tl_rpyc = tl_scene / f"{name}.rpyc"
        if not base_rpyc.exists() or not tl_rpyc.exists():
            print(f"  ! нет rpyc для {name}, пропускаю")
            continue
        work = work_root / name
        if work.exists():
            shutil.rmtree(work)
        (work / "scripts/scene").mkdir(parents=True)
        (work / "tl/english/scripts/scene").mkdir(parents=True)
        shutil.copy2(base_rpyc, work / "scripts/scene" / f"{name}.rpyc")
        shutil.copy2(tl_rpyc, work / "tl/english/scripts/scene" / f"{name}.rpyc")
        run_unrpyc(work, translate=True)
        src = work / "scripts/scene" / f"{name}.rpy"
        if not src.exists():
            print(f"  ! не удалось получить {name}.rpy")
            continue
        shutil.copy2(src, OUT_SCENES / f"{name}.rpy")
        print(f"EN сцена: {name}")

    # Строки интерфейса/имён из tl/english
    mapping: dict[str, str] = {}
    tl_root = RECON / "tl/english"
    str_files = [
        tl_root / "common.rpyc",
        tl_root / "script.rpyc",
        tl_root / "screens.rpyc",
        tl_root / "options.rpyc",
        tl_root / "scripts/sys/sys_game_screens.rpyc",
        tl_root / "scripts/sys/selector.rpyc",
        tl_root / "scripts/sys/sys_dict_screen.rpyc",
        tl_root / "scripts/sys/gallery.rpyc",
    ]
    work_s = work_root / "strings"
    if work_s.exists():
        shutil.rmtree(work_s)
    work_s.mkdir(parents=True)
    for idx, src in enumerate(str_files):
        if not src.exists():
            continue
        dst = work_s / f"s{idx}_{src.stem}.rpyc"
        shutil.copy2(src, dst)
    if any(work_s.glob("*.rpyc")):
        run_unrpyc(work_s, translate=False)
        for rpy in sorted(work_s.glob("*.rpy")):
            parse_strings(rpy, mapping)
    # Дополнения для строк, отсутствующих в официальном tl/english
    # (локальный файл в recon/rpyc, не входит в публичный репозиторий).
    extra_path = RECON / "en_extra_en.json"
    if extra_path.exists():
        try:
            extra = json.loads(extra_path.read_text(encoding="utf-8"))
            if isinstance(extra, dict):
                for k, v in extra.items():
                    if isinstance(k, str) and isinstance(v, str) and v.strip():
                        mapping[k] = v
                print(f"EN доп. строк: {len(extra)}")
        except Exception as e:
            print(f"  ! не удалось прочитать {extra_path}: {e}")
    OUT_STRINGS.write_text(json.dumps(mapping, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"EN строк интерфейса: {len(mapping)}")


if __name__ == "__main__":
    main()
