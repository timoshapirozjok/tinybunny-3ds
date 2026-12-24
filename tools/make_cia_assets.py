#!/usr/bin/env python3
"""Готовит banner.png (256x128), icon.png (48x48) и silent.wav для CIA.

Локально (по умолчанию) использует иконку и логотип из лицензионной копии
игры: аватарка как у оригинала, на баннере слева иконка зайчика, справа
название. С флагом --plain рисует собственную нейтральную иконку/баннер без
игровых материалов (для публичной CI-сборки).
"""
from __future__ import annotations

import argparse
import io
import sys
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from rpa import Rpa  # noqa: E402

STEAM_DATA = Path.home() / ".local/share/Steam/steamapps/common/TinyBunny"
ARCHIVE = STEAM_DATA / "game/archive.rpa"


def find_font(size: int, bold: bool = True) -> ImageFont.ImageFont:
    names = [
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
        "LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf",
    ]
    dirs = [
        "/usr/share/fonts/TTF",
        "/usr/share/fonts/truetype/dejavu",
        "/usr/share/fonts/truetype/liberation",
        "/usr/share/fonts",
    ]
    for d in dirs:
        for n in names:
            p = Path(d) / n
            if p.exists():
                try:
                    return ImageFont.truetype(str(p), size)
                except Exception:
                    pass
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def load_rgba(rpa, ci, name: str) -> Image.Image:
    key = ci.get(name.lower()) or ci.get(("images/" + name).lower()) or name
    return Image.open(io.BytesIO(rpa.read(key))).convert("RGBA")


def rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1],
                                        radius=radius, fill=255)
    return m


def make_original_art(archive: Path) -> tuple[Image.Image, Image.Image]:
    rpa = Rpa(str(archive))
    ci = {k.lower(): k for k in rpa.index}
    # Оригинальная иконка игры (чёрная морда зайчика) — как аватарка CIA.
    icon_src = load_rgba(rpa, ci, "gui/window_icon.png").convert("RGB")
    icon = icon_src.resize((48, 48), Image.LANCZOS)
    # Фон баннера — оригинальный арт главного меню, затемнённый.
    bg = load_rgba(rpa, ci, "images/interface/main_meny/meny00.jpg").convert("RGB")
    W, H = bg.size
    cw = H * 2
    x0 = (W - cw) // 2
    banner = bg.crop((x0, 0, x0 + cw, H)).resize((256, 128), Image.LANCZOS)
    banner = ImageEnhance.Brightness(banner).enhance(0.58)
    banner = ImageEnhance.Contrast(banner).enhance(1.08)
    # Лёгкая тёмная виньетка для читаемости названия.
    veil = Image.new("RGBA", (256, 128), (0, 0, 0, 0))
    vd = ImageDraw.Draw(veil)
    for x in range(256):
        a = int(150 * (x / 255.0) ** 1.4)
        vd.line([(x, 0), (x, 128)], fill=(4, 6, 10, a))
    banner = Image.alpha_composite(banner.convert("RGBA"), veil)
    # Слева — иконка зайчика в рамке.
    bi = icon_src.resize((80, 80), Image.LANCZOS).convert("RGBA")
    mask = rounded_mask((80, 80), 10)
    bd = ImageDraw.Draw(banner)
    bd.rounded_rectangle([11, 23, 93, 105], radius=11, fill=(10, 12, 18, 190),
                         outline=(210, 214, 224, 190), width=1)
    banner.paste(bi, (12, 24), Image.composite(bi, Image.new("RGBA", (80, 80), (0, 0, 0, 0)), mask))
    # Справа — оригинальный логотип Tiny Bunny.
    try:
        logo = load_rgba(rpa, ci, "images/interface/main_meny/logo_en.png")
        lw, lh = logo.size
        scale = min(140.0 / lw, 48.0 / lh)
        nw, nh = max(1, int(lw * scale)), max(1, int(lh * scale))
        lg = logo.resize((nw, nh), Image.LANCZOS)
        # белый логотип с лёгкой тенью
        lx = 102 + (146 - nw) // 2
        ly = 38 + (48 - nh) // 2
        sh = Image.new("RGBA", (nw, nh), (0, 0, 0, 0))
        sh.putalpha(lg.getchannel("A").point(lambda v: int(v * 0.75)))
        banner.alpha_composite(sh, (lx + 1, ly + 2))
        banner.alpha_composite(lg, (lx, ly))
    except Exception:
        pass
    d = ImageDraw.Draw(banner)
    f = find_font(10, bold=True)
    txt = "NINTENDO 3DS"
    box = d.textbbox((0, 0), txt, font=f)
    tw = box[2] - box[0]
    d.text((102 + (146 - tw) // 2, 91), txt, font=f, fill=(218, 222, 232, 235))
    return banner.convert("RGB"), icon


def _draw_bunny(size: int) -> Image.Image:
    """Собственная нейтральная иконка-зайчик (не копия игрового арта)."""
    s = 4
    S = size * s
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    # фон
    for y in range(S):
        k = y / max(1, S - 1)
        d.line([(0, y), (S, y)], fill=(int(13 + 14 * k), int(17 + 18 * k), int(27 + 26 * k), 255))
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=S // 6, outline=(185, 190, 205, 255), width=max(2, S // 32))
    col = (232, 234, 242, 255)
    cx = S // 2
    # уши
    d.polygon([(cx - int(S * .23), int(S * .43)), (cx - int(S * .25), int(S * .10)),
               (cx - int(S * .13), int(S * .06)), (cx - int(S * .06), int(S * .42))], fill=col)
    d.polygon([(cx + int(S * .23), int(S * .43)), (cx + int(S * .25), int(S * .10)),
               (cx + int(S * .13), int(S * .06)), (cx + int(S * .06), int(S * .42))], fill=col)
    # голова
    d.ellipse([cx - int(S * .30), int(S * .34), cx + int(S * .30), int(S * .86)], fill=col)
    # глаза
    eye = (14, 16, 24, 255)
    d.ellipse([cx - int(S * .19), int(S * .49), cx - int(S * .08), int(S * .60)], fill=eye)
    d.ellipse([cx + int(S * .08), int(S * .49), cx + int(S * .19), int(S * .60)], fill=eye)
    # нос
    d.polygon([(cx - int(S * .035), int(S * .65)), (cx + int(S * .035), int(S * .65)),
               (cx, int(S * .71))], fill=(160, 70, 80, 255))
    return im.resize((size, size), Image.LANCZOS)


def make_plain_art() -> tuple[Image.Image, Image.Image]:
    icon = _draw_bunny(48)
    banner = Image.new("RGB", (256, 128), (10, 12, 18))
    d = ImageDraw.Draw(banner)
    for y in range(128):
        k = y / 127.0
        d.line([(0, y), (256, y)], fill=(int(10 + 18 * k), int(13 + 22 * k), int(21 + 30 * k)))
    bi = _draw_bunny(80).convert("RGBA")
    banner.paste(bi, (12, 24), bi)
    f1 = find_font(21, bold=True)
    f2 = find_font(10, bold=True)
    text = "TINY BUNNY"
    box = d.textbbox((0, 0), text, font=f1)
    tw, th = box[2] - box[0], box[3] - box[1]
    x = 102 + (146 - tw) // 2
    d.text((x, 34 - box[1]), text, font=f1, fill=(236, 238, 245))
    sub = "NINTENDO 3DS"
    box2 = d.textbbox((0, 0), sub, font=f2)
    sw = box2[2] - box2[0]
    d.text((102 + (146 - sw) // 2, 76), sub, font=f2, fill=(190, 195, 210))
    return banner, icon.convert("RGB")


def write_silent_wav(path: Path, seconds: float = 0.5) -> None:
    rate = 22050
    n = int(rate * seconds)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * n)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "build/cia_assets"))
    ap.add_argument("--plain", action="store_true", help="без игрового арта")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    banner = icon = None
    if not args.plain and ARCHIVE.exists():
        try:
            banner, icon = make_original_art(ARCHIVE)
            print("CIA-ассеты: оригинальные иконка и логотип из вашей копии игры")
        except Exception as e:
            print(f"  ! не удалось использовать арт из архива: {e}")
    if banner is None:
        banner, icon = make_plain_art()
        print("CIA-ассеты: нейтральная иконка и баннер")
    banner.save(out / "banner.png")
    icon.save(out / "icon.png")
    write_silent_wav(out / "silent.wav")


if __name__ == "__main__":
    main()
