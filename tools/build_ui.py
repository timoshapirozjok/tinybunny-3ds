#!/usr/bin/env python3
"""Сборка UI-ассетов в стиле оригинала для SD-пакета Tiny Bunny 3DS.

Создаёт:
  ui/menu_bg.t3x       — фон главного меню 400x225 (из оригинальных слоёв);
  ui/bottom_bg.t3x     — фон нижнего экрана 320x240 (тёмная каменная панель);
  ui/dialog_panel.t3x  — панель диалога 388x72 (из interface/panel3.png);
  ui/plaska.t3x        — белая кисть-подсветка выбранного пункта;
  font_ui.bin / font_ui_atlas.t3x — шрифт интерфейса razor_k.ttf;
  audio/music/Menu_Tiny_Bunny.ogg и звуки меню.
"""
from __future__ import annotations

import argparse
import io
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from rpa import Rpa  # noqa: E402

STEAM_DATA = Path.home() / ".local/share/Steam/steamapps/common/TinyBunny"
ARCHIVE = STEAM_DATA / "game/archive.rpa"
TEX3DS = os.environ.get("TEX3DS") or shutil.which("tex3ds") or "/opt/devkitpro/tools/bin/tex3ds"


def load_rgba(rpa: Rpa, ci: dict, name: str) -> Image.Image:
    key = ci.get(name.lower())
    if not key:
        key = ci.get(("images/" + name).lower())
    if not key:
        raise KeyError(name)
    return Image.open(io.BytesIO(rpa.read(key))).convert("RGBA")


def make_t3x(png: Path, out: Path, fmt: str) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([TEX3DS, "-f", fmt, "-o", str(out), str(png)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def build_menu_bg(rpa: Rpa, ci: dict, tmp: Path, out: Path) -> None:
    W, H = 1920, 1080
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    base = load_rgba(rpa, ci, "interface/main_meny/meny00.jpg")
    canvas.alpha_composite(base, (0, 0))
    for fog_name, alpha in (("interface/main_meny/meny_002.png", 0.35),
                            ("interface/main_meny/meny_001.png", 0.35)):
        try:
            fog = load_rgba(rpa, ci, fog_name).crop((0, 0, W, H))
            a = fog.getchannel("A").point(lambda v, al=alpha: int(v * al))
            fog.putalpha(a)
            canvas = Image.alpha_composite(canvas, fog)
        except KeyError:
            pass
    try:
        fg = load_rgba(rpa, ci, "interface/main_meny/01.png")
        if fg.size != (W, H):
            fg = fg.resize((W, H), Image.LANCZOS)
        canvas = Image.alpha_composite(canvas, fg)
    except KeyError:
        pass
    canvas = ImageEnhance.Brightness(canvas.convert("RGB")).enhance(0.55).convert("RGBA")
    bg = canvas.resize((400, 225), Image.LANCZOS)

    # Слева — оригинальная иконка зайчика в рамке, справа — оригинальный логотип.
    try:
        icon = load_rgba(rpa, ci, "gui/window_icon.png").convert("RGBA").resize((96, 96), Image.LANCZOS)
        mask = Image.new("L", (96, 96), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, 95, 95], radius=12, fill=255)
        bd = ImageDraw.Draw(bg)
        bd.rounded_rectangle([21, 64, 118, 161], radius=13, fill=(8, 10, 16, 190),
                             outline=(210, 214, 224, 200), width=1)
        bg.alpha_composite(Image.composite(icon, Image.new("RGBA", (96, 96), (0, 0, 0, 0)), mask),
                           (22, 65))
    except KeyError:
        pass

    variants = [("menu_bg.t3x", "interface/main_meny/logo.png"),
                ("menu_bg_en.t3x", "interface/main_meny/logo_en.png")]
    for fname, logo_name in variants:
        im = bg.copy()
        try:
            logo = load_rgba(rpa, ci, logo_name)
            lw, lh = logo.size
            scale = min(190.0 / lw, 62.0 / lh)
            nw, nh = max(1, int(lw * scale)), max(1, int(lh * scale))
            lg = logo.resize((nw, nh), Image.LANCZOS)
            lx = 130 + (250 - nw) // 2
            ly = 70 + (96 - nh) // 2
            sh = Image.new("RGBA", (nw, nh), (0, 0, 0, 0))
            sh.putalpha(lg.getchannel("A").point(lambda v: int(v * 0.75)))
            im.alpha_composite(sh, (lx + 2, ly + 2))
            im.alpha_composite(lg, (lx, ly))
        except KeyError:
            pass
        png = tmp / fname.replace(".t3x", ".png")
        im.convert("RGB").save(png)
        make_t3x(png, out / "ui" / fname, "rgb565")


def build_bottom_bg(rpa: Rpa, ci: dict, tmp: Path, out: Path) -> None:
    panel = load_rgba(rpa, ci, "interface/panel3.png")
    bg = ImageOps.fit(panel, (320, 240), method=Image.LANCZOS, centering=(0.5, 0.5)).convert("L").convert("RGB")
    bg = ImageEnhance.Brightness(bg).enhance(0.45)
    bg = ImageEnhance.Contrast(bg).enhance(1.1)
    # затемнение к краям, как в оригинальных панелях
    mask = Image.new("L", (320, 240), 0)
    d = ImageDraw.Draw(mask)
    for y in range(240):
        val = int(40 + 90 * abs(y - 120) / 120)
        d.line([(0, y), (320, y)], fill=val)
    dark = Image.new("RGB", (320, 240), (4, 6, 10))
    bg = Image.composite(bg, dark, mask)
    png = tmp / "bottom_bg.png"
    bg.save(png)
    make_t3x(png, out / "ui/bottom_bg.t3x", "rgb565")


def build_dialog_panel(rpa: Rpa, ci: dict, tmp: Path, out: Path) -> None:
    try:
        panel = load_rgba(rpa, ci, "interface/panel3.png")
    except KeyError:
        return
    panel = ImageOps.fit(panel, (388, 72), method=Image.LANCZOS, centering=(0.5, 0.5))
    panel = panel.convert("L").convert("RGB")
    panel = ImageEnhance.Brightness(panel).enhance(0.66)
    png = tmp / "dialog_panel.png"
    panel.convert("RGB").save(png)
    make_t3x(png, out / "ui/dialog_panel.t3x", "rgb565")


def build_plaska(rpa: Rpa, ci: dict, tmp: Path, out: Path) -> None:
    try:
        brush = load_rgba(rpa, ci, "interface/main_meny/plaska.png")
    except KeyError:
        return
    brush = brush.resize((272, 34), Image.LANCZOS)
    png = tmp / "plaska.png"
    brush.save(png)
    make_t3x(png, out / "ui/plaska.t3x", "rgba8888")


def build_ui_font(rpa: Rpa, ci: dict, tmp: Path, out: Path) -> None:
    key = ci.get("font/razor_k.ttf")
    if not key:
        return
    data = rpa.read(key)
    f = ImageFont.truetype(io.BytesIO(data), 19)
    chars = [chr(cp) for cp in range(0x20, 0x7F)]
    chars += [chr(cp) for cp in range(0x0400, 0x0500)]
    for ch in "—–…«»„“”‘’№•":
        if ch not in chars:
            chars.append(ch)
    glyphs = []
    for ch in chars:
        try:
            adv = f.getlength(ch)
            bbox = f.getbbox(ch)
        except Exception:
            continue
        glyphs.append((ord(ch), ch, adv, bbox))
    pad = 2
    atlas_w = 512
    x = pad
    y = pad
    row_h = 0
    placed = []
    for cp, ch, adv, bbox in glyphs:
        w = max(1, bbox[2] - bbox[0]) if bbox else 1
        h = max(1, bbox[3] - bbox[1]) if bbox else 1
        gw = w + pad
        gh = h + pad
        if x + gw + pad > atlas_w:
            x = pad
            y += row_h + pad
            row_h = 0
        placed.append((cp, ch, adv, bbox, x, y, w, h))
        x += gw
        row_h = max(row_h, gh)
    atlas_h = 1
    while atlas_h < y + row_h + pad:
        atlas_h *= 2
    atlas = Image.new("RGBA", (atlas_w, atlas_h), (255, 255, 255, 0))
    meta = []
    for cp, ch, adv, bbox, gx, gy, w, h in placed:
        if bbox and ch != " ":
            bx0, by0, bx1, by1 = bbox
            gtmp = Image.new("L", (max(1, bx1 - bx0), max(1, by1 - by0)), 0)
            td = ImageDraw.Draw(gtmp)
            td.text((-bx0, -by0), ch, font=f, fill=255)
            rgba = Image.new("RGBA", gtmp.size, (255, 255, 255, 0))
            rgba.putalpha(gtmp)
            atlas.alpha_composite(rgba, dest=(gx, gy))
        meta.append((cp, gx, gy, w, h, bbox[0] if bbox else 0, bbox[1] if bbox else 0, int(round(adv))))
    png = tmp / "font_ui_atlas.png"
    atlas.save(png)
    make_t3x(png, out / "font_ui_atlas.t3x", "rgba8888")
    buf = bytearray()
    buf += struct.pack("<HHH", atlas_w, atlas_h, len(meta))
    for cp, gx, gy, w, h, xoff, yoff, adv in meta:
        buf += struct.pack("<IHHHHhhhH", cp, gx, gy, w, h, xoff, yoff, adv, 0)
    (out / "font_ui.bin").write_bytes(bytes(buf))


def build_minigame_assets(rpa: Rpa, ci: dict, tmp: Path, out: Path) -> None:
    """Фоны мини-игр из оригинальных ресурсов (400x225)."""
    def fit_layer(name: str, size=(400, 225), cover=True):
        img = load_rgba(rpa, ci, name)
        if cover:
            return ImageOps.fit(img, size, method=Image.LANCZOS, centering=(0.5, 0.5))
        im = img.copy()
        im.thumbnail(size, Image.LANCZOS)
        return im

    def save_sheet(canvas: Image.Image, fname: str, fmt="rgb565"):
        png = tmp / (fname + ".png")
        canvas.convert("RGB").save(png)
        make_t3x(png, out / "ui" / (fname + ".t3x"), fmt)

    def composite(names, out_name, size=(400, 225)):
        canvas = Image.new("RGBA", size, (0, 0, 0, 255))
        for nm in names:
            try:
                layer = fit_layer(nm, size)
            except KeyError:
                continue
            canvas = Image.alpha_composite(canvas, layer)
        save_sheet(canvas, out_name)

    composite(["images/minigame/case/bg.png", "images/minigame/case/fg.png"], "mini_case")
    # папка-улика (отдельный спрайт с прозрачностью, обрезаем по альфе)
    try:
        folder = load_rgba(rpa, ci, "images/minigame/case/papka.png")
        bbox = folder.getbbox()
        if bbox:
            folder = folder.crop(bbox)
        folder.thumbnail((78, 78), Image.LANCZOS)
        canvas = Image.new("RGBA", (78, 78), (0, 0, 0, 0))
        canvas.alpha_composite(folder, ((78 - folder.width) // 2, (78 - folder.height) // 2))
        png = tmp / "mini_case_fold.png"
        canvas.save(png)
        make_t3x(png, out / "ui/mini_case_fold.t3x", "rgba8888")
    except KeyError:
        pass

    composite(["images/goosehunt/alternative/background/L_1.png",
               "images/goosehunt/alternative/background/W_1.png",
               "images/goosehunt/alternative/background/L_2.png"], "mini_goose")
    try:
        goose = fit_layer("images/goosehunt/alternative/seagull/1(1)_seagull.png", (54, 54), cover=False)
        canvas = Image.new("RGBA", (54, 54), (0, 0, 0, 0))
        canvas.alpha_composite(goose, ((54 - goose.width) // 2, (54 - goose.height) // 2))
        png = tmp / "mini_goose_spr.png"
        canvas.save(png)
        make_t3x(png, out / "ui/mini_goose_spr.t3x", "rgba8888")
    except KeyError:
        pass

    composite(["images/minigame/guitar/bg.png",
               "images/minigame/guitar/f01.png",
               "images/minigame/guitar/body.png"], "mini_guitar")
    composite(["images/minigame/stove/bg0.png",
               "images/minigame/stove/pan.png"], "mini_stove")
    save_canvas = Image.new("RGBA", (400, 225), (0, 0, 0, 255))
    for nm in ("images/minigame/sk/fon_game.png",):
        try:
            save_canvas = Image.alpha_composite(save_canvas, fit_layer(nm))
        except KeyError:
            pass
    try:
        katya = load_rgba(rpa, ci, "images/minigame/sk/katya_0.png")
        bbox = katya.getbbox()
        if bbox:
            katya = katya.crop(bbox)
        katya.thumbnail((400, 225), Image.LANCZOS)
        save_canvas.alpha_composite(katya, ((400 - katya.width) // 2, 225 - katya.height))
    except KeyError:
        pass
    save_sheet(save_canvas, "mini_save")


def copy_audio(rpa: Rpa, ci: dict, out: Path, tmp: Path, rel: str, stereo: bool, bitrate: str) -> None:
    key = ci.get(rel.lower())
    if not key:
        return
    dst = out / "audio" / rel
    if dst.exists():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    src = tmp / "src.ogg"
    src.write_bytes(rpa.read(key))
    out_tmp = tmp / "out.ogg"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src),
                    "-ac", "2" if stereo else "1", "-ar", "22050",
                    "-c:a", "libvorbis", "-b:a", bitrate, str(out_tmp)], check=True)
    shutil.copyfile(out_tmp, dst)
    try:
        out_tmp.unlink()
    except Exception:
        pass


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "build/sd/3ds/tinybunny3ds"))
    args = ap.parse_args()
    out = Path(args.out)
    if not ARCHIVE.exists():
        raise SystemExit("Не найден archive.rpa лицензионной копии игры")
    rpa = Rpa(str(ARCHIVE))
    ci = {k.lower(): k for k in rpa.index}
    with tempfile.TemporaryDirectory(prefix="tb_ui_") as td:
        tmp = Path(td)
        build_menu_bg(rpa, ci, tmp, out)
        build_bottom_bg(rpa, ci, tmp, out)
        build_dialog_panel(rpa, ci, tmp, out)
        build_plaska(rpa, ci, tmp, out)
        build_minigame_assets(rpa, ci, tmp, out)
        build_ui_font(rpa, ci, tmp, out)
        copy_audio(rpa, ci, out, tmp, "music/Menu_Tiny_Bunny.ogg", True, "48k")
        copy_audio(rpa, ci, out, tmp, "sounds/menu/menu-button-click-1.ogg", False, "48k")
        copy_audio(rpa, ci, out, tmp, "sounds/menu/menu-button-select-3.ogg", False, "48k")
    print(f"UI-ассеты собраны в {out}")


if __name__ == "__main__":
    main()
