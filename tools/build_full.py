#!/usr/bin/env python3
"""Сборка полного сценария Tiny Bunny (дни 1-5) в один film.txt и общий набор ассетов.

Каждый день компилируется tools/build_slice.py в отдельный каталог, затем
события склеиваются, номера кадров и адреса переходов пересчитываются, а
междневные переходы (jump day_2, day_3, d4_begin, day_5) разрешаются в общую
таблицу меток.

Примеры:
  python3 tools/build_full.py --build --no-render --out /tmp/full_test
  python3 tools/build_full.py --build --out build/sd/3ds/tinybunny3ds
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
DAYS_DIR = BUILD / "days"
DEFAULT_OUT = ROOT / "build/sd/3ds/tinybunny3ds"


def run_day_build(day: int, out_dir: Path, no_render: bool) -> None:
    env = os.environ.copy()
    env["TB_DAY"] = str(day)
    env["TB_OUT"] = str(out_dir)
    env["TB_CROSS"] = "1"
    if no_render:
        env["TB_NO_RENDER"] = "1"
    else:
        env.pop("TB_NO_RENDER", None)
    out_dir.mkdir(parents=True, exist_ok=True)
    log = out_dir.parent / f"day{day}.log"
    with log.open("w", encoding="utf-8") as lf:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "tools/build_slice.py")],
            env=env, stdout=lf, stderr=subprocess.STDOUT,
        )
    if proc.returncode != 0:
        print(f"Ошибка сборки дня {day}, см. {log}")
        print("\n".join(log.read_text(encoding="utf-8", errors="ignore").splitlines()[-20:]))
        raise SystemExit(proc.returncode)
    print(f"День {day}: собран ({'без рендера' if no_render else 'с рендером'})")


def run_en_day_build(day: int, out_dir: Path, days_root: Path) -> None:
    """Компилирует английский день без рендера кадров (кадры общие с русскими)."""
    env = os.environ.copy()
    env["TB_DAY"] = str(day)
    env["TB_OUT"] = str(out_dir)
    env["TB_CROSS"] = "1"
    env["TB_NO_RENDER"] = "1"
    env["TB_LANG"] = "en"
    env["TB_STRINGS"] = str(BUILD / "en_strings.json")
    env["TB_SCENE"] = str(BUILD / "en_scripts/scene" / f"scene_day_{day}.rpy")
    env["TB_UTIL"] = "1"
    if day == 1:
        env["TB_SLICE_DAY1"] = "1"
    out_dir.mkdir(parents=True, exist_ok=True)
    log = out_dir.parent / f"day{day}.log"
    with log.open("w", encoding="utf-8") as lf:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "tools/build_slice.py")],
            env=env, stdout=lf, stderr=subprocess.STDOUT,
        )
    if proc.returncode != 0:
        print(f"Ошибка сборки EN дня {day}, см. {log}")
        print("\n".join(log.read_text(encoding="utf-8", errors="ignore").splitlines()[-20:]))
        raise SystemExit(proc.returncode)
    print(f"EN день {day}: собран")


def prepare_en() -> None:
    script = ROOT / "tools/prepare_en.py"
    if not script.exists():
        return
    proc = subprocess.run([sys.executable, str(script)])
    if proc.returncode != 0:
        raise SystemExit("prepare_en.py завершился с ошибкой")


def validate_en_frames(ru_dirs, en_dirs) -> None:
    """Проверяет, что английский сценарий использует те же номера/порядок кадров."""
    for day in range(1, 6):
        rp = ru_dirs[day] / "film.txt"
        ep = en_dirs[day] / "film.txt"
        if not rp.exists() or not ep.exists():
            continue
        rf = [l for l in rp.read_text(encoding="utf-8").splitlines() if l.startswith("FRAME\t")]
        ef = [l for l in ep.read_text(encoding="utf-8").splitlines() if l.startswith("FRAME\t")]
        if rf != ef:
            print(f"  ! EN день {day}: последовательность кадров отличается "
                  f"({len(ef)} против {len(rf)}) — английский film_en.txt может "
                  f"ссылаться на неверные кадры")
            raise SystemExit(1)


def combine(day_dirs, out_dir: Path, film_name: str = "film.txt",
            meta_name: str = "film_meta_full.json", copy_assets: bool = True,
            final_end: str = "END\tКонец истории\tСпасибо за игру!") -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    frames_out = out_dir / "frames"
    audio_out = out_dir / "audio"
    frames_out.mkdir(exist_ok=True)
    audio_out.mkdir(exist_ok=True)

    infos = []
    merged = []
    frame_total = 0
    for day in range(1, 6):
        ddir = day_dirs[day]
        meta_path = ddir / "film_meta.json"
        film_path = ddir / "film.txt"
        if not meta_path.exists() or not film_path.exists():
            raise SystemExit(f"Нет собранного дня {day} в {ddir}")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        raw_events = film_path.read_text(encoding="utf-8").splitlines()
        if raw_events and raw_events[0].startswith("FILM1"):
            raw_events = raw_events[1:]
        base_event = len(merged)
        base_frame = frame_total
        info = {
            "day": day,
            "dir": ddir,
            "meta": meta,
            "base_event": base_event,
            "base_frame": base_frame,
            "labels": {k: base_event + int(v) for k, v in meta.get("labels", {}).items()},
        }
        infos.append(info)

        for line in raw_events:
            if not line:
                continue
            parts = line.split("\t")
            typ = parts[0]
            if typ == "END":
                continue
            if typ == "FRAME" and len(parts) >= 2:
                parts[1] = str(int(parts[1]) + base_frame)
                merged.append("\t".join(parts))
            elif typ in ("GOTO", "JFALSE", "CALL") and len(parts) >= 2:
                tgt = parts[1]
                if tgt.startswith("__CROSS__"):
                    # оставляем маркер, разрешим после сбора всех меток
                    merged.append("\t".join(parts))
                else:
                    parts[1] = str(int(tgt) + base_event)
                    merged.append("\t".join(parts))
            elif typ == "OPT" and len(parts) >= 4:
                try:
                    parts[2] = str(int(parts[2]) + base_event)
                except ValueError:
                    pass
                merged.append("\t".join(parts))
            elif typ == "MINI" and len(parts) >= 5:
                try:
                    cfg = parts[4].split(",")
                    for pos in (4, 5, 6):
                        if pos < len(cfg) and int(cfg[pos]) >= 0:
                            cfg[pos] = str(int(cfg[pos]) + base_event)
                    parts[4] = ",".join(cfg)
                except Exception:
                    pass
                merged.append("\t".join(parts))
            elif typ == "PHONE" and len(parts) >= 2:
                try:
                    if int(parts[1]) >= 0:
                        parts[1] = str(int(parts[1]) + base_event)
                except ValueError:
                    pass
                merged.append("\t".join(parts))
            elif typ == "PHONE_NUM" and len(parts) >= 3:
                try:
                    parts[2] = str(int(parts[2]) + base_event)
                except ValueError:
                    pass
                merged.append("\t".join(parts))
            else:
                merged.append(line)
        frame_total += int(meta.get("frame_count", 0))

    day_info = {info["day"]: info for info in infos}

    # Разрешение междневных переходов __CROSS__<день>__<метка>
    cross_count = 0
    for i, line in enumerate(merged):
        parts = line.split("\t")
        if parts[0] in ("GOTO", "JFALSE", "CALL") and len(parts) >= 2 and parts[1].startswith("__CROSS__"):
            spec = parts[1][len("__CROSS__"):]
            if "__" in spec:
                day_s, label = spec.split("__", 1)
                try:
                    tday = int(day_s)
                except ValueError:
                    tday = 0
                tgt = None
                if tday in day_info:
                    tgt = day_info[tday]["labels"].get(label)
                    if tgt is None:
                        # переход на начало дня, если точной метки нет
                        tgt = day_info[tday]["base_event"]
                if tgt is None:
                    print(f"  ! не разрешён переход {parts[1]}, остаёмся на месте")
                    tgt = i + 1
                parts[1] = str(tgt)
                merged[i] = "\t".join(parts)
                cross_count += 1

    merged.append(final_end)
    (out_dir / film_name).write_text("\n".join(["FILM1"] + merged) + "\n", encoding="utf-8")
    print(f"Итог ({film_name}): событий {len(merged)}, кадров {frame_total}, "
          f"междневных переходов {cross_count}")

    if not copy_assets:
        full_meta = {
            "frames": frame_total,
            "events": len(merged),
            "days": {
                str(info["day"]): {
                    "base_event": info["base_event"],
                    "base_frame": info["base_frame"],
                    "labels": info["labels"],
                }
                for info in infos
            },
        }
        (out_dir / meta_name).write_text(json.dumps(full_meta, ensure_ascii=False, indent=1),
                                         encoding="utf-8")
        return

    # Перенос кадров (если они отрендерены)
    copied_frames = 0
    for info in infos:
        src_dir = info["dir"] / "frames"
        if not src_dir.is_dir():
            continue
        meta = info["meta"]
        for fid in range(int(meta.get("frame_count", 0))):
            src = src_dir / f"f{fid:03d}.t3x"
            if not src.exists():
                continue
            new_id = info["base_frame"] + fid
            bucket = frames_out / f"{new_id // 100:03d}"
            bucket.mkdir(parents=True, exist_ok=True)
            dst = bucket / f"f{new_id:04d}.t3x"
            shutil.copy2(src, dst)
            copied_frames += 1
    if copied_frames:
        print(f"Кадров скопировано: {copied_frames}")

    # Перенос аудио (объединение по относительным путям)
    copied_audio = 0
    seen_rel = set()
    for info in infos:
        src_dir = info["dir"] / "audio"
        if not src_dir.is_dir():
            continue
        for src in src_dir.rglob("*"):
            if not src.is_file():
                continue
            rel = src.relative_to(src_dir)
            rels = str(rel)
            if rels in seen_rel:
                continue
            seen_rel.add(rels)
            dst = audio_out / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied_audio += 1
    if copied_audio:
        print(f"Аудиофайлов скопировано: {copied_audio}")

    # Шрифт
    for info in infos:
        for name in ("font_atlas.t3x", "font.bin"):
            src = info["dir"] / name
            if src.exists() and not (out_dir / name).exists():
                shutil.copy2(src, out_dir / name)
                break

    # UI в стиле оригинала: фон меню, нижняя панель, кисть, шрифт razor_k, музыка
    ui_script = ROOT / "tools/build_ui.py"
    if ui_script.exists():
        try:
            subprocess.run([sys.executable, str(ui_script), "--out", str(out_dir)], check=True)
        except subprocess.CalledProcessError as e:
            print(f"  ! не удалось собрать UI-ассеты: {e}")

    full_meta = {
        "frames": frame_total,
        "events": len(merged),
        "days": {
            str(info["day"]): {
                "base_event": info["base_event"],
                "base_frame": info["base_frame"],
                "labels": info["labels"],
            }
            for info in infos
        },
    }
    (out_dir / "film_meta_full.json").write_text(json.dumps(full_meta, ensure_ascii=False, indent=1),
                                                  encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true", help="пересобрать дни перед объединением")
    ap.add_argument("--no-render", action="store_true", help="только сценарий, без кадров и аудио")
    ap.add_argument("--days-dir", default=str(DAYS_DIR))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--days", default="1,2,3,4,5")
    ap.add_argument("--lang", choices=("ru", "en", "both"), default="both",
                    help="какие сценарии собирать (ru, en или оба)")
    args = ap.parse_args()

    days = [int(x) for x in args.days.split(",") if x.strip()]
    days_root = Path(args.days_dir)
    day_dirs = {d: days_root / f"day{d}" for d in range(1, 6)}
    out_dir = Path(args.out)
    if args.lang in ("ru", "both"):
        if args.build:
            for d in days:
                run_day_build(d, day_dirs[d], args.no_render)
        combine(day_dirs, out_dir)

    if args.lang in ("en", "both"):
        if args.build:
            prepare_en()
        en_root = BUILD / "days_en"
        en_dirs = {d: en_root / f"day{d}" for d in range(1, 6)}
        if args.build:
            for d in days:
                run_en_day_build(d, en_dirs[d], en_root)
        if all((en_dirs[d] / "film.txt").exists() for d in range(1, 6)):
            if all((day_dirs[d] / "film.txt").exists() for d in range(1, 6)):
                validate_en_frames(day_dirs, en_dirs)
            combine(en_dirs, out_dir, film_name="film_en.txt",
                    meta_name="film_en_meta_full.json", copy_assets=False,
                    final_end="END\tEnd of Story\tThanks for playing!")
        else:
            print("EN дни не собраны — пропускаю film_en.txt")


if __name__ == "__main__":
    main()
