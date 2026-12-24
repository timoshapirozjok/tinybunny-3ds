#!/usr/bin/env python3
"""Одна команда для подготовки SD-пакета из своей лицензионной копии игры.

Автоматически:
  1) находит Steam-архив Tiny Bunny (или берёт --archive);
  2) при необходимости извлекает .rpyc и декомпилирует сценарии;
  3) собирает film.txt, film_en.txt, кадры, аудио, шрифты и UI в
     build/sd/3ds/tinybunny3ds/.

Требуются Python 3 + Pillow, ffmpeg (если его нет — звук копируется из
архива без пережатия) и tex3ds из devkitPro (или переменная TEX3DS).

Пример:
  python3 tools/build_data.py
  python3 tools/build_data.py --archive "/path/to/archive.rpa"
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
RECON = ROOT / "recon/rpyc"


def find_archive() -> Path | None:
    env = os.environ.get("TINYBUNNY_ARCHIVE")
    cands: list[Path] = []
    if env:
        cands.append(Path(env).expanduser())
    home = Path.home()
    steam_roots = [
        home / ".local/share/Steam/steamapps",
        home / ".steam/steam/steamapps",
        home / ".var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps",
        home / "Library/Application Support/Steam/steamapps",
    ]
    for pf in (os.environ.get("PROGRAMFILES(X86)"), os.environ.get("PROGRAMFILES")):
        if pf:
            steam_roots.append(Path(pf) / "Steam/steamapps")
    steam_roots.append(Path("C:/Program Files (x86)/Steam/steamapps"))
    steam_roots.append(Path("C:/Program Files/Steam/steamapps"))
    for root in steam_roots:
        cands.append(root / "common/TinyBunny/game/archive.rpa")
    cands.append(ROOT / "archive.rpa")
    for c in cands:
        if c.is_file():
            return c
    return None


def need_tex3ds() -> str:
    p = os.environ.get("TEX3DS") or shutil.which("tex3ds") or "/opt/devkitpro/tools/bin/tex3ds"
    if not Path(p).is_file():
        raise SystemExit(
            "Не найден tex3ds. Установите devkitPro (devkitARM) или укажите TEX3DS=/путь/к/tex3ds"
        )
    return p


def prepare_recon(archive: Path) -> None:
    day1 = RECON / "scripts/scene/scene_day_1.rpy"
    if day1.exists():
        return
    print("Сценарии ещё не подготовлены — извлекаю из archive.rpa и декомпилирую...")
    subprocess.run([sys.executable, str(TOOLS / "recon_extract.py"), "--archive", str(archive)], check=True)
    unrpyc = TOOLS / "vendor/unrpyc/unrpyc.py"
    subprocess.run([sys.executable, str(unrpyc), "-c", "-p", "1", str(RECON)], check=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--archive", help="путь к game/archive.rpa")
    ap.add_argument("--out", default=str(ROOT / "build/sd/3ds/tinybunny3ds"))
    ap.add_argument("--jobs", type=int, default=0)
    ap.add_argument("--lang", choices=("ru", "en", "both"), default="both")
    ap.add_argument("--prepare-only", action="store_true", help="только извлечь/декомпилировать сценарии")
    args = ap.parse_args()

    try:
        import PIL  # noqa: F401
    except Exception:
        raise SystemExit("Не установлен Pillow. Выполните: python3 -m pip install pillow")
    need_tex3ds()

    archive = Path(args.archive).expanduser() if args.archive else find_archive()
    if not archive or not archive.is_file():
        raise SystemExit(
            "Не найден archive.rpa. Укажите --archive /путь/к/TinyBunny/game/archive.rpa "
            "или переменную TINYBUNNY_ARCHIVE."
        )
    print(f"Лицензионный архив: {archive}")
    prepare_recon(archive)
    if args.prepare_only:
        print("Подготовка сценариев завершена.")
        return

    env = os.environ.copy()
    if args.jobs > 0:
        env["TB_JOBS"] = str(args.jobs)
    elif "TB_JOBS" not in env:
        env["TB_JOBS"] = str(max(1, min(8, os.cpu_count() or 4)))
    cmd = [sys.executable, str(TOOLS / "build_full.py"), "--build",
           "--out", args.out, "--lang", args.lang]
    print("Запуск сборки SD-пакета...")
    subprocess.run(cmd, check=True, env=env)
    print()
    print("Готово! Скопируйте на SD-карту:")
    print(f"  {args.out}  ->  /3ds/tinybunny3ds/")
    print("  tinybunny3ds.3dsx -> /3ds/tinybunny3ds.3dsx (или установите tinybunny3ds.cia через FBI)")


if __name__ == "__main__":
    main()
