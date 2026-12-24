#!/usr/bin/env python3
"""Готовит banner.png (256x128), icon.png (48x48) и silent.wav для CIA.

По умолчанию использует арт из лицензионной копии игры (только для локальной
сборки). С флагом --plain рисует нейтральную обложку без игровых материалов.
"""
from __future__ import annotations

import argparse
import io
import sys
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from rpa import Rpa  # noqa: E402

STEAM_DATA = Path.home() / ".local/share/Steam/steamapps/common/TinyBunny"
ARCHIVE = STEAM_DATA / "game/archive.rpa"


def load_rgba(rpa, ci, name):
    key = ci.get(name.lower()) or ci.get(("images/" + name).lower())
    if not key:
        raise KeyError(name)
    return Image.open(io.BytesIO(rpa.read(key))).convert("RGBA")


def make_original_art(archive: Path) -> tuple[Image.Image, Image.Image]:
    rpa = Rpa(str(archive))
    ci = rpa.index
    W, H = 1920, 1080
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    try:
        canvas.alpha_composite(load_rgba(rpa, ci, "interface/main_meny/meny00.jpg"), (0, 0))
    except Exception:
        pass
    for fog_name, alpha in (("interface/main_meny/meny_002.png", 0.35),
                            ("interface/main_meny/meny_001.png", 0.35)):
        try:
            fog = load_rgba(rpa, ci, fog_name).crop((0, 0, W, H))
            a = fog.getchannel("A").point(lambda v, al=alpha: int(v * al))
            fog.putalpha(a)
            canvas = Image.alpha_composite(canvas, fog)
        except Exception:
            pass
    try:
        fg = load_rgba(rpa, ci, "interface/main_meny/01.png")
        if fg.size != (W, H):
            fg = fg.resize((W, H), Image.LANCZOS)
        canvas = Image.alpha_composite(canvas, fg)
    except Exception:
        pass
    logo = None
    try:
        logo = load_rgba(rpa, ci, "interface/main_meny/logo.png")
        lx = int((W - logo.width) * 0.47)
        ly = int((H - logo.height) * 0.09)
        canvas.alpha_composite(logo, (lx, ly))
    except Exception:
        pass
    # 3DS banner: 256x128 (2:1), берём центральную часть 16:9 фона
    cw = H * 2
    x0 = (W - cw) // 2
    banner = canvas.crop((x0, 0, x0 + cw, H)).convert("RGB").resize((256, 128), Image.LANCZOS)
    # Иконка: логотип на тёмном фоне, иначе центр баннера
    icon = Image.new("RGBA", (48, 48), (10, 12, 18, 255))
    if logo is not None:
        lw, lh = logo.size
        scale = min(42.0 / lw, 42.0 / lh)
        nw, nh = max(1, int(lw * scale)), max(1, int(lh * scale))
        lg = logo.resize((nw, nh), Image.LANCZOS)
        icon.alpha_composite(lg, ((48 - nw) // 2, (48 - nh) // 2))
    else:
        icon = ImageOps.fit(canvas.convert("RGB"), (48, 48), method=Image.LANCZOS).convert("RGBA")
    return banner, icon.convert("RGB")


def make_plain_art() -> tuple[Image.Image, Image.Image]:
    def draw_bg(w, h, title_size):
        im = Image.new("RGB", (w, h), (10, 12, 18))
        d = ImageDraw.Draw(im)
        for y in range(h):
            k = y / max(1, h - 1)
            d.line([(0, y), (w, y)], fill=(int(12 + 18 * k), int(16 + 22 * k), int(26 + 30 * k)))
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", title_size)
        except Exception:
            font = ImageFont.load_default()
        text = "TINY BUNNY"
        box = d.textbbox((0, 0), text, font=font)
        tw, th = box[2] - box[0], box[3] - box[1]
        d.text(((w - tw) / 2, (h - th) / 2 - box[1]), text, font=font, fill=(235, 238, 245))
        return im
    banner = draw_bg(256, 128, 22)
    icon = draw_bg(48, 48, 7)
    return banner, icon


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
            print("CIA-ассеты: используются материалы лицензионной копии")
        except Exception as e:
            print(f"  ! не удалось использовать арт из архива: {e}")
    if banner is None:
        banner, icon = make_plain_art()
        print("CIA-ассеты: нейтральная обложка")
    banner.save(out / "banner.png")
    icon.save(out / "icon.png")
    write_silent_wav(out / "silent.wav")


if __name__ == "__main__":
    main()
