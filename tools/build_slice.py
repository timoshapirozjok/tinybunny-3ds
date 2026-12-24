#!/usr/bin/env python3
"""Сборка вертикального среза Tiny Bunny для Nintendo 3DS.

Скрипт читает декомпилированный сценарий дня 1 и лицензионный archive.rpa,
композитит кадры 400x225, готовит атлас шрифта, копирует нужное аудио
и записывает поток событий romfs/film.txt.
"""
from __future__ import annotations

import ast
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from rpa import Rpa  # noqa: E402

STEAM_DATA = Path.home() / ".local/share/Steam/steamapps/common/TinyBunny"
ARCHIVE = STEAM_DATA / "game/archive.rpa"
SCRIPT_DIR = ROOT / "recon/rpyc/scripts"
DAY1 = SCRIPT_DIR / "scene/scene_day_1.rpy"
OUT = Path(os.environ.get("TB_OUT", str(ROOT / "engine/romfs")))
FRAMES = OUT / "frames"
AUDIO = OUT / "audio"
BUILD = ROOT / "build"
SLICE_END_LINE = 1361
INTERACTIVE_START_LINE = 1362
INTERACTIVE_END_LINE = 4953

W, H = 1920, 1080
OW, OH = 400, 225

SPEAKERS = {
    "Ant": "Антон",
    "Ant_m": "",
    "Oly": "Оля",
    "Mam": "Мама",
    "Pap": "Отец",
    "Gra": "Бабушка",
    "Mil": "Милиционер",
    "Noname": "???",
    "Pol": "Полина",
    "Kate": "Катя",
    "Dic": "Диктор",
}


def _load_speakers_from_script():
    path = ROOT / "recon/rpyc/script.rpy"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8", errors="ignore")
    for line in text.splitlines():
        m = re.match(r"^\s*define\s+(\w+)\s*=\s*Character\(\s*None\b", line)
        if m:
            SPEAKERS.setdefault(m.group(1), "")
            continue
        m = re.match(r"^\s*define\s+(\w+)\s*=\s*Character\(\s*(?:_\(\s*)?(['\"])(.*?)\2", line)
        if m:
            val = m.group(3).replace("\\'", "'").replace('\\"', '"')
            SPEAKERS.setdefault(m.group(1), val)
    SPEAKERS.setdefault("Narrator_color", "")
    SPEAKERS.setdefault("Narr_color", "")
    SPEAKERS.setdefault("Narrator", "")


_load_speakers_from_script()

# ---------------------------------------------------------------------------
# Изображения: описание композиции (пути внутри images/)
# ---------------------------------------------------------------------------
# Простые полноэкранные изображения
SIMPLE = {
    "bg_win_f_0": "locate/home/in_side/1st_floor/kitchen/widow/win_f_0.jpg",
    "bg_win_f_50": "locate/home/in_side/1st_floor/kitchen/widow/win_f_50.jpg",
    "bg_win_f_100": "locate/home/in_side/1st_floor/kitchen/widow/win_f_100.jpg",
    "bg_win_f_0_1": "locate/home/in_side/1st_floor/kitchen/widow/win_f_0.jpg",
    "bg_win_f_50_1": "locate/home/in_side/1st_floor/kitchen/widow/win_f_50.jpg",
    "bg_win_f_100_1": "locate/home/in_side/1st_floor/kitchen/widow/win_f_100.jpg",
    "bg_logo3": "interface/Lang.jpg",
    "under_table": "locate/home/in_side/1st_floor/kitchen/Table_ka.jpg",
    "bg kitchen_window2": "locate/home/in_side/1st_floor/kitchen/widow/road_2.jpg",
    "grand_mather": "locate/grand_mather.jpg",
    "bg Olya_and_Owl0": "locate/home/in_side/2st_floor/olga_room/Olya_and_Owl000.jpg",
    "bg Olya_and_Owl": "locate/home/in_side/2st_floor/olga_room/Olya_and_Owl000.jpg",
    "bg_pole0": "locate/forest/pole/pole0.jpg",
    "dancing animal_on": "locate/forest/pole/tanech/p000.jpg",
    "dancing animal_off": "locate/forest/pole/tanech/p000.jpg",
    "over_dancing2": None,
    "bg_room_night1": "locate/home/in_side/2st_floor/anton_room/room_night.jpg",
    "bg_room_night2": "locate/home/in_side/2st_floor/anton_room/room_night2.jpg",
    "bg room_night_ZOOM": "locate/home/in_side/2st_floor/anton_room/night_zoom_scrimer/001.jpg",
    "bg room_night_ZOOM_2": "locate/home/in_side/2st_floor/anton_room/night_zoom_scrimer/001.jpg",
    "bg room_night_opendoor": "locate/home/in_side/2st_floor/anton_room/night_zoom_scrimer/007.jpg",
    "door open_door1": "locate/home/in_side/2st_floor/anton_room/night_zoom_scrimer/d004.png",
    "door open_door2": "locate/home/in_side/2st_floor/anton_room/night_zoom_scrimer/d005.png",
    "door open_door3": "locate/home/in_side/2st_floor/anton_room/night_zoom_scrimer/d006.png",
    "door open_door4": "locate/home/in_side/2st_floor/anton_room/night_zoom_scrimer/d007.png",
    "door open_door5": "locate/home/in_side/2st_floor/anton_room/night_zoom_scrimer/d008.png",
    "door open_door1_1": "locate/home/in_side/2st_floor/anton_room/night_zoom_scrimer/004.png",
    "door open_door1_2": "locate/home/in_side/2st_floor/anton_room/night_zoom_scrimer/004.png",
    "wolf_scrimer": "effect/wolf/scrimer2.png",
    "nightmare_klass0": "locate/school/in_side/ahaha/klass_00.jpg",
    "d4_noise": "locate/Polina/Polin_yard/noise/01.png",
    "d5_phone_bg": "locate/home/in_side/1st_floor/hall/H1/fon_preh.jpg",
    "d5_phone_off": "locate/home/in_side/1st_floor/hall/H1/prih_002.png",
    "day1_kovai_0": "locate/home/in_side/2st_floor/anton_room/Anton_kovai00.png",
    "day1_kovai_1": "locate/home/in_side/2st_floor/anton_room/Anton_kovai01.png",
    "bg Anton_kovai": "locate/home/in_side/2st_floor/anton_room/Anton_kovai00.png",
    "day3_window_bg_blur_0": "locate/home/in_side/2st_floor/anton_room/window_par/00.jpg",
    "day3_window_frame": "locate/home/in_side/2st_floor/anton_room/window_par/0000.png",
    "shtora_5": "locate/home/in_side/2st_floor/anton_room/shtora/Shtora_05.jpg",
    "day1_corpse": "locate/home/in_side/2st_floor/anton_room/Grany.png",
    "day1_ants": "locate/home/in_side/2st_floor/anton_room/Grany1.png",
    "day1_nightmare": "locate/home/in_side/2st_floor/anton_room/Grany3.png",
    "Ant_wakeup2": "locate/home/in_side/2st_floor/anton_room/wekup/wekup_001.jpg",
    "ramka": "effect/ramka/ramka4.png",
    "memory_scrimer1": "effect/memory1/field_001.jpg",
    "old_movie_001_002": "effect/old_movie/old_movie_001.png",
    "old_movie_003_004": "effect/old_movie/old_movie_003.png",
    "old_movie_intense": "effect/old_movie/old_movie_001.png",
    "owl_screem_effect": "effect/owl/Owl1.jpg",
    "bunny_nightmare_bg": "locate/home/in_side/2st_floor/anton_room/nightmare/Fon_anim/Line_01.jpg",
    "vova_foto1": "locate/home/in_side/2st_floor/olga_room/Reportash/Vov/Vova_Photo_1.png",
    "fotoboy_hand": "locate/home/in_side/1st_floor/hall/fotoboy_hand.png",
    "kitchen_book": "locate/home/in_side/1st_floor/kitchen/book.png",
    "bg house_day": "locate/home/out_side/hOUSE_fon.jpg",
}

# Полноэкранные LiveComposite/композиты: список (path, x, y) в координатах 1920x1080.
COMPOSITES = {
    "bg kitchen1_1": [
        ("locate/home/in_side/1st_floor/kitchen/kitchen_01.jpg", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/Kal_2.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/kitchen_7.png", 0, 0),
    ],
    "bg kitchen1_2": [
        ("locate/home/in_side/1st_floor/kitchen/kitchen_01.jpg", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/Kal_2.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/kitchen_7.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/kitchen_8.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/paper.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/Char.png", 0, 0),
    ],
    "kitchen ol0": [
        ("locate/home/in_side/1st_floor/kitchen/kitchen_001.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/plate.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/kasha_002.png", 0, 0),
    ],
    "kitchen ol1": [
        ("locate/home/in_side/1st_floor/kitchen/Eol1/ol001.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/kitchen_001.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/kasha_002.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/Eol1/Eol2_28.png", 0, 0),
    ],
    "kitchen ol2": [
        ("locate/home/in_side/1st_floor/kitchen/Eol2/ol002.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/kitchen_001.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/kasha_002.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/Eol1/Eol2_28.png", 0, 0),
    ],
    "kitchen ol3": [
        ("locate/home/in_side/1st_floor/kitchen/Eol3/ol003.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/kitchen_001.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/kasha_002.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/Eol1/Eol2_28.png", 0, 0),
    ],
    "kitchen_ant0": [
        ("locate/home/in_side/1st_floor/kitchen/Char.png", 0, 0),
    ],
    "kitchen_ant1_book": [
        ("locate/home/in_side/1st_floor/kitchen/book.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/A1.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/Char.png", 0, 0),
    ],
    "kitchen_ant1": [
        ("locate/home/in_side/1st_floor/kitchen/A1.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/Char.png", 0, 0),
    ],
    "kitchen_ant2_book": [
        ("locate/home/in_side/1st_floor/kitchen/book.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/A2.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/Char.png", 0, 0),
    ],
    "kitchen_ant2": [
        ("locate/home/in_side/1st_floor/kitchen/A2.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/Char.png", 0, 0),
    ],
    "kitchen_ant3": [
        ("locate/home/in_side/1st_floor/kitchen/A3.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/Char.png", 0, 0),
    ],
    "over_dancing": [
        ("locate/forest/pole/pole1.png", 0, 0),
        ("locate/forest/pole/pole2.png", 0, 0),
    ],
    "dancing animal_wolf1": [
        ("locate/forest/pole/pole0.jpg", 0, 0),
        ("locate/forest/pole/volk/Beast_0.png", 286, 233),
    ],
    "dancing2 animal_wolf2": [
        ("locate/forest/pole/volk/Beast_1.png", 286, 233),
    ],
    "bg door_police": [
        ("locate/home/in_side/1st_floor/hall/door_police.jpg", 0, 0),
        ("locate/home/in_side/1st_floor/hall/cross_01.png", 0, 0),
        ("locate/home/in_side/1st_floor/hall/yula_01.png", 0, 0),
    ],
    "bg door": [
        ("locate/home/in_side/1st_floor/hall/door.jpg", 0, 0),
        ("locate/home/in_side/1st_floor/hall/cross_02.png", 0, 0),
        ("locate/home/in_side/1st_floor/hall/yula_02.png", 0, 0),
    ],
    "bg door_open": [
        ("locate/home/in_side/1st_floor/hall/door_open.jpg", 0, 0),
        ("locate/home/in_side/1st_floor/hall/cross_01.png", 0, 0),
        ("locate/home/in_side/1st_floor/hall/yula_01.png", 0, 0),
    ],
    "polina_call_pickedup": [
        ("locate/home/in_side/1st_floor/hall/H1/fon_preh.jpg", 0, 0),
        ("locate/home/in_side/1st_floor/hall/H1/prih_004.png", 0, 0),
    ],
    "bg fotoboy_man": [
        ("locate/home/in_side/1st_floor/hall/fotoboy_fon.jpg", 0, 0),
        # fotoboy_man.png рисуется с xpos=-200, zoom=1.7, yalign=0
    ],
    "bg fotoboy_man_and": [
        ("locate/home/in_side/1st_floor/hall/fotoboy_fon.jpg", 0, 0),
    ],
    "children_in_class_rem": [
        ("locate/school/in_side/ahaha/child/klass_09.png", 0 + 900 + 685 + 605 + 820, 313),
        ("locate/school/in_side/ahaha/child/klass_08.png", 0 + 900 + 685 + 605, 263),
        ("locate/school/in_side/ahaha/child/klass_07.png", 0 + 900 + 685, 311),
        ("locate/school/in_side/ahaha/child/klass_06.png", 0 + 900, 228),
        ("locate/school/in_side/ahaha/child/klass_05.png", 0, 353),
    ],
    "children_in_class_rem2": [
        ("locate/school/in_side/ahaha/child/klass_04.png", 0 + 1010 + 960 + 1010, 143),
        ("locate/school/in_side/ahaha/child/klass_03.png", 0 + 1010 + 960, 50),
        ("locate/school/in_side/ahaha/child/klass_02.png", 0 + 1010, 0),
        ("locate/school/in_side/ahaha/child/klass_01.png", 0, 49),
    ],
}

# Дополнительные слои поверх композита: (path, x, y, zoom, xpos, ypos, yalign)
EXTRA_LAYERS = {
    "polina_call_pickedup": [
        ("locate/home/in_side/1st_floor/hall/H1/fon_preh.jpg", 0, 0),
        ("locate/home/in_side/1st_floor/hall/H1/prih_004.png", 0, 0),
    ],
    "bg fotoboy_man": [("locate/home/in_side/1st_floor/hall/fotoboy_man.png", -200, 0, 1.7, 0, 0, 0.0)],
    "bg fotoboy_man_and": [("locate/home/in_side/1st_floor/hall/fotoboy_man.png", -200, 0, 1.7, 0, 0, 0.0)],
    "bg Anton_kovai": [("locate/home/in_side/2st_floor/anton_room/Anton_kovai01.png", 0, 0, 1.0, 0, 0, 0.0)],
    "dancing2 animal_wolf2": [],
}

# Трансформы персонажей/фонов (итоговое состояние)
TRANSFORMS = {
    "mom_right": {"xpos": 100, "xzoom": -1.0},
    "mom_left": {"xpos": 300, "xzoom": 1.0},
    "mom_income": {"xpos": 100, "xzoom": -1.0, "ypos": 0, "alpha": 1.0},
    "mom_reverse_and_out1": {"xpos": 1920 + 450 - 674, "xzoom": 1.0, "alpha": 0.0},
    "dad_left": {"xpos": 625 - 1920, "xzoom": -1.0},
    "dad_income": {"xpos": 625 - 1920, "xzoom": -1.0, "alpha": 1.0},
    "dad_out": {"xpos": 1000 - 1920, "xzoom": -1.0, "alpha": 0.0},
    "sprite_fear": {},
    "sprite_scare": {},
    "sprite_happy": {"yoffset": 30},
    "sprite_happy_2times": {"yoffset": 30},
    "for_tv_1": {},
    "conf_fon": {},
    "clear_owl": {"alpha": 0.0},
}

# Дополнительные изображения для интерактивной части (коридор/кухня/лес).
SIMPLE.update({
    "open_pantry": "locate/home/in_side/1st_floor/hall/pantry_01.png",
    "kalendar_08": "locate/home/in_side/1st_floor/kitchen/Kal.png",
    "bg fridge1": "locate/home/in_side/1st_floor/kitchen/holodoz.jpg",
    "bg in_fridge1": "locate/home/in_side/1st_floor/kitchen/cold/Refrezirator_1.jpg",
    "bg in_fridge2": "locate/home/in_side/1st_floor/kitchen/cold/Refrezirator_2.jpg",
    "bg kitchen_window1": "locate/home/in_side/1st_floor/kitchen/widow/dogs.jpg",
    "day1_myth": "locate/home/in_side/1st_floor/kitchen/widow/dogs_myth.png",
    "day1_worms": "locate/home/out_side/worms.png",
    "bg forest0_long": "locate/forest/wood.jpg",
    "snow_for_forest0": None,
    "snow_for_forest1_anton": None,
    "varezka1": "locate/forest/varezka/varezka004.png",
    "bg wood": "locate/forest/wood06.jpg",
    "lv1 wood05": "locate/forest/wood05.png",
    "lv2 wood": None,
    "lv3 wood04": "locate/forest/wood04.png",
    "lv4 wood": None,
    "lv5 wood03": "locate/forest/wood03.png",
    "lv6 wood": None,
    "lv7 wood02": "locate/forest/wood02.png",
    "lv8 wood": None,
    "lv9 wood01": "locate/forest/wood01.png",
    "lv4 chel1": "locate/forest/chel/g001.png",
    "lv4 chel2": "locate/forest/chel/h001.png",
    "lv6 chel2": "locate/forest/chel/h001.png",
    "bg_runaway1": "locate/forest/runaway/0002.jpg",
    "bg_runaway2": "locate/forest/runaway/0002.jpg",
    "anton_run_full_speed1": "locate/forest/runaway/Anton/run_away_002.png",
    "anton_run_full_speed2": "locate/forest/runaway/Anton/run_away_003.png",
    "runaway_snow1": "locate/forest/runaway/snow4.png",
    "runaway_snow2": "locate/forest/runaway/snow4.png",
    "day1_threshold": "locate/home/out_side/threshold/threshold.png",
    "day1_threshold 4": "locate/home/out_side/threshold/004.png",
    "day1_threshold 5": "locate/home/out_side/threshold/005.png",
    "day1_threshold loop": "locate/home/out_side/threshold/001.png",
    "bg_handblood": "locate/home/out_side/handblood_fon.jpg",
    "handblood_left": "locate/home/out_side/handblood_left.png",
    "handblood_right": "locate/home/out_side/handblood_right.png",
    "var_in_hand1": "locate/home/in_side/1st_floor/hall/var/var.jpg",
    "d5_police_flash_fon": "locate/forest/Milisiya/flashfon.png",
    "d5_police_flash": None,
    "d5_mpol_ref_nmare3_poltalk_bg": "locate/Polina/nightmare3/bgfaer.png",
    "day1_roomday_nocurtain": "locate/home/in_side/2st_floor/anton_room/room_day/room_day_c.jpg",
    "day1_roomday_nocurtain_ door": "locate/home/in_side/2st_floor/anton_room/room_day/room_day08.png",
    "day1_roomday_nocurtain_ anton": "locate/home/in_side/2st_floor/anton_room/room_day/room_day07.png",
    "day1_frostforest_bg": "locate/home/out_side/bigplan_h001.jpg",
    "mid b000": "locate/home/out_side/b00/b000.png",
    "mid b001": "locate/home/out_side/b00/b001.png",
    "koshmar": "effect/koshmar/Polosi_crepy_01.jpg",
    "daykovai": "locate/home/in_side/2st_floor/anton_room/Anton_kovai00.png",
    "bg_Olga_room_n_1": "locate/home/in_side/2st_floor/olga_room/Olga_room_n_1.jpg",
    "bg_Olga_room_n_1_back": "locate/home/in_side/2st_floor/olga_room/Olga_room_n_1.jpg",
})

COMPOSITES.update({
    "bg kitchen1_3": [
        ("locate/home/in_side/1st_floor/kitchen/kitchen_01.jpg", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/Kal_2.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/kitchen_7.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/paper.png", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/Char.png", 0, 0),
    ],
    "bg fridge0": [
        ("locate/home/in_side/1st_floor/kitchen/holodoz.jpg", 0, 0),
        ("locate/home/in_side/1st_floor/kitchen/List001.png", 0, 0),
    ],
    "var_in_hand0": [
        ("locate/home/in_side/1st_floor/hall/var/var_0.jpg", 0, 0),
        ("locate/home/in_side/1st_floor/hall/var/001.png", 0, 0),
    ],
    "bg forest0": [
        ("locate/forest/wood06.jpg", 0, 0),
        ("locate/forest/wood05.png", 0, 0),
        ("locate/forest/wood04.png", 0, 0),
        ("locate/forest/wood03.png", 0, 0),
        ("locate/forest/wood02.png", 0, 0),
        ("locate/forest/varezka/varezka004.png", 0, 0),
        ("locate/forest/wood01.png", 0, 0),
    ],
    "bg forest1_anton": [
        ("locate/home/out_side/h001.jpg", 0, 0),
        ("locate/home/out_side/h007.png", 0, 0),
        ("locate/home/out_side/left.png", 0, 0),
        ("locate/home/out_side/right.png", 0, 0),
    ],
    "bg forest1": [
        ("locate/home/out_side/h001.jpg", 0, 0),
        ("locate/home/out_side/left.png", 0, 0),
        ("locate/home/out_side/right.png", 0, 0),
    ],
    "forest1_A1_bigplan": [
        ("locate/home/out_side/bigplan_h001.jpg", 0, 0),
        ("locate/home/out_side/bigplanA_01.png", 0, 0),
        ("locate/home/out_side/Ean1/Eol1_00.png", 0, 0),
    ],
    "forest1_A2_bigplan": [
        ("locate/home/out_side/bigplan_h001.jpg", 0, 0),
        ("locate/home/out_side/bigplanA_02.png", 0, 0),
    ],
    "forest1_A3_bigplan": [
        ("locate/home/out_side/bigplan_h001.jpg", 0, 0),
        ("locate/home/out_side/bigplanA_03.png", 0, 0),
    ],
    "day1_frostforest_anton": [
        ("locate/home/out_side/bigplan_h001.jpg", 0, 0),
        ("locate/home/out_side/bigplanA_01.png", 0, 0),
        ("locate/home/out_side/Ean1/Eol1_00.png", 0, 0),
    ],
    "mid ant_for_forest1": [
        ("locate/home/out_side/h006.png", 0, 0),
        ("locate/home/out_side/varezka_but0.png", 0, 0),
    ],
    "mid ant_for_forest2": [
        ("locate/home/out_side/varezka_but0.png", 0, 0),
    ],
    "d4_hall_corridor d1": [
        ("locate/home/in_side/2st_floor/hallway/corridor.png", 0, 0),
        ("locate/home/in_side/2st_floor/hallway/door_1.png", 0, 0),
    ],
    "bg room_day_open_empty": [
        ("locate/home/in_side/2st_floor/anton_room/room_day/room_day.jpg", 0, 0),
        ("locate/home/in_side/2st_floor/anton_room/room_day/room_day06.png", 0, 0),
    ],
    "bg room_day_open_curtain": [
        ("locate/home/in_side/2st_floor/anton_room/room_day/room_day_c.jpg", 0, 0),
        ("locate/home/in_side/2st_floor/anton_room/room_day/room_day08.png", 0, 0),
    ],
    "bg_Olga_room_n_2": [
        ("locate/home/in_side/2st_floor/olga_room/Olga_room_n_2.jpg", 0, 0),
        ("locate/home/in_side/2st_floor/olga_room/Olga_room_Light_001.png", 0, 0),
        ("locate/home/in_side/2st_floor/olga_room/room_tv1.png", 0, 0),
    ],
    "bg_Olga_room_n_2_evil": [
        ("locate/home/in_side/2st_floor/olga_room/Olga_room_n_2.jpg", 0, 0),
        ("locate/home/in_side/2st_floor/olga_room/Olga_room_Light_001.png", 0, 0),
        ("locate/home/in_side/2st_floor/olga_room/O_room_tv1.png", 0, 0),
    ],
    "tv_1_up": [
        ("locate/home/in_side/2st_floor/olga_room/Olga_room_day_01TV.jpg", 0, 0),
    ],
    "tv_1_up_pomehi": [
        ("locate/home/in_side/2st_floor/olga_room/Olga_room_day_01TV.jpg", 0, 0),
        ("locate/home/in_side/2st_floor/olga_room/TV_01.png", 0, 0),
    ],
    "tv_2_up_pomehi": [
        ("locate/home/in_side/2st_floor/olga_room/Olga_room_day_02TV.jpg", 0, 0),
        ("locate/home/in_side/2st_floor/olga_room/TV_01.png", 0, 0),
    ],
})

# Автоподгрузка определений изображений из img-скриптов и утилит.
# Храним слои с координатами; вложенные Composite/LiveComposite разворачиваются
# при сборке кадра. Это позволяет автоматически поддерживать дни 2-5.
IMAGE_LAYERS: Dict[str, List[Tuple[int, int, str]]] = {}
IMAGE_DEF_ATTRS: Dict[str, Dict[str, float]] = {}
SNOW_REFS = set()
CHARACTER_NPCS = set()


def _strip_quotes(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        return s[1:-1]
    return s


def _expr_balanced(expr: str) -> bool:
    depth = 0
    quote = None
    esc = False
    for ch in expr:
        if quote:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth < 0:
                return True
    return depth <= 0 and quote is None


def _extract_call_inner(expr: str, open_pos: int):
    depth = 0
    quote = None
    esc = False
    for i in range(open_pos, len(expr)):
        ch = expr[i]
        if quote:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return expr[open_pos + 1:i], i
    return expr[open_pos + 1:], len(expr) - 1


def _split_top_args(inner: str) -> List[str]:
    args = []
    depth = 0
    quote = None
    esc = False
    start = 0
    for i, ch in enumerate(inner):
        if quote:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            args.append(inner[start:i].strip())
            start = i + 1
    tail = inner[start:].strip()
    if tail:
        args.append(tail)
    return args


def _parse_pos_tuple(txt: str) -> Tuple[int, int]:
    m = re.search(r"\(\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*\)", txt)
    if m:
        return int(float(m.group(1))), int(float(m.group(2)))
    return 0, 0


def _parse_image_expr(expr: str):
    expr = expr.strip()
    if not expr:
        return []
    # Убираем внешние скобки/пробелы
    m = re.match(r"^(?:renpy\.)?(?:im\.)?(\w+)\s*\(", expr)
    if m:
        fname = m.group(1)
        open_pos = expr.find("(", m.start())
        inner, _ = _extract_call_inner(expr, open_pos)
        args = _split_top_args(inner)
        if fname in ("LiveComposite", "Composite"):
            layers = []
            idx = 1  # первый аргумент — размер
            while idx + 1 < len(args):
                x, y = _parse_pos_tuple(args[idx])
                sub = _parse_image_expr(args[idx + 1])
                for sx, sy, ref in sub:
                    layers.append((x + sx, y + sy, ref))
                idx += 2
            return layers
        if fname == "ConditionSwitch":
            chosen = None
            for k in range(0, len(args) - 1, 2):
                sub = _parse_image_expr(args[k + 1])
                cond = _strip_quotes(args[k])
                if cond in ("True", "true"):
                    if sub:
                        chosen = sub
                elif chosen is None and sub:
                    chosen = sub
            return chosen or []
        if fname in ("SnowBlossom", "Null"):
            return []
        if fname == "Solid":
            for a in args:
                val = _strip_quotes(a)
                if val.startswith("#"):
                    return [(0, 0, val)]
            return []
        if fname in ("Animation",):
            for a in args:
                sub = _parse_image_expr(a)
                if sub:
                    return sub
            return []
        if fname in ("Ani", "Ani_png", "Ani_jpg", "Ani_jpg2"):
            if not args:
                return []
            prefix = _strip_quotes(args[0])
            ext = "jpg" if "jpg" in fname else "png"
            for a in args[1:]:
                km = re.search(r"\bext\s*=\s*['\"](\w+)['\"]", a)
                if km:
                    ext = km.group(1)
            path = None
            for key in sorted(rpa.index.keys()):
                if key.startswith(prefix) and key.endswith("." + ext):
                    path = key[len("images/"):] if key.startswith("images/") else key
                    break
            return [(0, 0, path)] if path else []
        if fname in ("MatrixColor", "Blur", "Scale", "Crop", "AlphaMask", "At",
                     "Tile", "Frame", "DynamicImage", "Image", "Color"):
            for a in args:
                sub = _parse_image_expr(a)
                if sub:
                    return sub
            return []
        # Неизвестная функция — пробуем первый аргумент
        if args:
            return _parse_image_expr(args[0])
        return []
    # строка в кавычках
    qm = re.match(r"^(['\"])(.*?)\1\s*$", expr, re.S)
    if qm:
        return [(0, 0, qm.group(2))]
    # строка внутри выражения (например, im.Blur("path", 2.5))
    qm = re.search(r"(['\"])([^'\"]+)\1", expr)
    if qm:
        return [(0, 0, qm.group(2))]
    # ссылка на другое изображение (без кавычек)
    if re.match(r"^[A-Za-z_][\w ]*$", expr):
        return [(0, 0, expr)]
    return []


def _parse_image_block_layers(block: List[str]):
    # Агрегация нескольких секций contains: (например, тело + глаза + рот).
    contains_found = False
    combined: List[Tuple[int, int, str]] = []
    i = 0
    while i < len(block):
        raw = block[i]
        s = raw.strip()
        if re.match(r"^contains\s*:\s*$", s):
            contains_found = True
            ind = len(raw) - len(raw.lstrip(" "))
            j = i + 1
            sub = []
            while j < len(block):
                ln = block[j]
                if ln.strip() and not ln.strip().startswith("#"):
                    if len(ln) - len(ln.lstrip(" ")) <= ind:
                        break
                sub.append(ln)
                j += 1
            for layer in _parse_image_block_layers(sub):
                if layer not in combined:
                    combined.append(layer)
            i = j
            continue
        i += 1
    if contains_found:
        return combined

    text = "\n".join(l.strip() for l in block if l.strip() and not l.strip().startswith("#"))
    # сначала ищем составные/условные выражения
    m = re.search(r"(?:im\.)?(LiveComposite|Composite|ConditionSwitch|Ani\w*|Animation)\s*\(", text)
    if m:
        expr = text[m.start():]
        return _parse_image_expr(expr)
    # иначе первый строковый литерал (кадр анимации/путь)
    qm = re.search(r"(['\"])([^'\"]+)\1", text)
    if qm:
        return [(0, 0, qm.group(2))]
    # ссылка без кавычек
    for line in block:
        ls = line.strip()
        if ls and not ls.endswith(":") and not re.match(r"^[a-z_]+\s", ls):
            sub = _parse_image_expr(ls)
            if sub:
                return sub
    return []


def load_image_definitions():
    from glob import glob
    files = sorted(glob(str(SCRIPT_DIR / "img" / "*.rpy")))
    files += sorted(glob(str(SCRIPT_DIR / "sprites" / "*.rpy")))
    files += sorted(glob(str(SCRIPT_DIR / "scene" / "*util.rpy")))
    for fn in files:
        try:
            lines = Path(fn).read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            continue
        i = 0
        n = len(lines)
        while i < n:
            raw = lines[i]
            m = re.match(r"^(\s*)image\s+(.+?)\s*(=|:)\s*(.*)$", raw)
            if not m:
                i += 1
                continue
            indent = len(m.group(1))
            name = m.group(2).strip()
            kind = m.group(3)
            if kind == "=":
                parts = [m.group(4).strip()]
                j = i + 1
                while j < n and not _expr_balanced(" ".join(parts)):
                    parts.append(lines[j].strip())
                    j += 1
                expr = " ".join(parts)
                i = j
                layers = _parse_image_expr(expr)
                attrs = {}
            else:
                j = i + 1
                block = []
                while j < n:
                    ln = lines[j]
                    if ln.strip() and not ln.strip().startswith("#"):
                        if len(ln) - len(ln.lstrip(" ")) <= indent:
                            break
                    block.append(ln)
                    j += 1
                i = j
                layers = _parse_image_block_layers(block)
                try:
                    attrs = parse_attrs(block)
                except Exception:
                    attrs = {}
            raw_def = expr if kind == "=" else "\n".join(block)
            if "SnowBlossom" in raw_def:
                SNOW_REFS.add(name)
            if name in SIMPLE or name in COMPOSITES or name in NATURAL_IMAGES or name in NATURAL_REFS:
                continue
            if layers:
                IMAGE_LAYERS.setdefault(name, layers)
                if attrs:
                    IMAGE_DEF_ATTRS.setdefault(name, attrs)

    # Персонажи из generate_img(...)
    for fn in sorted(glob(str(SCRIPT_DIR / "sprites" / "*.rpy"))):
        try:
            text = Path(fn).read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for line in text.splitlines():
            if "generate_img" not in line:
                continue
            gm = re.search(r"generate_img\s*\((.*)\)", line)
            if not gm:
                continue
            args = gm.group(1)
            quote_vals = re.findall(r"['\"]([^'\"]*)['\"]", args.split("size=")[0])
            if quote_vals:
                CHARACTER_NPCS.add(quote_vals[0])
                sz = re.search(r"size\s*=\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)", args)
                if sz:
                    ref = " ".join(quote_vals)
                    CHARACTER_SIZES[ref] = (int(sz.group(1)), int(sz.group(2)))


# ---------------------------------------------------------------------------
# Анимации (Ani_jpg/Ani_png/Ani_jpg2/Animation) для полноэкранных/ключевых кадров
# ---------------------------------------------------------------------------
ANIM_DEFS: Dict[str, Tuple[List[Tuple[str, int]], bool]] = {}

# Какие анимации реально воспроизводим в движке (остальные остаются статичными
# представительными кадрами, чтобы не раздувать SD-пакет).
ANIM_ALLOW = {
    "Ant_wakeup", "Ant_wakeup2",
    "old_movie_001_002", "old_movie_003_004",
    "memory_scrimer1", "memory_scrimer2", "memory_scrimer_grandmother",
    "varezka1", "owl_screem_effect", "fox_boo", "fox_boo_snow",
    "wear_mask", "pan_1ani", "vzih_anim1",
    "bg Anton_kovai", "bg Olya_and_Owl",
    "ant_room_door_open_day", "dancing animal_on",
    "rom_knife_03", "roma_figth_anim",
}


def _split_call_args(txt: str) -> List[str]:
    args: List[str] = []
    buf: List[str] = []
    depth = 0
    quote = None
    esc = False
    for ch in txt:
        if quote:
            buf.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
        elif ch in "([{":
            depth += 1
            buf.append(ch)
        elif ch in ")]}":
            depth -= 1
            buf.append(ch)
        elif ch == "," and depth == 0:
            args.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if "".join(buf).strip():
        args.append("".join(buf).strip())
    return args


def _anim_ref_resolvable(ref: str) -> bool:
    if rpa_has("images/" + ref) or rpa_has(ref):
        return True
    return ref in SIMPLE or ref in IMAGE_LAYERS or ref in COMPOSITES or ref in NATURAL_IMAGES


def _parse_anim_expr(expr: str):
    expr = expr.strip()
    m = re.match(r"^(Ani_jpg2?|Ani_png)\s*\((.*)\)\s*$", expr, re.S)
    if m:
        fname, raw_args = m.group(1), m.group(2)
        args = _split_call_args(raw_args)
        if len(args) < 2:
            return None
        prefix = args[0].strip().strip("'\"")
        cnt = _eval_expr(args[1])
        if cnt is None:
            return None
        frames_n = int(cnt)
        if frames_n <= 0 or frames_n > 300:
            return None
        delay = 0.08 if fname == "Ani_jpg2" else 0.1
        loop = fname != "Ani_jpg2"
        reverse = False
        start = 1
        ext = "jpg" if fname.startswith("Ani_jpg") else "png"
        for arg in args[2:]:
            am = re.match(r"^(\w+)\s*=\s*(.+)$", arg)
            if not am:
                # позиционный аргумент? игнорируем
                continue
            k, v = am.group(1), am.group(2).strip()
            if k == "delay":
                dv = _eval_expr(v)
                if dv is not None:
                    delay = float(dv)
            elif k == "loop":
                loop = (v == "True")
            elif k == "reverse":
                reverse = (v == "True")
            elif k == "start":
                sv = _eval_expr(v)
                if sv is not None:
                    start = int(sv)
            elif k == "ext":
                ext = v.strip().strip("'\"")
        delay_ms = max(1, int(round(delay * 1000)))
        frames: List[Tuple[str, int]] = []
        for i in range(start, start + frames_n):
            if fname == "Ani_jpg2":
                suffix = ("0" + str(i)) if i <= 9 else str(i)
            else:
                suffix = str(i)
            path = prefix + suffix + "." + ext
            if rpa_has("images/" + path) or rpa_has(path):
                frames.append((path, delay_ms))
        if reverse and frames:
            frames.extend(list(reversed(frames[:-1])))
        return (frames, loop) if len(frames) >= 2 else None
    m = re.match(r"^Animation\s*\((.*)\)\s*$", expr, re.S)
    if m:
        args = _split_call_args(m.group(1))
        frames = []
        pending_num = None
        valid = True
        for arg in args:
            a = arg.strip()
            num = None
            if re.match(r"^(?:[-+]?\d+\.?\d*|\.\d+)$", a):
                num = float(a)
            if num is not None:
                if frames:
                    ref, old_d = frames[-1]
                    frames[-1] = (ref, max(1, int(round(num * 1000))))
                pending_num = num
                continue
            if a.startswith("Null") or a.startswith("Solid("):
                # прозрачный/служебный кадр — пропускаем
                pending_num = None
                continue
            if a.startswith(("Composite", "LiveComposite", "ConditionSwitch", "im.", "AlphaMask", "Matrix")):
                valid = False
                break
            qm = re.match(r"^(['\"])(.*?)\1(?:\s+with\s+.*)?$", a, re.S)
            ref = qm.group(2) if qm else a
            if not _anim_ref_resolvable(ref):
                valid = False
                break
            frames.append((ref, 100))
            pending_num = None
        if valid and len(frames) >= 2:
            # если у последнего кадра нет задержки — берём предыдущую/100мс
            return frames, True
        return None
    return None


def load_animation_defs():
    from glob import glob
    files = sorted(glob(str(SCRIPT_DIR / "img" / "*.rpy")))
    for fn in files:
        try:
            lines = Path(fn).read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            continue
        i = 0
        n = len(lines)
        while i < n:
            raw = lines[i]
            m = re.match(r"^(\s*)image\s+(.+?)\s*=\s*(.*)$", raw)
            if not m:
                i += 1
                continue
            name = m.group(2).strip()
            if name not in ANIM_ALLOW:
                i += 1
                continue
            parts = [m.group(3).strip()]
            j = i + 1
            while j < n and not _expr_balanced(" ".join(parts)):
                parts.append(lines[j].strip())
                j += 1
            expr = " ".join(parts)
            parsed = _parse_anim_expr(expr)
            if parsed:
                ANIM_DEFS[name] = parsed
            i = j
    # generate_wekup(): Ant_wakeup2 = 47 кадров wekup_001..047, 80 мс (кадры 001..047)
    wek = [(f"locate/home/in_side/2st_floor/anton_room/wekup/wekup_{i:03d}.jpg", 80)
           for i in range(1, 48)
           if rpa_has("images/locate/home/in_side/2st_floor/anton_room/wekup/wekup_%03d.jpg" % i)]
    if len(wek) >= 2:
        ANIM_DEFS["Ant_wakeup2"] = (wek, False)
    # koshmar_round (блочная Animation, 5 кадров по 0.5с)
    kosh = [(f"locate/school/in_side/Sem_gone/f_{i:02d}.jpg", 500) for i in range(1, 6)
            if rpa_has("images/locate/school/in_side/Sem_gone/f_%02d.jpg" % i)]
    if "koshmar_round" in ANIM_ALLOW and len(kosh) >= 2:
        ANIM_DEFS["koshmar_round"] = (kosh, True)


# Изображения с собственным размером (не растягиваются на 1920x1080 до позиционирования).
NATURAL_IMAGES = {
    "d5_killer_p_fin_dad": ([("sprite/Dad/Happy/m_day/1_body/00.png", 0, 0)], (723, 1080)),
    "d5_killer_p_fin_mom": ([
        ("sprite/Mom/Normal/m_day/1_body/04.png", 0, 0),
        ("sprite/Mom/Normal/m_day/2_eyes/norm/ahead/01.png", 0, 0),
    ], (674, 1080)),
    "d5_killer_p_fin_olya": ([
        ("sprite/Olya/Happy/b_day/1_body/00.png", 0, 0),
        ("sprite/Olya/Happy/b_day/3_mouth/01.png", 0, 0),
    ], (1920, 1080)),
}

# ---------------------------------------------------------------------------
# RPA
# ---------------------------------------------------------------------------
rpa = Rpa(str(ARCHIVE))
RPA_CI = {k.lower(): k for k in rpa.index}


def rpa_has(name: str) -> bool:
    return name in rpa.index or name.lower() in RPA_CI


def rpa_actual(name: str) -> Optional[str]:
    if name in rpa.index:
        return name
    return RPA_CI.get(name.lower())


def rpa_bytes(path: str) -> bytes:
    key = rpa_actual(path)
    if key is None:
        key = rpa_actual("images/" + path)
    if key is not None:
        return rpa.read(key)
    raise KeyError(path)


@lru_cache(maxsize=16)
def load_raw(path: str) -> Image.Image:
    return Image.open(io.BytesIO(rpa_bytes(path))).convert("RGBA")


def _eval_expr(s: str):
    s = s.strip().replace(" ", "")
    try:
        return eval(s, {"__builtins__": {}}, {"renpy": _FakeRenpy()})
    except Exception:
        return None


class _FakeRenpy:
    class random:
        @staticmethod
        def randint(a, b):
            return (a + b) // 2


def parse_attrs(lines: List[str]) -> Dict[str, float]:
    attrs: Dict[str, float] = {}

    def set_pair(kind: str, a, b):
        if a is not None:
            if kind == "align":
                attrs["xpos"] = float(a)
                attrs["xanchor"] = float(a)
            elif kind == "pos":
                attrs["xpos"] = float(a)
            elif kind == "anchor":
                attrs["xanchor"] = float(a)
            elif kind == "offset":
                attrs["xoffset"] = float(a)
        if b is not None:
            if kind == "align":
                attrs["ypos"] = float(b)
                attrs["yanchor"] = float(b)
            elif kind == "pos":
                attrs["ypos"] = float(b)
            elif kind == "anchor":
                attrs["yanchor"] = float(b)
            elif kind == "offset":
                attrs["yoffset"] = float(b)

    for raw in lines:
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if any(s.startswith(k) for k in ("parallel:", "block:", "contains:", "repeat", "pause")):
            continue
        # парные формы: align (x, y), pos (x, y), anchor (x, y), offset (x, y)
        for kind in ("align", "pos", "anchor", "offset"):
            done = False
            for m in re.finditer(r"\b" + kind + r"\s*\(\s*([^,]+)\s*,\s*([^)]+)\s*\)", s):
                a = _eval_expr(m.group(1))
                b = _eval_expr(m.group(2))
                if a is not None or b is not None:
                    set_pair(kind, a, b)
                    done = True
            if done:
                # парную форму уже обработали, но одиночные ключи в той же строке тоже возможны
                pass
        tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]*|[-+]?(?:\d+\.?\d*|\.\d+)|\\(|\\)|,|\S+", s)
        # простая токенизация пар ключ-значение
        keys = {"xpos", "ypos", "xzoom", "yzoom", "zoom", "alpha", "rotate",
                "xalign", "yalign", "xoffset", "yoffset", "xpan", "ypan",
                "xanchor", "yanchor"}
        i = 0
        while i < len(tokens):
            t = tokens[i]
            if t in keys and i + 1 < len(tokens):
                j = i + 1
                expr_parts = []
                while j < len(tokens) and tokens[j] not in keys and not re.match(r"^(linear|ease|easein|easeout|pause|repeat|parallel|block|contains)$", tokens[j]):
                    if tokens[j] in (",", ")", "("):
                        break
                    expr_parts.append(tokens[j])
                    j += 1
                if expr_parts:
                    val = _eval_expr("".join(expr_parts))
                    if val is not None:
                        fv = float(val)
                        if t == "xalign":
                            attrs["xpos"] = fv
                            attrs["xanchor"] = fv
                        elif t == "yalign":
                            attrs["ypos"] = fv
                            attrs["yanchor"] = fv
                        else:
                            attrs[t] = fv
                i = max(j, i + 1)
            else:
                i += 1
    return attrs




# ---------------------------------------------------------------------------
# Сборка изображений
# ---------------------------------------------------------------------------
def _flatten_ref(ref: str, visited=None, offx: int = 0, offy: int = 0):
    out: List[Tuple[str, int, int]] = []
    if not ref or visited is None:
        visited = set()
    if ref in visited or len(visited) > 10:
        return out
    visited = visited | {ref}
    if ref in ("bg_black", "bg_white", "bg_white2", "bg_grey", "black") or ref.startswith("#"):
        out.append((ref, offx, offy))
        return out
    if ref in COMPOSITES:
        for p, x, y in COMPOSITES[ref]:
            out.append((p, offx + x, offy + y))
        return out
    if ref in SIMPLE:
        p = SIMPLE[ref]
        if p:
            out.append((p, offx, offy))
        return out
    if ref in IMAGE_LAYERS:
        for x, y, child in IMAGE_LAYERS[ref]:
            if child.startswith("#"):
                out.append((child, offx + x, offy + y))
            elif rpa_has("images/" + child) or rpa_has(child):
                out.append((child, offx + x, offy + y))
            else:
                out.extend(_flatten_ref(child, visited, offx + x, offy + y))
        return out
    if rpa_has("images/" + ref) or rpa_has(ref):
        out.append((ref, offx, offy))
        return out
    return out


def resolve_ref(ref: str) -> Optional[List[Tuple[str, int, int]]]:
    if ref in COMPOSITES:
        return list(COMPOSITES[ref])
    if ref in SIMPLE:
        p = SIMPLE[ref]
        if p is None:
            return None
        return [(p, 0, 0)]
    layers = _flatten_ref(ref)
    if layers:
        return layers
    return None


@lru_cache(maxsize=24)
def compose_ref(ref: str) -> Optional[Image.Image]:
    if ref in EXTRA_LAYERS and ref not in COMPOSITES:
        layers = []
        # EXTRA_LAYERS используется вместе с COMPOSITES/SIMPLE
    comp = resolve_ref(ref)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if comp is None:
        # возможно это прямой путь
        try:
            im = load_raw(ref)
        except Exception:
            return None
        canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        canvas.alpha_composite(im, dest=(0, 0))
        return canvas
    any_layer = False
    for rel, x, y in comp:
        if rel.startswith("#"):
            try:
                hx = rel[1:]
                if len(hx) == 3:
                    hx = "".join(c * 2 for c in hx)
                col = tuple(int(hx[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
            except Exception:
                continue
            dst = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            dst.paste(col, (max(0, x), max(0, y), min(W, W + x), min(H, H + y)))
            img = Image.alpha_composite(img, dst)
            any_layer = True
            continue
        try:
            im = load_raw(rel)
        except Exception:
            print(f"  ! нет изображения images/{rel}")
            continue
        any_layer = True
        dst = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dst.alpha_composite(im, dest=(max(0, x), max(0, y)))
        img = Image.alpha_composite(img, dst)
    for ex in EXTRA_LAYERS.get(ref, []):
        if len(ex) == 3:
            rel, x, y = ex
            zoom, xpos, ypos, yalign = 1.0, 0, 0, 0.0
        else:
            rel, x, y, zoom, xpos, ypos, yalign = ex
        try:
            im = load_raw(rel)
        except Exception:
            print(f"  ! нет изображения images/{rel}")
            continue
        if zoom != 1.0:
            im = im.resize((int(im.width * zoom), int(im.height * zoom)), Image.LANCZOS)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        px = x + xpos
        py = int((H - im.height) * yalign) + y + ypos
        layer.alpha_composite(im, dest=(max(0, px), max(0, py)))
        img = Image.alpha_composite(img, layer)
        any_layer = True
    return img if any_layer else None


CHARACTER_SIZES = {
    # generate_img(..., size=(723, 1125)) в sprites_dad.rpy
    "Dad Normal m_day_winter 02 norm2 ahead": (723, 1125),
}

NATURAL_REFS = {"vova_foto1", "fotoboy_hand", "kitchen_book"}

load_image_definitions()
load_animation_defs()


@lru_cache(maxsize=48)
def compose_character(npc: str, emotion: str, view: str, body: str,
                      view2: Optional[str], eyes: Optional[str], mouth: Optional[str],
                      size: Tuple[int, int] = (W, H)) -> Image.Image:
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    base = f"sprite/{npc}/{emotion}/{view}"
    parts = [f"{base}/1_body/{body}.png"]
    if eyes and view2:
        e = f"{base}/2_eyes/{view2}/{eyes}/01.png"
        parts.append(e)
    if mouth:
        parts.append(f"{base}/3_mouth/{mouth}.png")
    for p in parts:
        try:
            im = load_raw(p)
        except Exception:
            print(f"  ! нет спрайта images/{p}")
            continue
        canvas.alpha_composite(im, dest=(0, 0))
    return canvas


def parse_character_ref(ref: str):
    toks = ref.split()
    if len(toks) < 4:
        return None
    if toks[0] not in CHARACTER_NPCS and toks[0] not in ("Mom", "Dad", "Olya"):
        return None
    npc, emotion, view = toks[0], toks[1], toks[2]
    rest = toks[3:]
    body = rest[0]
    view2 = rest[1] if len(rest) > 1 else None
    eyes = rest[2] if len(rest) > 2 else None
    mouth = rest[3] if len(rest) > 3 else None
    # Встречаются записи с переставленными телом/глазами (например,
    # "Fox Normal m_day good ahead 00"): подбираем существующий 1_body.
    if not rpa_has(f"images/sprite/{npc}/{emotion}/{view}/1_body/{body}.png"):
        for idx, tok in enumerate(rest):
            if rpa_has(f"images/sprite/{npc}/{emotion}/{view}/1_body/{tok}.png"):
                body = tok
                alt = [x for j, x in enumerate(rest) if j != idx]
                view2 = alt[0] if len(alt) > 0 else None
                eyes = alt[1] if len(alt) > 1 else None
                mouth = alt[2] if len(alt) > 2 else None
                break
    return npc, emotion, view, body, view2, eyes, mouth


def is_character(ref: str) -> bool:
    return parse_character_ref(ref) is not None


def make_image(ref: str, attrs: Dict[str, float]) -> Optional[Image.Image]:
    """Возвращает RGBA-канвас 1920x1080 (полноэкранный слой) или None."""
    if ref in IMAGE_DEF_ATTRS:
        merged = dict(IMAGE_DEF_ATTRS[ref])
        merged.update(attrs)
        attrs = merged
    if ref in ("bg_black", "bg_white", "bg_white2", "bg_grey", "black") or (ref.startswith("#") and len(ref) in (4, 7)):
        cols = {
            "bg_black": (0, 0, 0, 255),
            "black": (0, 0, 0, 255),
            "bg_white": (248, 248, 255, 255),
            "bg_white2": (239, 239, 239, 255),
            "bg_grey": (128, 128, 128, 255),
        }
        col = cols.get(ref)
        if col is None:
            try:
                hx = ref[1:]
                if len(hx) == 3:
                    hx = "".join(c * 2 for c in hx)
                col = tuple(int(hx[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
            except Exception:
                col = (0, 0, 0, 255)
        base = Image.new("RGBA", (W, H), col)
        return apply_full(base, attrs)
    if ref in NATURAL_IMAGES:
        layers, size = NATURAL_IMAGES[ref]
        base = Image.new("RGBA", size, (0, 0, 0, 0))
        for rel, x, y in layers:
            try:
                im = load_raw(rel)
            except Exception:
                print(f"  ! нет изображения images/{rel}")
                continue
            base.alpha_composite(im, dest=(x, y))
        return apply_full(base, attrs)
    if ref in ("over_dancing2",):
        return None
    if ref in NATURAL_REFS:
        try:
            im = load_raw("images/" + SIMPLE[ref])
        except Exception:
            return None
        return apply_full(im, attrs)
    # Явные image-определения имеют приоритет над генерацией персонажей
    # (например, "Ant Class base shy 5" — это готовый композит).
    if ref in SIMPLE or ref in COMPOSITES or ref in IMAGE_LAYERS or \
            rpa_has("images/" + ref) or rpa_has(ref):
        base = compose_ref(ref)
        if base is not None:
            return apply_full(base, attrs)
    if is_character(ref):
        npc, emotion, view, body, view2, eyes, mouth = parse_character_ref(ref)
        toks = ref.split()
        size = CHARACTER_SIZES.get(" ".join(toks[:7]), CHARACTER_SIZES.get(ref, (W, H)))
        base = compose_character(npc, emotion, view, body, view2, eyes, mouth, size)
        return apply_full(base, attrs)
    base = compose_ref(ref)
    if base is None:
        # одиночный файл с естественным размером (vova_foto1, fotoboy_hand и т.п.)
        try:
            im = load_raw("images/" + SIMPLE.get(ref, "")) if ref in SIMPLE and SIMPLE[ref] else None
        except Exception:
            im = None
        if im is None:
            return None
        return apply_full(im, attrs)
    return apply_full(base, attrs)


def ref_resolvable(ref: str) -> bool:
    if ref in ("bg_black", "bg_white", "bg_white2", "bg_grey", "black"):
        return True
    if ref.startswith("#"):
        return True
    if ref in SIMPLE or ref in COMPOSITES or ref in NATURAL_IMAGES or ref in NATURAL_REFS:
        return True
    if ref in IMAGE_LAYERS:
        return bool(resolve_ref(ref))
    if ref in SNOW_REFS:
        return True
    if rpa_has("images/" + ref) or rpa_has(ref):
        return True
    if is_character(ref):
        npc, emotion, view, body, view2, eyes, mouth = parse_character_ref(ref)
        pth = f"sprite/{npc}/{emotion}/{view}/1_body/{body}.png"
        return rpa_has("images/" + pth)
    return False


def apply_full(base: Image.Image, attrs: Dict[str, float]) -> Optional[Image.Image]:
    """Накладывает изображение с учётом трансформа Ren'Py на холст 1920x1080.

    Размер base — собственный размер изображения (у персонажей и фото он может
    отличаться от размера экрана), позиционирование идёт до клиппинга по экрану.
    """
    alpha = float(attrs.get("alpha", 1.0))
    if alpha <= 0.003:
        return None
    img = base
    if attrs.get("invert"):
        r, g, b, a = img.split()
        img = Image.merge("RGBA", (ImageOps.invert(r), ImageOps.invert(g), ImageOps.invert(b), a))
    zoom = attrs.get("zoom", 1.0)
    xzoom = attrs.get("xzoom", zoom)
    yzoom = attrs.get("yzoom", zoom)
    if xzoom != 1.0 or yzoom != 1.0:
        w2 = max(1, int(round(img.width * abs(xzoom))))
        h2 = max(1, int(round(img.height * abs(yzoom))))
        img = img.resize((w2, h2), Image.LANCZOS)
        if xzoom < 0:
            img = ImageOps.mirror(img)
        if yzoom < 0:
            img = ImageOps.flip(img)
    if attrs.get("rotate"):
        img = img.rotate(-attrs["rotate"], expand=True, resample=Image.BICUBIC)
    if "xalign" in attrs or "yalign" in attrs:
        ax = attrs.get("xalign", 0.0)
        ay = attrs.get("yalign", 0.0)
        x = int((W - img.width) * ax)
        y = int((H - img.height) * ay)
    else:
        x = 0
        y = 0
    x += int(round(attrs.get("xpos", 0) + attrs.get("xoffset", 0)))
    y += int(round(attrs.get("ypos", 0) + attrs.get("yoffset", 0)))
    if alpha < 0.997:
        ch = img.getchannel("A").point(lambda a: int(a * alpha))
        img = img.copy()
        img.putalpha(ch)
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    paste_clipped(canvas, img, x, y)
    return canvas


def paste_clipped(canvas: Image.Image, im: Image.Image, x: int, y: int):
    sx = max(0, -x)
    sy = max(0, -y)
    dx = max(0, x)
    dy = max(0, y)
    w = min(im.width - sx, canvas.width - dx)
    h = min(im.height - sy, canvas.height - dy)
    if w <= 0 or h <= 0:
        return
    canvas.alpha_composite(im.crop((sx, sy, sx + w, sy + h)), dest=(dx, dy))


# ---------------------------------------------------------------------------
# Шрифты для тайтл-карточек
# ---------------------------------------------------------------------------
_font_cache: Dict[int, ImageFont.FreeTypeFont] = {}


def get_title_font(size: int) -> ImageFont.FreeTypeFont:
    if size not in _font_cache:
        data = rpa.read("font/russia.ttf")
        _font_cache[size] = ImageFont.truetype(io.BytesIO(data), size)
    return _font_cache[size]


# ---------------------------------------------------------------------------
# Разбор сценария
# ---------------------------------------------------------------------------
class State:
    def __init__(self):
        self.layers: Dict[str, dict] = {}  # key = layer_id + "\0" + ref
        self.layer_alpha = {"master": 1.0, "master1": 1.0}
        self.screen = {
            "ramka": False,
            "title": None,       # (text, invert)
            "button": None,      # (caption, invert)
            "book": False,
            "open_hint": False,
            "menu": None,        # имя интерактивного экрана
        }
        self.pending_with_ms = 0
        self.fx_flags = set()
        self.anim = None

    def key(self):
        return (
            tuple(sorted((k, v["ref"], v["z"], tuple(sorted(v["attrs"].items()))) for k, v in self.layers.items())),
            tuple(sorted((k, round(v, 3)) for k, v in self.layer_alpha.items())),
            tuple(sorted((k, str(v)) for k, v in self.screen.items())),
        )

    def clear_layer(self, layer_id: str):
        for k in [k for k in self.layers if self.layers[k]["layer"] == layer_id]:
            del self.layers[k]
        self.layer_alpha[layer_id] = 1.0
        if self.anim and self.anim.get("layer_key", "").startswith(layer_id + "\0"):
            self.anim = None

    def set_layer(self, layer_id: str, ref: str, attrs: Dict[str, float], z: int):
        # Ren'Py заменяет изображение с тем же тегом (первое слово имени).
        tag = ref.split()[0] if ref.split() else ref
        for k in [k for k, v in self.layers.items()
                  if v["layer"] == layer_id and
                  (v["ref"].split()[0] if v["ref"].split() else v["ref"]) == tag]:
            del self.layers[k]
        key = layer_id + "\0" + tag
        self.layers[key] = {"layer": layer_id, "ref": ref, "attrs": dict(attrs), "z": z}

    def hide(self, ref: str, layer_id: Optional[str] = None):
        tag = ref.split()[0] if ref.split() else ref
        for k in list(self.layers.keys()):
            v = self.layers[k]
            if layer_id and v["layer"] != layer_id:
                continue
            nm = v["ref"]
            vtag = nm.split()[0] if nm.split() else nm
            if vtag == tag:
                del self.layers[k]


def detect_atl_fx(block: List[str]) -> Optional[str]:
    text = "\n".join(block)
    if not re.search(r"\b(linear|ease|easein|easeout|easein_quad|easeout_quad)\b", text):
        return None
    short = bool(re.search(r"\b(?:linear|ease|easein|easeout)\s*(?:\.0\d|0\.0\d)", text))
    has_repeat = "repeat" in text
    has_x = bool(re.search(r"\b(?:xoffset|xpos|xalign)\b", text))
    has_y = bool(re.search(r"\b(?:yoffset|ypos|yalign)\b", text))
    has_zoom = bool(re.search(r"\bzoom\b", text))
    has_rotate = bool(re.search(r"\brotate\b", text))
    has_alpha = bool(re.search(r"\balpha\b", text))
    if has_rotate and has_repeat:
        return "spin"
    if has_repeat and has_x and has_y and short:
        return "shake"
    if has_repeat and has_y and not has_x and short:
        return "bob"
    if has_repeat and has_alpha and has_zoom:
        return "pulse"
    if has_rotate:
        return "spin"
    if has_zoom:
        return "drift"
    if has_x:
        return "pan"
    if has_y:
        return "bob"
    if has_alpha and has_repeat:
        return "pulse"
    return None


@lru_cache(maxsize=1)
def transform_fx_map() -> Dict[str, str]:
    """Собирает ATL-эффекты именованных transform-блоков из скриптов."""
    result: Dict[str, str] = {}
    for sub in ("scene", "sys", "img"):
        folder = SCRIPT_DIR / sub
        if not folder.exists():
            continue
        for pf in sorted(folder.glob("*.rpy")):
            try:
                lines = pf.read_text(encoding="utf-8", errors="ignore").splitlines()
            except Exception:
                continue
            i = 0
            while i < len(lines):
                raw = lines[i]
                m = re.match(r"^transform\s+([A-Za-z_]\w*)\s*(?:\([^)]*\))?\s*:", raw)
                if m:
                    body = []
                    j = i + 1
                    while j < len(lines):
                        ln = lines[j]
                        if ln.strip() and not ln.startswith((" ", "\t")):
                            break
                        body.append(ln)
                        j += 1
                    fx = detect_atl_fx(body)
                    if fx:
                        result[m.group(1)] = fx
                    i = j
                    continue
                i += 1
    return result


def parse_scene_command(cmd: str, arg: str, block: List[str], st: State):
    attrs = parse_attrs(block)
    layer_id = "master"
    z = 0
    arg = arg.strip()
    # отрезаем хвосm "with <transition>" (если не отрезан выше)
    arg = re.sub(r"\s+with\s+.+$", "", arg).strip()
    had_onlayer = bool(re.search(r"\bonlayer\s+\w+", arg))
    # onlayer / zorder
    m = re.search(r"\bonlayer\s+(\w+)", arg)
    if m:
        layer_id = m.group(1)
        arg = arg[:m.start()].strip()
    m = re.search(r"\bzorder\s+(-?\d+)", arg)
    if m:
        z = int(m.group(1))
        arg = arg[:m.start()].strip()
    m = re.search(r"\b(?:behind|onlayer)\s+\w+", arg)
    if m and m.group(0).startswith("behind"):
        arg = arg[:m.start()].strip()
    if "matrixcolor InvertMatrix" in "\n".join(block):
        attrs["invert"] = 1.0
    # scene onlayer master1 (без имени)
    if cmd == "scene":
        st.clear_layer(layer_id)
        if layer_id == "master":
            st.fx_flags = set()
        arg = re.sub(r"^onlayer\s+\w+\s*", "", arg).strip()
        if not arg:
            return
    # имя изображения и трансформ at
    at_name = None
    am = re.search(r"\s+at\s+([A-Za-z_]\w*)(?:\s*\([^)]*\))?", arg)
    if am:
        at_name = am.group(1)
        arg = (arg[:am.start()] + arg[am.end():]).strip()
    m = re.match(r"^(.*?)(?:\s*:\s*)?$", arg)
    if not m:
        return
    ref = m.group(1).strip()
    if at_name and at_name in TRANSFORMS:
        merged = dict(TRANSFORMS[at_name])
        merged.update(attrs)
        attrs = merged
    if at_name:
        tfx = transform_fx_map().get(at_name)
        if tfx:
            st.fx_flags.add(tfx)
    if ref.startswith("expression "):
        expr = ref[len("expression "):].strip()
        if " as " in expr:
            expr = expr.split(" as ", 1)[0].strip()
        if expr.startswith(("'", '"')) and expr.endswith(("'", '"')) and len(expr) >= 2:
            expr = expr[1:-1]
        if expr.startswith("#"):
            ref = expr
        elif rpa_has("images/" + expr) or rpa_has(expr):
            ref = expr
        else:
            # переменная спрайта: статически не раскрывается
            return
    if ref:
        ref = re.sub(r"\s+as\s+\w+.*$", "", ref).strip()
        if cmd == "show" and ref.startswith("old_movie") and ref not in ANIM_DEFS:
            # короткие вспышки без диалога
            return
        if cmd == "show" and ref in ("owl_screem_effect", "wolf_scrimer") and ref not in ANIM_DEFS:
            # быстрые скримеры; в статичных кадрах не участвуют
            return
        if ref.startswith(("sparks_", "focus_lines", "fox_snowball", "snow_for_",
                           "d4_road_dark_shadow", "door_narco")) or \
                ref.startswith(("Mom_Angry_m_day", "Mom_Normal_m_day")) and ref.endswith("_narco"):
            # частицы/быстрые эффекты не участвуют в статичных кадрах
            return
        if " as " in ref:
            ref = ref.split(" as ", 1)[0]
        if cmd == "hide":
            st.hide(ref, layer_id if had_onlayer else None)
            if st.anim:
                st.anim = None
        else:
            st.set_layer(layer_id, ref, attrs, z)
            tag = ref.split()[0] if ref.split() else ref
            key = layer_id + "\0" + tag
            if ref in ANIM_DEFS:
                frames, loop = ANIM_DEFS[ref]
                st.anim = {"layer_key": key, "frames": frames, "loop": loop, "base": ref}
            else:
                # другое изображение поверх/вместо анимированного — замораживаем
                # текущий кадр, чтобы не плодить группы кадров для каждого show.
                st.anim = None
            fx = detect_atl_fx(block)
            if fx:
                st.fx_flags.add(fx)


def frame_effects(st: State) -> str:
    """Определяет лёгкие runtime-эффекты для кадра (снег/зерно)."""
    refs = [v["ref"] for v in st.layers.values()]
    fx = []
    snow_markers = ("forest", "house_day", "bg_win_f", "runaway", "threshold",
                    "bg_white2", "anton_run", "snow", "blizzard", "showB", "snowball")
    if st.screen.get("menu") == "forest1_screen" or any(
            r in SNOW_REFS or any(m in r for m in snow_markers) for r in refs):
        fx.append("snow")
    if any("d4_noise" in r for r in refs):
        fx.append("grain")
    for tag in ("shake", "pan", "drift", "bob", "pulse", "spin"):
        if tag in st.fx_flags:
            fx.append(tag)
    return ",".join(fx)


_FRAME_TASKS = []


def _render_worker_init():
    global rpa
    try:
        rpa = Rpa(str(ARCHIVE))
    except Exception:
        pass


def _render_worker(task):
    idx, fast = task
    fid, snap, path_str = _FRAME_TASKS[idx]
    fn = render_state_fast if fast else render_state
    try:
        fn(snap, Path(path_str))
    except Exception as e:
        print(f"  ! ошибка рендера кадра {fid}: {e}")
        try:
            im = Image.new("RGB", (OW, OH), (0, 0, 0))
            im.save(path_str, "PNG")
            preview_dir = BUILD / "preview"
            preview_dir.mkdir(parents=True, exist_ok=True)
            im.save(preview_dir / Path(path_str).name, "PNG")
        except Exception:
            pass
    return fid


@lru_cache(maxsize=4096)
def _source_size(path: str) -> Tuple[int, int]:
    try:
        im = Image.open(io.BytesIO(rpa_bytes(path)))
        return im.size
    except Exception:
        return (W, H)


@lru_cache(maxsize=384)
def _load_scaled(path: str, tw: int, th: int) -> Image.Image:
    try:
        im = Image.open(io.BytesIO(rpa_bytes(path))).convert("RGBA")
    except Exception:
        return Image.new("RGBA", (max(1, tw), max(1, th)), (0, 0, 0, 0))
    if im.size != (tw, th):
        im = im.resize((max(1, tw), max(1, th)), Image.LANCZOS)
    return im


def _parse_color_ref(ref: str):
    names = {
        "bg_black": (0, 0, 0, 255),
        "black": (0, 0, 0, 255),
        "white": (255, 255, 255, 255),
        "bg_white": (248, 248, 255, 255),
        "bg_white2": (239, 239, 239, 255),
        "bg_grey": (128, 128, 128, 255),
    }
    if ref in names:
        return names[ref]
    if ref.startswith("#"):
        try:
            hx = ref[1:]
            if len(hx) == 3:
                hx = "".join(c * 2 for c in hx)
            return tuple(int(hx[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
        except Exception:
            return (0, 0, 0, 255)
    return None


def _apply_alpha(im: Image.Image, alpha: float) -> Image.Image:
    if alpha >= 0.997:
        return im
    if alpha <= 0.003:
        return Image.new("RGBA", im.size, (0, 0, 0, 0))
    lut = [int(i * alpha) for i in range(256)]
    out = im.copy()
    out.putalpha(im.getchannel("A").point(lut))
    return out


def _fast_ref_layers(ref: str):
    """Возвращает (base_w, base_h, [(kind, payload, x, y)], merged_attrs)."""
    merged = {}
    if ref in IMAGE_DEF_ATTRS:
        merged.update(IMAGE_DEF_ATTRS[ref])
    if ref in NATURAL_IMAGES:
        layers, size = NATURAL_IMAGES[ref]
        return size[0], size[1], [("path", p, x, y) for p, x, y in layers], merged
    col = _parse_color_ref(ref)
    if col is not None:
        return W, H, [("color", col, 0, 0)], merged
    parsed_char = parse_character_ref(ref)
    explicit = ref in SIMPLE or ref in COMPOSITES or ref in IMAGE_LAYERS or \
        rpa_has("images/" + ref) or rpa_has(ref)
    if explicit:
        layers = resolve_ref(ref)
        if layers:
            out = []
            for p, x, y in layers:
                c = _parse_color_ref(p)
                if c is not None and p.startswith("#"):
                    out.append(("color", c, x, y))
                elif c is not None and p in ("black", "white"):
                    out.append(("color", c, x, y))
                else:
                    out.append(("path", p, x, y))
            return W, H, out, merged
    if parsed_char is not None and not explicit:
        npc, emotion, view, body, view2, eyes, mouth = parsed_char
        base = f"sprite/{npc}/{emotion}/{view}"
        parts = [f"{base}/1_body/{body}.png"]
        if eyes and view2:
            parts.append(f"{base}/2_eyes/{view2}/{eyes}/01.png")
        if mouth:
            parts.append(f"{base}/3_mouth/{mouth}.png")
        toks = ref.split()
        size = CHARACTER_SIZES.get(" ".join(toks[:7]), CHARACTER_SIZES.get(ref, (W, H)))
        return size[0], size[1], [("path", p, 0, 0) for p in parts], merged
    return None


def _draw_fast_layer(canvas: Image.Image, ref: str, attrs: Dict[str, float], layer_alpha: float):
    info = _fast_ref_layers(ref)
    if info is None:
        return
    bw, bh, layers, def_attrs = info
    if def_attrs:
        merged = dict(def_attrs)
        merged.update(attrs)
        attrs = merged
    alpha = float(attrs.get("alpha", 1.0)) * layer_alpha
    if alpha <= 0.003:
        return
    zoom = attrs.get("zoom", 1.0)
    xzoom = attrs.get("xzoom", zoom)
    yzoom = attrs.get("yzoom", zoom)
    ax_abs = abs(xzoom)
    ay_abs = abs(yzoom)
    scaled_w = bw * ax_abs
    scaled_h = bh * ay_abs
    # Ren'Py-семантика: xpos/yalign — доля родителя (0..1) или пиксели,
    # xanchor/yanchor — доля размера самого изображения.
    xp = attrs.get("xpos", attrs.get("xalign", 0.0))
    xa = attrs.get("xanchor", attrs.get("xalign", 0.0))
    yp = attrs.get("ypos", attrs.get("yalign", 0.0))
    ya = attrs.get("yanchor", attrs.get("yalign", 0.0))
    xp_px = xp * W if 0.0 <= xp <= 1.0 else xp
    yp_px = yp * H if 0.0 <= yp <= 1.0 else yp
    xa_px = xa * scaled_w if 0.0 <= xa <= 1.0 else xa
    ya_px = ya * scaled_h if 0.0 <= ya <= 1.0 else ya
    x0 = xp_px - xa_px + attrs.get("xoffset", 0.0)
    y0 = yp_px - ya_px + attrs.get("yoffset", 0.0)
    kx = OW / W
    ky = OH / H
    for kind, payload, sx, sy in layers:
        if kind == "color":
            # сплошной цвет: как полноэкранный слой с учётом сдвига
            tx = int(round((x0 + sx * ax_abs if xzoom >= 0 else x0 + (bw - sx - W) * ax_abs) * kx))
            ty = int(round((y0 + sy * ay_abs if yzoom >= 0 else y0 + (bh - sy - H) * ay_abs) * ky))
            tw = max(1, int(round(W * ax_abs * kx)))
            th = max(1, int(round(H * ay_abs * ky)))
            im = Image.new("RGBA", (tw, th), (payload[0], payload[1], payload[2], int(payload[3] * alpha)))
            if tx < 0:
                cut = -tx
                if cut >= im.width:
                    continue
                im = im.crop((cut, 0, im.width, im.height))
                tx = 0
            if ty < 0:
                cut = -ty
                if cut >= im.height:
                    continue
                im = im.crop((0, cut, im.width, im.height))
                ty = 0
            if tx < OW and ty < OH and im.width > 0 and im.height > 0:
                region = canvas.crop((tx, ty, min(OW, tx + im.width), min(OH, ty + im.height)))
                sub = im.crop((0, 0, region.width, region.height))
                if alpha >= 0.997 and payload[3] == 255:
                    canvas.paste(sub, (tx, ty))
                else:
                    canvas.alpha_composite(sub, dest=(tx, ty))
            continue
        path = payload
        sw, sh = _source_size(path)
        if xzoom >= 0:
            bx = x0 + sx * ax_abs
        else:
            bx = x0 + (bw - sx - sw) * ax_abs
        if yzoom >= 0:
            by = y0 + sy * ay_abs
        else:
            by = y0 + (bh - sy - sh) * ay_abs
        tx = int(round(bx * kx))
        ty = int(round(by * ky))
        tw = max(1, int(round(sw * ax_abs * kx)))
        th = max(1, int(round(sh * ay_abs * ky)))
        im = _load_scaled(path, tw, th)
        if xzoom < 0:
            im = ImageOps.mirror(im)
        if yzoom < 0:
            im = ImageOps.flip(im)
        if attrs.get("rotate"):
            im = im.rotate(-attrs["rotate"], expand=True, resample=Image.BICUBIC)
        im = _apply_alpha(im, alpha)
        if im.width <= 0 or im.height <= 0:
            continue
        if tx < 0:
            cut = -tx
            if cut >= im.width:
                continue
            im = im.crop((cut, 0, im.width, im.height))
            tx = 0
        if ty < 0:
            cut = -ty
            if cut >= im.height:
                continue
            im = im.crop((0, cut, im.width, im.height))
            ty = 0
        if tx >= OW or ty >= OH:
            continue
        w = min(im.width, OW - tx)
        h = min(im.height, OH - ty)
        if w <= 0 or h <= 0:
            continue
        if w != im.width or h != im.height:
            im = im.crop((0, 0, w, h))
        if alpha >= 0.997:
            canvas.alpha_composite(im, dest=(tx, ty))
        else:
            canvas.alpha_composite(im, dest=(tx, ty))


def render_state_fast(st: State, frame_path: Path, debug: bool = False):
    canvas = Image.new("RGBA", (OW, OH), (0, 0, 0, 255))
    ordered = sorted(st.layers.values(), key=lambda v: (0 if v["layer"] == "master" else 1, v["z"]))
    for v in ordered:
        # Слой overlay в Ren'Py транзиентный (очищается на следующем interaction):
        # его белая вспышка не должна перекрывать последующие сцены.
        if v["layer"] == "overlay":
            continue
        la = st.layer_alpha.get(v["layer"], 1.0)
        if la <= 0.003:
            continue
        try:
            _draw_fast_layer(canvas, v["ref"], v["attrs"], la)
        except Exception as e:
            print(f"  ! слой {v['ref']!r}: {e}")
    if st.screen.get("book"):
        for ref in ("kitchen_book", "kitchen_ant1"):
            _draw_fast_layer(canvas, ref, {}, 1.0)
    if st.screen.get("ramka"):
        _draw_fast_layer(canvas, "ramka", {"alpha": 0.92}, 1.0)
    if st.screen.get("title"):
        txt, invert = st.screen["title"]
        draw = ImageDraw.Draw(canvas)
        font = get_title_font(max(8, int(round(88 * OW / W))))
        bbox = draw.textbbox((0, 0), txt, font=font)
        tw = bbox[2] - bbox[0]
        draw.text(((OW - tw) // 2, int(round(270 * OH / H))), txt, font=font,
                  fill=(255, 255, 255, 255) if not invert else (0, 0, 0, 255))
    if st.screen.get("button"):
        cap, invert = st.screen["button"]
        draw = ImageDraw.Draw(canvas)
        font = get_title_font(max(8, int(round(64 * OW / W))))
        bbox = draw.textbbox((0, 0), cap, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        bx, by = int(round(720 * OW / W)), int(round(720 * OH / H))
        bw, bh = int(round(480 * OW / W)), int(round(150 * OH / H))
        fill = (235, 235, 235, 230) if invert else (30, 30, 30, 220)
        line = (0, 0, 0, 255) if invert else (240, 240, 240, 255)
        draw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=4, fill=fill, outline=line, width=1)
        draw.text((bx + (bw - tw) // 2, by + (bh - th) // 2 - 1), cap, font=font,
                  fill=(0, 0, 0, 255) if invert else (255, 255, 255, 255))
    if st.screen.get("open_hint"):
        draw = ImageDraw.Draw(canvas)
        font = get_title_font(max(8, int(round(54 * OW / W))))
        draw.text((int(round(1500 * OW / W)), int(round(330 * OH / H))), "ОТКРЫТЬ",
                  font=font, fill=(255, 255, 255, 255))
    menu = st.screen.get("menu")
    if menu:
        overlays = {
            "hall_day_1": ["locate/home/in_side/1st_floor/hall/hall_but_idle.png"],
            "kitchen_day_1": [
                "locate/home/in_side/1st_floor/kitchen/kitchen1_but0.png",
                "locate/home/in_side/1st_floor/kitchen/kitchen1_but3.png",
            ],
            "in_fridge_screen1": [
                "locate/home/in_side/1st_floor/kitchen/cold/door_01.png",
                "locate/home/in_side/1st_floor/kitchen/cold/Refrezirator_1_but.png",
            ],
            "take_list1": ["locate/home/in_side/1st_floor/kitchen/List002.png"],
            "forest1_screen": [
                "locate/home/out_side/h006.png",
                "locate/home/out_side/varezka_but0.png",
            ],
            "anton_room_day_1": ["locate/home/in_side/2st_floor/anton_room/room_day/room_day_c_button1.png"],
            "olya_room_day_1": ["locate/home/in_side/2st_floor/olga_room/photon_but1.png"],
            "olya_room_day_1_close_circle": ["locate/home/in_side/2st_floor/olga_room/Olga_room_n_001.png"],
        }
        for rel in overlays.get(menu, []):
            if rpa_has(rel):
                im = _load_scaled(rel, OW, OH)
                canvas.alpha_composite(im, dest=(0, 0))
    preview_dir = BUILD / "preview"
    preview_dir.mkdir(parents=True, exist_ok=True)
    rgb = canvas.convert("RGB")
    frame_path.parent.mkdir(parents=True, exist_ok=True)
    rgb.save(frame_path, "PNG")
    rgb.save(preview_dir / frame_path.name, "PNG")


def render_state(st: State, frame_path: Path, debug: bool = False):
    # слои: master, затем master1; внутри — по z
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    ordered = sorted(st.layers.values(), key=lambda v: (0 if v["layer"] == "master" else 1, v["z"]))
    for v in ordered:
        if v["layer"] == "overlay":
            continue
        la = st.layer_alpha.get(v["layer"], 1.0)
        if la <= 0.003:
            continue
        img = make_image(v["ref"], v["attrs"])
        if img is None:
            continue
        if la < 0.997:
            ch = img.getchannel("A").point(lambda a: int(a * la))
            img = img.copy()
            img.putalpha(ch)
        canvas = Image.alpha_composite(canvas, img)

    # экранные оверлеи
    if st.screen.get("book"):
        for ref in ("kitchen_book", "kitchen_ant1"):
            img = make_image(ref, {})
            if img:
                canvas = Image.alpha_composite(canvas, img)
    if st.screen.get("ramka"):
        img = make_image("ramka", {"alpha": 0.92})
        if img:
            canvas = Image.alpha_composite(canvas, img)
    if st.screen.get("title"):
        txt, invert = st.screen["title"]
        draw = ImageDraw.Draw(canvas)
        font = get_title_font(88)
        bbox = draw.textbbox((0, 0), txt, font=font)
        tw = bbox[2] - bbox[0]
        draw.text(((W - tw) // 2, 270), txt, font=font, fill=(255, 255, 255, 255) if not invert else (0, 0, 0, 255))
    if st.screen.get("button"):
        cap, invert = st.screen["button"]
        draw = ImageDraw.Draw(canvas)
        font = get_title_font(64)
        bbox = draw.textbbox((0, 0), cap, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        bx, by, bw, bh = 720, 720, 480, 150
        fill = (235, 235, 235, 230) if invert else (30, 30, 30, 220)
        line = (0, 0, 0, 255) if invert else (240, 240, 240, 255)
        draw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=18, fill=fill, outline=line, width=5)
        draw.text((bx + (bw - tw) // 2, by + (bh - th) // 2 - 8), cap, font=font,
                  fill=(0, 0, 0, 255) if invert else (255, 255, 255, 255))
    if st.screen.get("open_hint"):
        draw = ImageDraw.Draw(canvas)
        font = get_title_font(54)
        txt = "ОТКРЫТЬ"
        bbox = draw.textbbox((0, 0), txt, font=font)
        draw.text((1500, 330), txt, font=font, fill=(255, 255, 255, 255))
    menu = st.screen.get("menu")
    if menu:
        overlays = {
            "hall_day_1": [
                "locate/home/in_side/1st_floor/hall/hall_but_idle.png",
            ],
            "kitchen_day_1": [
                "locate/home/in_side/1st_floor/kitchen/kitchen1_but0.png",
                "locate/home/in_side/1st_floor/kitchen/kitchen1_but3.png",
            ],
            "in_fridge_screen1": [
                "locate/home/in_side/1st_floor/kitchen/cold/door_01.png",
                "locate/home/in_side/1st_floor/kitchen/cold/Refrezirator_1_but.png",
            ],
            "take_list1": [
                "locate/home/in_side/1st_floor/kitchen/List002.png",
            ],
            "forest1_screen": [
                "locate/home/out_side/h006.png",
                "locate/home/out_side/varezka_but0.png",
            ],
            "anton_room_day_1": [
                "locate/home/in_side/2st_floor/anton_room/room_day/room_day_c_button1.png",
            ],
            "olya_room_day_1": [
                "locate/home/in_side/2st_floor/olga_room/photon_but1.png",
            ],
            "day1_choice_tv_or_peter": [],
            "olya_room_day_1_close_circle": [
                "locate/home/in_side/2st_floor/olga_room/Olga_room_n_001.png",
            ],
        }
        for rel in overlays.get(menu, []):
            try:
                im = load_raw(rel)
            except Exception:
                print(f"  ! нет оверлея images/{rel}")
                continue
            layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            layer.alpha_composite(im, dest=(0, 0))
            canvas = Image.alpha_composite(canvas, layer)

    small = canvas.convert("RGB").resize((OW, OH), Image.LANCZOS)
    frame_path.parent.mkdir(parents=True, exist_ok=True)
    small.save(frame_path, "PNG")
    preview_dir = BUILD / "preview"
    preview_dir.mkdir(parents=True, exist_ok=True)
    small.save(preview_dir / frame_path.name, "PNG")


def parse_audio_command(line: str, events: List[str], queued: Dict[str, str]):
    s = line.strip()
    m = re.match(r"^(play|queue|stop)\s+(\w+)(.*)$", s)
    if not m:
        return
    verb, chan, rest = m.group(1), m.group(2), m.group(3)
    if verb == "stop":
        events.append(f"AUDIO\t{chan}\tstop\t")
        queued.pop(chan, None)
        return
    p = re.search(r'"([^"]+)"', rest)
    if not p:
        return
    rel = p.group(1)
    rel = re.sub(r"^<[^>]*>", "", rel)
    loop = "loop" in rest.split() or chan in ("music", "music2", "fon", "ambient", "ambient2", "ambient3")
    if verb == "queue":
        queued[chan] = rel
        events.append(f"AUDIO\t{chan}\tqueue\t{rel}")
    else:
        events.append(f"AUDIO\t{chan}\tplay\t{rel}\t{1 if loop else 0}")
    return rel


def parse_dialogue_line(s: str):
    """Разбирает реплику Ren'Py, включая "Радио", id-суффиксы и мысли."""
    m = re.match(r'^([A-Za-z_][A-Za-z0-9_]*)\s+("(?:[^"\\]|\\.)*")(?:\s+id\s+.*)?$', s)
    if m:
        return m.group(1), m.group(2)[1:-1]
    m = re.match(r'^"([^"]+)"\s+("(?:[^"\\]|\\.)*")(?:\s+id\s+.*)?$', s)
    if m:
        return m.group(1), m.group(2)[1:-1]
    m = re.match(r'^("(?:[^"\\]|\\.)*")(?:\s+id\s+.*)?$', s)
    if m:
        return None, m.group(1)[1:-1]
    return None



# ---------------------------------------------------------------------------
# Обобщённый разбор условий Ren'Py и экранов
# ---------------------------------------------------------------------------
CUR_DAY = "day1"
LANG = os.environ.get("TB_LANG", "ru").lower()
EN_STRINGS: Dict[str, str] = {}
_en_path = Path(os.environ.get("TB_STRINGS", str(ROOT / "build/en_strings.json")))
if _en_path.exists():
    try:
        EN_STRINGS = json.loads(_en_path.read_text(encoding="utf-8"))
    except Exception:
        EN_STRINGS = {}

# Дополнительные переводы для наших собственных подписей/мини-игр и экранов,
# которых нет в tl/english (оригинальные hotspot-экраны не имеют текста).
EN_EXTRA = {
    # заголовки/экраны
    "Книга": "Book", "Комната ночью": "Room at Night", "Кошмар": "Nightmare",
    "Фоторобот": "Photofit", "Дверной глазок": "Peephole", "Коробка": "Box",
    "Выключить Dendy": "Turn off Dendy", "Класс": "Classroom",
    "Гараж": "Garage", "Осмотр гаража": "Garage", "Милиция": "Police",
    "Дом Полины": "Polina's House", "Комната Полины": "Polina's Room",
    "Дверь деда": "Grandpa's Door", "Штора": "Curtain", "Полина": "Polina",
    "Дверь": "Door", "Холодильник": "Fridge", "Морозилка": "Freezer",
    "Кладовка": "Pantry", "Комната Кати": "Katya's Room", "Телефон": "Phone",
    "Конец": "End", "Газета": "Newspaper", "Тьма": "Darkness",
    "Объявление": "Notice", "Семён": "Semyon", "Выбор": "Choice",
    "Маска": "Mask", "Альбом": "Album", "У школы": "At School",
    "Листок с номером": "Paper with Number", "Лес": "Forest",
    "Комната Антона": "Anton's Room", "Комната Оли": "Olya's Room",
    "Телевизор": "TV", "Окно": "Window", "Конфета": "Candy",
    "Деревья": "Trees", "Документ": "Document",
    "Гараж или милиция": "Garage or Police", "Звонок": "Call",
    # пункты меню
    "Кладовка": "Pantry", "Юла": "Spinning Top", "Крест": "Cross",
    "Телефон": "Phone", "На кухню": "To Kitchen", "Во двор": "To Yard",
    "Календарь": "Calendar", "Радио": "Radio", "Кроссворд": "Crossword",
    "Мама": "Mom", "Холодильник": "Fridge", "Дверца холодильника": "Fridge Door",
    "В коридор": "To Hall", "Открыть морозилку": "Open Freezer",
    "Обратно": "Back", "Взять листок": "Take Paper",
    "Взять варежку": "Take Mitten", "Убежать": "Run Away",
    "Окно": "Window", "Игрушки": "Toys", "Рисунки": "Drawings",
    "Книга": "Book", "Продолжить": "Continue", "Медведь": "Bear",
    "Копилка": "Piggy Bank", "Телевизор": "TV", "Закрыть штору": "Close Curtain",
    "ВЗЯТЬ": "TAKE", "ОТКАЗАТЬСЯ": "REFUSE", "СТЕРПЕТЬ": "ENDURE",
    "ДАТЬ ОТПОР": "FIGHT BACK", "Ботинки": "Shoes", "Ведро": "Bucket",
    "Самолётик": "Toy Plane", "ПОЛИНА": "POLINA", "АЛИСА": "ALISA",
    "Послать": "Dismiss", "НАДЕТЬ": "WEAR", "Старшеклассники": "Highschoolers",
    "Мужчина": "Man", "Гнездо": "Nest", "Чёрная Волга": "Black Volga",
    "Войти в школу": "Enter School", "ПРОЧИТАТЬ": "READ",
    "ПОСТУЧАТЬ": "KNOCK", "ОТКРЫТЬ": "OPEN", "РИСОВАТЬ": "DRAW",
    "Тапнуть на свидетеля": "Tap the witness", "Не тапать": "Don't tap",
    "Записать репортаж": "Record report", "не записывать": "don't record",
    "Взять жевачку": "Take gum", "не брать": "don't take",
    "Дать отпор (в школе)": "Fight back (at school)", "Алиса": "Alisa",
    "Надеть маску": "Wear mask", "Взять амулет": "Take amulet",
    "Не брать": "Don't take", "РАССКАЗАТЬ": "TELL",
    "ПРОМОЛЧАТЬ": "STAY SILENT", "Продолжить как есть": "Continue as is",
    "Настроить события": "Configure events", "Выбрать пресет": "Choose preset",
    "Назад": "Back", "Начать": "Start", "Проверка": "Check",
    "День 1": "Day 1", "День 2": "Day 2", "День 3": "Day 3",
    "День 4": "Day 4", "День 5": "Day 5", "Соло": "Solo",
    # осмотры/сложные экраны
    "Проектор": "Projector", "Портрет Есенина": "Yesenin Portrait",
    "Сесть за парту": "Sit at Desk", "Открыть коробку": "Open Box",
    "Хлам": "Junk", "Машина": "Car", "Инструменты": "Tools",
    "Полка": "Shelf", "Тиски": "Vise", "Коробки": "Boxes",
    "Поговорить": "Talk", "Клетка": "Cage", "Осмотреть": "Examine",
    "Зеркало": "Mirror", "Рога": "Horns", "Портрет": "Portrait",
    "Лыжи": "Skis", "Дедушка": "Grandpa", "Подождать": "Wait",
    "Плеер": "Player", "Пианино": "Piano", "Плакат": "Poster",
    "Аквариум": "Aquarium", "Куклы": "Dolls", "Сертификат": "Certificate",
    "Магнитофон": "Tape Recorder", "КРЕСТ": "CROSS", "АМУЛЕТ": "AMULET",
    "ВКЛЮЧИТЬ СВЕТ": "TURN ON LIGHT", "ИГРАТЬ": "PLAY",
    "ПОСМОТРЕТЬ": "LOOK", "ПОЗВАТЬ": "CALL", "НЕ ЗВАТЬ": "DON'T CALL",
    "В ГАРАЖ": "TO GARAGE", "В МИЛИЦИЮ": "TO POLICE",
    "ПОЦЕЛОВАТЬ": "KISS", "ПРИНЯТЬ": "ACCEPT",
    "СПАСТИ ПОЛИНУ": "SAVE POLINA", "СПАСТИ ОЛЮ": "SAVE OLYA",
    "УБИТЬ ЖУЛЬКУ": "KILL ZHULKA", "ПОЩАДИТЬ ЖУЛЬКУ": "SPARE ZHULKA",
    "ОТКРЫТЬ ДВЕРЬ": "OPEN DOOR", "НИКОГО НЕ ВПУСКАТЬ": "LET NO ONE IN",
    "ПОЗВОНИТЬ": "CALL", "ОЛЯ": "OLYA",
    # мини-игры
    "Дело: открой папку": "Case: open the folder",
    "Нажми A, когда милиционер отвернётся": "Press A when the policeman turns away",
    "Охота на гусей": "Goose Hunt",
    "Стреляй по гусям: жми A в нужный момент": "Shoot the geese: press A at the right moment",
    "Гитара": "Guitar", "Попадай в такт и жми A": "Keep the rhythm and press A",
    "Готовка": "Cooking",
    "Жми A, когда курсор в зоне готовности": "Press A when the cursor is in the ready zone",
    "Спасти Катю": "Save Katya",
    "Жми A в нужной зоне, чтобы удержать": "Press A in the zone to hold on",
    "Сделай фото": "Take a Photo",
    "Поймай кадр: жми A в зоне": "Catch the frame: press A in the zone",
    "Собери плакат": "Assemble the Poster",
    "Жми A, когда фрагмент совпадает": "Press A when the piece matches",
}


def tr(s: str) -> str:
    if not s:
        return s
    if LANG != "en":
        return re.sub(r"\{[^}]*\}", "", s)
    res = s
    if s in EN_STRINGS:
        res = EN_STRINGS[s]
    else:
        clean = re.sub(r"\{#[^}]*\}", "", s).strip()
        if clean in EN_STRINGS:
            res = EN_STRINGS[clean]
        elif s in EN_EXTRA:
            res = EN_EXTRA[s]
        elif clean in EN_EXTRA:
            res = EN_EXTRA[clean]
    return re.sub(r"\{[^}]*\}", "", res)


SCREEN_LOCAL_RE = re.compile(r"\b(?:\w+_hover|eyes_visible|scare_anim|is_tapped|ret|lbl|options)\b")


def _ast_chain(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return list(reversed(parts))
    return None


def _tuple_key(node, day_code):
    if not isinstance(node, (ast.Tuple, ast.List)):
        return None
    vals = []
    for elt in node.elts:
        if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
            vals.append(elt.value)
        elif isinstance(elt, ast.Attribute):
            chain = _ast_chain(elt)
            if chain == ["story_manager", "day_code"]:
                vals.append(day_code)
            else:
                return None
        elif isinstance(elt, ast.Name) and elt.id == "day_code":
            vals.append(day_code)
        else:
            return None
    if not vals:
        return None
    return "m:" + "|".join(vals)


def _var_key(node):
    if isinstance(node, ast.Name):
        return "v:" + node.id
    if isinstance(node, ast.Attribute):
        chain = _ast_chain(node)
        if chain and chain[0] == "persistent" and len(chain) == 2:
            return "p:" + chain[1]
    return None


def _expr_to_rpn_node(node, day_code):
    if isinstance(node, ast.Call):
        fn = node.func
        if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name):
            base, attr = fn.value.id, fn.attr
            if base in ("Flags", "SceneFlags") and attr in ("Has", "Seen") and node.args:
                arg = node.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    prefix = "s" if base == "SceneFlags" else "g"
                    if attr == "Seen":
                        prefix = prefix.upper()
                    return [f"{prefix}:{arg.value}"]
                return None
            if base == "story_manager" and attr.startswith("IsMarked") and node.args:
                key = _tuple_key(node.args[0], day_code)
                if key:
                    return [f"g:{key}"]
                return None
        return None
    if isinstance(node, ast.Attribute):
        chain = _ast_chain(node)
        if chain and chain[0] == "persistent" and len(chain) == 2:
            return [f"g:p:{chain[1]}"]
        chain2 = _ast_chain(node)
        if chain2 and chain2[0] == "config":
            return ["f"]
        return None
    if isinstance(node, ast.Name):
        return [f"g:v:{node.id}"]
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool):
            return ["t"] if node.value else ["f"]
        return None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        sub = _expr_to_rpn_node(node.operand, day_code)
        return (sub + ["!"]) if sub is not None else None
    if isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
        out = []
        op_tok = "&" if isinstance(node.op, ast.And) else "|"
        for idx, val in enumerate(node.values):
            sub = _expr_to_rpn_node(val, day_code)
            if sub is None:
                return None
            out.extend(sub)
            if idx > 0:
                out.append(op_tok)
        return out
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and len(node.comparators) == 1:
        op = node.ops[0]
        left, right = node.left, node.comparators[0]
        if isinstance(op, (ast.Is, ast.IsNot)) and isinstance(right, ast.Constant) and right.value is None:
            sub = _expr_to_rpn_node(left, day_code)
            if sub is None:
                return None
            return sub if isinstance(op, ast.IsNot) else sub + ["!"]
        if isinstance(op, (ast.Eq, ast.NotEq)):
            if isinstance(right, ast.Constant) and isinstance(right.value, bool):
                sub = _expr_to_rpn_node(left, day_code)
                if sub is None:
                    return None
                truth = (isinstance(op, ast.Eq) and right.value) or (isinstance(op, ast.NotEq) and not right.value)
                return sub if truth else sub + ["!"]
            if isinstance(right, ast.Constant) and isinstance(right.value, str):
                vk = _var_key(left)
                if vk:
                    tok = [f"g:sv:{vk}={right.value}"]
                    return tok if isinstance(op, ast.Eq) else tok + ["!"]
            if isinstance(left, ast.Constant) and isinstance(left.value, str):
                vk = _var_key(right)
                if vk:
                    tok = [f"g:sv:{vk}={left.value}"]
                    return tok if isinstance(op, ast.Eq) else tok + ["!"]
        return None
    if isinstance(node, ast.Subscript):
        return None
    return None


def expr_to_rpn(expr: str, day_code: str):
    try:
        node = ast.parse(expr.strip(), mode="eval").body
    except Exception:
        return None
    if isinstance(node, ast.Name) and node.id == "True":
        return ["t"]
    if isinstance(node, ast.Name) and node.id == "False":
        return ["f"]
    return _expr_to_rpn_node(node, day_code)


def rpn_to_text(tokens: List[str]) -> str:
    if not tokens:
        return "@f"
    return "@" + ";".join(tokens)


def _line_indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _block_end(lines: List[str], idx: int, limit: int, indent: int) -> int:
    j = idx + 1
    k = j
    while k < limit:
        if not lines[k].strip():
            k += 1
            continue
        if _line_indent(lines[k]) <= indent:
            break
        k += 1
    return k


def blank_python_blocks(lines: List[str]) -> List[str]:
    """Заменяет блоки python:/init python: пустыми строками, сохраняя нумерацию.

    Декомпилятор иногда выравнивает продолжения выражений в скобках по нулю;
    без этого get_block ошибочно завершает внешний блок на такой строке.
    """
    out = list(lines)
    n = len(lines)
    i = 0
    while i < n:
        raw = lines[i]
        m = re.match(r"^(\s*)(?:init(?:\s+-?\d+)?\s+)?python(?:\s+[^:]*)?\s*:\s*$", raw)
        if m:
            indent = len(m.group(1))
            out[i] = ""
            k = i + 1
            acc = ""
            while k < n:
                ln = lines[k]
                if not ln.strip():
                    out[k] = ""
                    k += 1
                    continue
                ind = len(ln) - len(ln.lstrip(" "))
                if _expr_balanced(acc) and ind <= indent:
                    break
                acc += "\n" + ln.strip()
                out[k] = ""
                k += 1
            i = k
            continue
        i += 1
    return out


def load_interactive_captions() -> Dict[str, str]:
    """Находит подписи для InteractiveButtonSettings(var, caption=...)."""
    res: Dict[str, str] = {}
    for sub in ("scene", "sys"):
        folder = SCRIPT_DIR / sub
        if not folder.exists():
            continue
        for pf in sorted(folder.glob("*.rpy")):
            try:
                lines = pf.read_text(encoding="utf-8", errors="ignore").splitlines()
            except Exception:
                continue
            for i, ln in enumerate(lines):
                m = re.search(r"([A-Za-z_]\w*)\s*=\s*InteractiveButtonSettings\s*\(", ln)
                if not m:
                    continue
                var = m.group(1)
                for j in range(i, min(len(lines), i + 25)):
                    cm = re.search(r'caption\s*=\s*_\(\s*"((?:[^"\\]|\\.)*)"', lines[j])
                    if not cm:
                        cm = re.search(r'caption\s*=\s*"((?:[^"\\]|\\.)*)"', lines[j])
                    if cm:
                        cap = re.sub(r"\{[^}]*\}", "", cm.group(1)).strip()
                        if cap:
                            res[var] = cap
                        break
                    if ") " in lines[j] or lines[j].strip() == ")":
                        break
    return res


INTERACTIVE_CAPTIONS = load_interactive_captions()

VISUAL_SHOW_SCREENS = {
    "center_text", "memory_ramka", "day5_continue_button",
    "hide_eyes", "day2_scare_trees", "incar_polina", "black_scr",
    "d5_polina_phone_display", "stove_healths", "cook_g",
    "goosehunt_hunting", "goosehunt_ui", "goosehunt_msg_getready",
    "goosehunt_msg_perfect", "goosehunt_msg_points", "goosehunt_msg_round",
    "vt_frame", "scr_guitar_minigame_strings", "puzzle_cipher",
    "puzzle_static", "starrise", "flash", "Disclaimer",
}


def is_show_interactive_screen(name: str) -> bool:
    if name in VISUAL_SHOW_SCREENS:
        return False
    if name.startswith("StoryExplainer"):
        return False
    return name in MENU_SCREENS_GLOBAL


MENU_SCREENS_GLOBAL: Dict[str, object] = {}

LABEL_CAPTIONS = {
    "d3_look_projector": "Проектор",
    "d3_look_esenin": "Портрет Есенина",
    "d3_look_box": "Коробка",
    "day_3_continue": "Сесть за парту",
    "open_box_table": "Открыть коробку",
    "d4_garage_lookaround.junk": "Хлам",
    "d4_garage_lookaround.car": "Машина",
    "d4_garage_lookaround.tools": "Инструменты",
    "d4_garage_lookaround.shelf": "Полка",
    "d4_garage_lookaround.tiski": "Тиски",
    "d4_garage_lookaround.boxes": "Коробки",
    "d4_police_lookaround.cage": "Клетка",
    "d4_police_lookaround.mask": "Маска",
    "d4_police_lookaround.notices": "Объявления",
    "d4_polhouse_lookaround.mirror": "Зеркало",
    "d4_polhouse_lookaround.horns": "Рога",
    "d4_polhouse_lookaround.portrait": "Портрет",
    "d4_polhouse_lookaround.ski": "Лыжи",
    "d4_polhouse_lookaround.grandfather": "Дедушка",
    "d4_polhouse_lookaround.telephone": "Телефон",
    "d4_polhouse_lookaround2.player": "Плеер",
    "d4_polhouse_lookaround2.piano": "Пианино",
    "d4_polhouse_lookaround2.poster": "Плакат",
    "event_m_katya_lookaround.aqua": "Аквариум",
    "event_m_katya_lookaround.mirror": "Зеркало",
    "event_m_katya_lookaround.dollh": "Куклы",
    "event_m_katya_lookaround.certif": "Сертификат",
    "event_m_katya_lookaround.musicb": "Магнитофон",
    "loop_right2": "Продолжить",
    "jump": "Продолжить",
}

SCREEN_TITLES = {
    "day1_choice_book": "Книга",
    "room_night_1": "Комната ночью",
    "day2_nightmare_open": "Кошмар",
    "day3_photorobot": "Фоторобот",
    "day3_door_peephole": "Дверной глазок",
    "day3_open_box": "Коробка",
    "day3_dendy_btn": "Dendy",
    "day3_dendy_turnoff": "Выключить Dendy",
    "day3_observe": "Класс",
    "day4_garage_lighton": "Гараж",
    "day4_garagein_observe": "Осмотр гаража",
    "day4_police_observe": "Милиция",
    "day4_polhouse_observe": "Дом Полины",
    "day4_polhouse_observe2": "Комната Полины",
    "day4_ded_door": "Дверь деда",
    "day4_open_stora": "Штора",
    "day4_polina_kiss": "Полина",
    "day5_door": "Дверь",
    "day5_fridge": "Холодильник",
    "day5_freezer": "Морозилка",
    "day5_pantry": "Кладовка",
    "day5_katya_observe": "Комната Кати",
    "day5_m_polina_phone": "Телефон",
    "d5_polina_phone_display": "Телефон",
    "d5_end": "Конец",
    "gazeta": "Газета",
    "big_bro_see_you": "Tiny Bunny",
    "black_scr": "Тьма",
}


def _extract_screen_options(lines: List[str], start: int, end: int, base_indent: int):
    opts = []
    seen = set()

    def add_option(cap, target, cond):
        cap = re.sub(r"\{[^}]*\}", "", cap or "").strip()
        cap = cap.replace('\\"', '"')
        if not cap or cap == target:
            cap = LABEL_CAPTIONS.get(target, cap)
        if not cap:
            cap = target if target != "__RETURN__" else "Продолжить"
        key = (cap, target, cond)
        if key in seen:
            return
        seen.add(key)
        opts.append((cap, target, cond))

    def find_action(block_lines):
        target = None
        for l in block_lines:
            s = l.strip()
            m = re.search(r"\bJump\(\s*['\"]([^'\"]+)['\"]", s)
            if m:
                target = m.group(1)
                break
            if re.search(r"\bReturn\s*\(", s):
                target = "__RETURN__"
                break
        return target

    def find_caption(block_lines):
        for l in block_lines:
            s = l.strip()
            m = re.match(r"^text\s+_\(\s*\"((?:[^\"\\]|\\.)*)\"\s*\)", s)
            if not m:
                m = re.match(r"^text\s+\"((?:[^\"\\]|\\.)*)\"", s)
            if m and m.group(1).strip():
                return m.group(1)
        return ""

    def parse_cond(cond_lines, locals_set):
        # Возвращает выражение условия, если оно игровое; локальные hover-условия
        # экрана игнорируем (иначе кнопка может исчезнуть из меню).
        if not cond_lines:
            return None
        expr = cond_lines[-1]
        if expr is None:
            return None
        if SCREEN_LOCAL_RE.search(expr) or any(re.search(r"\b" + re.escape(x) + r"\b", expr) for x in locals_set):
            return None
        return expr

    def combine(outer, inner):
        if inner is None:
            return outer
        if outer is None:
            return inner
        return f"({outer}) and ({inner})"

    def walk(a: int, b: int, indent: int, cond):
        i = a
        while i < b:
            while i < b and not lines[i].strip():
                i += 1
            if i >= b:
                break
            raw = lines[i]
            ind = _line_indent(raw)
            if ind < indent:
                break
            if ind > indent:
                i += 1
                continue
            s = raw.strip()
            if s.startswith("#"):
                i += 1
                continue

            if s.startswith("if "):
                # цепочка if/elif/else на одном уровне
                cur = i
                branches = []
                chain_end = i + 1
                while True:
                    ls = lines[cur].strip()
                    if ls.startswith("if "):
                        c = ls[3:].rstrip(":").strip()
                    elif ls.startswith("elif "):
                        c = ls[5:].rstrip(":").strip()
                    elif ls.startswith("else:"):
                        c = "True"
                    else:
                        break
                    blk_end = _block_end(lines, cur, b, indent)
                    body_start = cur + 1
                    while body_start < blk_end and not lines[body_start].strip():
                        body_start += 1
                    if body_start >= blk_end:
                        body_indent = indent + 4
                    else:
                        body_indent = _line_indent(lines[body_start])
                    branches.append((c, body_start, blk_end, body_indent))
                    nxt = blk_end
                    while nxt < b and not lines[nxt].strip():
                        nxt += 1
                    if nxt < b and _line_indent(lines[nxt]) == indent and \
                            (lines[nxt].strip().startswith("elif ") or lines[nxt].strip().startswith("else:")):
                        cur = nxt
                        continue
                    chain_end = nxt
                    break
                for c, bs, be, bi in branches:
                    # упрощаем локальные условия
                    ce = c
                    if ce == "True":
                        ce = None
                    if ce and (SCREEN_LOCAL_RE.search(ce) or any(re.search(r"\b" + re.escape(x) + r"\b", ce) for x in locals_set)):
                        # локальная ветка: для неё условие не накладываем
                        ce = None
                    walk(bs, be, bi, combine(cond, ce))
                i = chain_end
                continue

            if re.match(r"^(button|imagebutton|hotspot)\b.*:\s*$", s):
                be = _block_end(lines, i, b, indent)
                block_lines = lines[i + 1:be]
                target = find_action(block_lines)
                if target:
                    cap = find_caption(block_lines)
                    add_option(cap, target, cond)
                i = be
                continue

            if re.match(r"^textbutton\b", s):
                target = find_action([raw])
                if target:
                    m = re.search(r"textbutton\s+_?\(\s*\"([^\"]+)\"", s)
                    cap = m.group(1) if m else ""
                    add_option(cap, target, cond)
                i += 1
                continue

            if re.match(r"^(imagemap|fixed|vbox|hbox|frame|window|grid|viewport|side|button|imagebutton|hotspot)\b.*:\s*$", s):
                be = _block_end(lines, i, b, indent)
                bs = i + 1
                while bs < be and not lines[bs].strip():
                    bs += 1
                bi = _line_indent(lines[bs]) if bs < be else indent + 4
                walk(bs, be, bi, cond)
                i = be
                continue

            i += 1

    # локальные переменные экрана
    locals_set = set()
    for l in lines[start:end]:
        m = re.match(r"^\s*default\s+([A-Za-z_]\w*)\s*=", l)
        if m:
            locals_set.add(m.group(1))

    first_nonblank = start
    while first_nonblank < end and not lines[first_nonblank].strip():
        first_nonblank += 1
    body_indent = _line_indent(lines[first_nonblank]) if first_nonblank < end else base_indent
    walk(first_nonblank, end, body_indent, None)
    if not opts:
        add_option("Продолжить", "__RETURN__", None)
    return opts


def autoload_game_screens() -> Dict[str, Tuple[str, List[Tuple[str, str, str]]]]:
    path = SCRIPT_DIR / "sys/sys_game_screens.rpy"
    if not path.exists():
        return {}
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    result = {}
    i = 0
    while i < len(lines):
        raw = lines[i]
        s = raw.strip()
        m = re.match(r"^screen\s+([A-Za-z_]\w*)\s*(?:\([^)]*\))?\s*:", s)
        if m and _line_indent(raw) == 0:
            name = m.group(1)
            j = i + 1
            while j < len(lines):
                line = lines[j]
                if line.strip() and _line_indent(line) == 0 and not line.lstrip().startswith("#"):
                    break
                j += 1
            opts = _extract_screen_options(lines, i + 1, j, 4)
            result[name] = (SCREEN_TITLES.get(name, name), opts)
            i = j
            continue
        i += 1
    return result


# Ручные уточнения для экранов, где автоматический разбор подписей неточен.
MANUAL_SCREEN_OVERRIDES = {
    "day2_choice_candy_or_refuse": ("Конфета", [
        ("ВЗЯТЬ", "bunny2_take1", "-"),
        ("ОТКАЗАТЬСЯ", "bunny2_cancel1", "-"),
    ]),
    "day2_choice_fight_or_submit": ("Семён", [
        ("СТЕРПЕТЬ", "bunny2_semen_lose", "-"),
        ("ДАТЬ ОТПОР", "bunny2_semen_fight", "-"),
    ]),
    "day2_choice_polina_or_fox": ("Выбор", [
        ("Ботинки", "shoes_see", "-"),
        ("Ведро", "bucket_see", "-"),
        ("Самолётик", "airplane_see", "-"),
        ("ПОЛИНА", "bunny2_polina_win", "-"),
        ("АЛИСА", "bunny2_fox_win", "-"),
    ]),
    "day2_choice_mask_or_not": ("Маска", [
        ("Послать", "bunny2_skip_mask", "Flags.Has(\"fight\")"),
        ("НАДЕТЬ", "bunny2_take_mask", "-"),
    ]),
    "school_night_1": ("У школы", [
        ("Старшеклассники", "bunny_school_night_gopniks", "-"),
        ("Мужчина", "bunny_school_night_witness", "not SceneFlags.Has(\"witness school\")"),
        ("Гнездо", "bunny_school_night_nest", "-"),
        ("Чёрная Волга", "bunny_school_night_dog", "-"),
        ("Войти в школу", "bunny_school_inside1", "-"),
    ]),
    "read_attention": ("Объявление", [
        ("ПРОЧИТАТЬ", "__RETURN__", "-"),
    ]),
    "day2_nightmare_open": ("Дверь", [
        ("ОТКРЫТЬ", "__RETURN__", "-"),
    ]),
    "day2_garage_open": ("Гараж", [
        ("ПОСТУЧАТЬ", "__RETURN__", "-"),
    ]),
    "day2_album_paint": ("Альбом", [
        ("РИСОВАТЬ", "__RETURN__", "-"),
    ]),
    "day2_scare_trees": ("Деревья", [
        ("ИДТИ ДАЛЬШЕ", "__RETURN__", "-"),
    ]),
    "day3_doc_open": ("Документ", [
        ("ОТКРЫТЬ", "__RETURN__", "-"),
    ]),
    "day3_door_peephole": ("Дверной глазок", [
        ("ПОСМОТРЕТЬ", "__RETURN__", "-"),
    ]),
    "day3_open_box": ("Коробка", [
        ("ОТКРЫТЬ", "open_box_table", "-"),
    ]),
    "day3_dendy_btn": ("Dendy", [
        ("ИГРАТЬ", "__RETURN__", "-"),
    ]),
    "day3_observe": ("Класс", [
        ("Проектор", "d3_look_projector", "-"),
        ("Портрет Есенина", "d3_look_esenin", "-"),
        ("Коробка", "d3_look_box", "-"),
        ("Сесть за парту", "day_3_continue", "-"),
    ]),
    "day4_garage_lighton": ("Гараж", [
        ("ВКЛЮЧИТЬ СВЕТ", "__RETURN__", "-"),
    ]),
    "day4_garagein_observe": ("Осмотр гаража", [
        ("Хлам", "d4_garage_lookaround.junk", "-"),
        ("Машина", "d4_garage_lookaround.car", "-"),
        ("Инструменты", "d4_garage_lookaround.tools", "-"),
        ("Полка", "d4_garage_lookaround.shelf", "-"),
        ("Тиски", "d4_garage_lookaround.tiski", "-"),
        ("Коробки", "d4_garage_lookaround.boxes", "-"),
        ("Поговорить", "d4_garage_followup", "-"),
    ]),
    "day4_police_observe": ("Милиция", [
        ("Клетка", "d4_police_lookaround.cage", "-"),
        ("Маска", "d4_police_lookaround.mask", "-"),
        ("Осмотреть", "d4_police_followup", "-"),
    ]),
    "day4_polhouse_observe": ("Дом Полины", [
        ("Зеркало", "d4_polhouse_lookaround.mirror", "-"),
        ("Рога", "d4_polhouse_lookaround.horns", "-"),
        ("Портрет", "d4_polhouse_lookaround.portrait", "-"),
        ("Лыжи", "d4_polhouse_lookaround.ski", "-"),
        ("Дедушка", "d4_polhouse_lookaround.grandfather", "-"),
        ("Телефон", "d4_polhouse_lookaround.telephone", "-"),
        ("Подождать", "d4_polhouse_followup", "-"),
    ]),
    "day4_polhouse_observe2": ("Комната Полины", [
        ("Плеер", "d4_polhouse_lookaround2.player", "-"),
        ("Пианино", "d4_polhouse_lookaround2.piano", "-"),
        ("Плакат", "d4_polhouse_lookaround2.poster", "-"),
        ("Осмотреть", "d4_polhouse_followup2", "-"),
    ]),
    "day4_ded_door": ("Дверь деда", [
        ("ОТКРЫТЬ", "__RETURN__", "-"),
    ]),
    "day4_open_stora": ("Штора", [
        ("ОТКРЫТЬ", "__RETURN__", "-"),
    ]),
    "day5_freezer": ("Морозилка", [
        ("ОТКРЫТЬ", "__RETURN__", "-"),
    ]),
    "day5_katya_observe": ("Комната Кати", [
        ("Аквариум", "event_m_katya_lookaround.aqua", "-"),
        ("Зеркало", "event_m_katya_lookaround.mirror", "-"),
        ("Куклы", "event_m_katya_lookaround.dollh", "-"),
        ("Сертификат", "event_m_katya_lookaround.certif", "-"),
        ("Магнитофон", "event_m_katya_lookaround.musicb", "-"),
        ("Осмотреть", "event_m_katya_followup", "-"),
    ]),
    "day5_faith_cross_or_heresy": ("Крест или амулет", [
        ("КРЕСТ", "event_monsters_faith_cross", "-"),
        ("АМУЛЕТ", "event_monsters_faith_amulet", "-"),
    ]),
}


def main():
    global CUR_DAY
    if not ARCHIVE.exists():
        sys.exit("Не найден archive.rpa лицензионной копии игры")
    day_sel = os.environ.get("TB_DAY", "1")
    scene_map = {
        "1": DAY1,
        "2": SCRIPT_DIR / "scene/scene_day_2.rpy",
        "3": SCRIPT_DIR / "scene/scene_day_3.rpy",
        "4": SCRIPT_DIR / "scene/scene_day_4.rpy",
        "5": SCRIPT_DIR / "scene/scene_day_5.rpy",
    }
    scene_path = Path(os.environ["TB_SCENE"]) if os.environ.get("TB_SCENE") else scene_map.get(day_sel, DAY1)
    CUR_DAY = os.environ.get("TB_DAYCODE", f"day{day_sel}")
    # очистка romfs (если не просят переиспользовать уже готовые кадры)
    keep_existing = os.environ.get("TB_KEEP_EXISTING") == "1"
    if OUT.exists() and not keep_existing:
        shutil.rmtree(OUT)
    FRAMES.mkdir(parents=True, exist_ok=True)
    AUDIO.mkdir(parents=True, exist_ok=True)

    lines = scene_path.read_text(encoding="utf-8").splitlines()
    util_map = {
        "2": [SCRIPT_DIR / "scene/scene_day_2_nightmare_util.rpy"],
        "3": [SCRIPT_DIR / "scene/scene_day_3_beasts_util.rpy"],
        "4": [SCRIPT_DIR / "scene/scene_day_4_stars_util.rpy"],
    }
    if not os.environ.get("TB_SCENE") or os.environ.get("TB_UTIL") == "1":
        for up in util_map.get(day_sel, []):
            if up.exists():
                lines = lines + ["", "# ---- util: " + up.name + " ----", ""] + up.read_text(encoding="utf-8").splitlines()
    lines = blank_python_blocks(lines)
    use_day1_slice = (day_sel == "1" and
                      (not os.environ.get("TB_SCENE") or os.environ.get("TB_SLICE_DAY1") == "1"))
    if use_day1_slice:
        end = min(SLICE_END_LINE, len(lines))
        # найти начало label day_1
        start = next(i for i, l in enumerate(lines) if l.strip() == "label day_1:")
    else:
        end = len(lines)
        start = -1

    st = State()
    events: List[str] = []
    frame_keys: Dict[tuple, int] = {}
    frame_states: List[Tuple[int, State]] = []
    rare_frames: List[Tuple[int, State]] = []
    last_frame_id = -1
    pending_voice: Optional[str] = None
    used_audio = set()
    used_audio.add("font/russia.ttf")
    queued: Dict[str, str] = {}
    needs_flush = False
    dialogue_count = 0

    def flush(force=False):
        nonlocal last_frame_id, needs_flush
        key = st.key()
        if not force and last_frame_id >= 0 and frame_keys.get(key) == last_frame_id:
            needs_flush = False
            st.pending_with_ms = 0
            return
        # Анимированное изображение: создаём последовательные кадры и событие
        # FRAME с дополнительным полем "count,delay_ms,loop".
        if st.anim and st.anim.get("layer_key") in st.layers:
            frames = st.anim.get("frames") or []
            loop = bool(st.anim.get("loop", True))
            if len(frames) >= 2:
                max_frames = 32
                if len(frames) > max_frames:
                    idxs = sorted(set(int(round(i * (len(frames) - 1) / (max_frames - 1)))
                                      for i in range(max_frames)))
                    total_ms = sum(max(1, d) for _r, d in frames)
                    delay_ms = max(1, int(round(total_ms / max(1, len(idxs)))))
                    sampled = [(frames[k][0], delay_ms) for k in idxs]
                else:
                    sampled = [(r, max(1, int(d))) for r, d in frames]
                    total_ms = sum(d for _r, d in sampled)
                    delay_ms = max(1, int(round(total_ms / len(sampled))))
                start_fid = len(frame_states)
                layer_key = st.anim["layer_key"]
                for fref, _d in sampled:
                    fid = len(frame_states)
                    snap = State()
                    snap.layers = {k: dict(v) for k, v in st.layers.items()}
                    snap.layers[layer_key] = dict(snap.layers[layer_key])
                    snap.layers[layer_key]["ref"] = fref
                    snap.layer_alpha = dict(st.layer_alpha)
                    snap.screen = {k: (tuple(v) if isinstance(v, tuple) else v) for k, v in st.screen.items()}
                    snap.fx_flags = set(st.fx_flags)
                    frame_states.append((fid, snap))
                frame_keys[key] = start_fid
                fade = st.pending_with_ms
                fx = frame_effects(st)
                events.append(f"FRAME\t{start_fid}\t{fade}\t{fx}\t{len(sampled)},{delay_ms},{1 if loop else 0}")
                last_frame_id = start_fid
                st.pending_with_ms = 0
                needs_flush = False
                return
        if key in frame_keys:
            fid = frame_keys[key]
        else:
            fid = len(frame_states)
            frame_keys[key] = fid
            # сохраняем снимок состояния
            snap = State()
            snap.layers = {k: dict(v) for k, v in st.layers.items()}
            snap.layer_alpha = dict(st.layer_alpha)
            snap.screen = {k: (tuple(v) if isinstance(v, tuple) else v) for k, v in st.screen.items()}
            snap.fx_flags = set(st.fx_flags)
            frame_states.append((fid, snap))
        fade = st.pending_with_ms
        fx = frame_effects(st)
        events.append(f"FRAME\t{fid}\t{fade}\t{fx}")
        last_frame_id = fid
        st.pending_with_ms = 0
        needs_flush = False

    i = (start + 1) if use_day1_slice else end
    while i < end:
        raw = lines[i]
        if not raw.strip():
            i += 1
            continue
        if raw.strip().startswith("label bunny_hall_day1_prepare"):
            break
        indent = len(raw) - len(raw.lstrip(" "))
        s = raw.strip()
        # блок под show/scene
        block: List[str] = []
        j = i + 1
        if s.endswith(":"):
            while j < end:
                nxt = lines[j]
                if not nxt.strip():
                    j += 1
                    continue
                nind = len(nxt) - len(nxt.lstrip(" "))
                if nind <= indent:
                    break
                block.append(nxt)
                j += 1
        # --- $ python / pause / call screen ---
        if s.startswith("$ "):
            py = s[2:].strip()
            m = re.search(r"renpy\.pause\(\s*([0-9.]+)", py)
            if m:
                flush()
                events.append(f"PAUSE\t{int(float(m.group(1)) * 1000)}\t1")
            elif "ui.interact" in py:
                flush()
                events.append(f"WAIT\t{tr('Начать')}")
            i = j
            continue
        if re.match(r"^pause\s+[0-9.]+\s*$", s):
            flush()
            ms = int(float(s.split()[1]) * 1000)
            events.append(f"PAUSE\t{ms}\t1")
            i = j
            continue
        if s.startswith("call screen day1_choice_book"):
            # экран рисует книгу и Антона поверх master
            st.screen["book"] = True
            flush()
            events.append(f"CHOICE\t{tr('Убрать книгу')}")
            st.screen["book"] = False
            i = j
            continue
        if s.startswith("call screen room_night_1"):
            st.screen["open_hint"] = True
            flush()
            events.append(f"CHOICE\t{tr('Открыть штору')}")
            st.screen["open_hint"] = False
            i = j
            continue
        # --- show/hide screen ---
        m = re.match(r"^(show|hide)\s+screen\s+(\w+)(.*)$", s)
        if m:
            verb, name, rest = m.group(1), m.group(2), m.group(3)
            if name == "memory_ramka":
                st.screen["ramka"] = (verb == "show")
            elif name == "center_text":
                if verb == "show":
                    tm = re.search(r'\(_\("([^"]*)"\)(.*)\)', rest)
                    txt = tm.group(1) if tm else ""
                    invert = "invert=True" in rest
                    st.screen["title"] = (tr(txt), invert)
                else:
                    st.screen["title"] = None
            elif name == "day5_continue_button":
                if verb == "show":
                    st.screen["button"] = (tr("Начать"), "invert=True" in rest)
                else:
                    st.screen["button"] = None
            # после показа/скрытия экрана не сбрасываем кадр сразу: with Dissolve относится к нему
            mw = re.search(r"with\s+Dissolve\(([0-9.]+)\)", s)
            if mw:
                st.pending_with_ms = int(float(mw.group(1)) * 1000)
            needs_flush = True
            i = j
            continue
        # --- play/queue/stop ---
        if re.match(r"^(play|queue|stop)\s+\w+", s):
            rel = parse_audio_command(s, events, queued)
            if rel:
                used_audio.add(rel)
            i = j
            continue
        if s.startswith("voice "):
            vm = re.search(r'"([^"]+)"', s)
            if vm:
                pending_voice = vm.group(1)
                used_audio.add(pending_voice)
            i = j
            continue
        if s.startswith("window ") or s.startswith("label ") or s.startswith("play music"):
            i = j
            continue
        # --- scene/show/hide ---
        m = re.match(r"^(scene|show|hide)\s+(.*)$", s)
        if m and not s.startswith(("show screen", "hide screen")):
            cmd, arg = m.group(1), m.group(2)
            # убрать хвост with ...
            wm = re.search(r"\s+with\s+(.+)$", arg)
            if wm:
                with_expr = wm.group(1)
                dm = re.search(r"(?i)Dissolve\s*\(([^)]*)\)", with_expr)
                if dm:
                    try:
                        st.pending_with_ms = int(float(dm.group(1)) * 1000)
                    except ValueError:
                        st.pending_with_ms = 0
                else:
                    st.pending_with_ms = 0
                arg = arg[:wm.start()].strip()
            if cmd == "show" and arg.startswith("layer "):
                layer = arg.split()[1]
                attrs = parse_attrs(block)
                st.layer_alpha[layer] = float(attrs.get("alpha", 1.0))
                needs_flush = True
                i = j
                continue
            parse_scene_command(cmd, arg, block, st)
            needs_flush = True
            i = j
            continue
        if s.startswith("with "):
            wm = re.search(r"Dissolve\s*\(([^)]*)\)", s)
            if wm:
                st.pending_with_ms = int(float(wm.group(1)) * 1000)
            else:
                st.pending_with_ms = 0
            i = j
            continue
        # --- диалог ---
        dm = re.match(r'^(?:([A-Za-z_][A-Za-z0-9_]*)\s+)?("(?:[^"\\]|\\.)*")\s*$', s)
        if dm:
            spk_code = dm.group(1)
            text_raw = dm.group(2)[1:-1].replace('\\"', '"').replace("\\n", " ")
            text = tr(re.sub(r"\{[^}]*\}", "", text_raw))
            speaker = tr(SPEAKERS.get(spk_code, spk_code)) if spk_code else ""
            # визуальный кадр на момент реплики
            flush()
            if pending_voice:
                events.append(f"AUDIO\tvoice\tplay\t{pending_voice}")
                pending_voice = None
            events.append(f"TEXT\t{speaker}\t{text}")
            dialogue_count += 1
            i = j
            continue
        # прочие команды (init, python и т.п.) игнорируем
        i = j

    # ------------------------------------------------------------------
    # Интерактивный сегмент: коридор, кухня, холодильник, выход из дома,
    # лесная развилка и бег к дому (строки 1362-2858).
    # ------------------------------------------------------------------
    MENU_SCREENS = {
        "hall_day_1": ("Коридор", [
            ("Кладовка", "bunny_pantry_day1", "-"),
            ("Юла", "bunny_hall_ula", "-"),
            ("Крест", "bunny_hall_cross", "-"),
            ("Телефон", "bunny_hall_telephone", "-"),
            ("На кухню", "bunny_day1_kitchen", "-"),
            ("Во двор", "__RETURN__", "-s:mom talked"),
            ("Во двор", "bunny_day1_open_door", "+s:mom talked"),
        ]),
        "kitchen_day_1": ("Кухня", [
            ("Календарь", "bunny_kitchen_kalendar", "-"),
            ("Радио", "bunny_kitchen_radio", "-"),
            ("Кроссворд", "bunny_kitchen_gazeta", "-"),
            ("Мама", "bunny_talk_m_in_kitchen1", "-s:mom talked"),
            ("Холодильник", "bunny_come_fridge", "-g:number"),
            ("Дверца холодильника", "bunny_in_fridge_transition", "-"),
            ("В коридор", "bunny_hall_day1_transition", "-"),
        ]),
        "in_fridge_screen1": ("Холодильник", [
            ("Открыть морозилку", "bunny_in_fridge2", "-"),
            ("Обратно", "bunny_day1_kitchen", "-"),
        ]),
        "take_list1": ("Листок с номером", [
            ("Взять листок", "__RETURN__", "-"),
        ]),
        "forest1_screen": ("Лес", [
            ("Взять варежку", "take_anton", "-"),
            ("Убежать", "run_anton", "-"),
        ]),
        "anton_room_day_1": ("Комната Антона", [
            ("Окно", "bunny_anton_room_circle", "-"),
            ("Игрушки", "bunny_anton_room_toys", "-"),
            ("Рисунки", "bunny_anton_room_picture", "-"),
            ("Книга", "bunny_anton_room_book", "-"),
            ("Продолжить", "anton_room_continue1", "-"),
        ]),
        "olya_room_day_1": ("Комната Оли", [
            ("Окно", "bunny_olya_room_circle", "-"),
            ("Медведь", "bunny_olya_room_bear", "-"),
            ("Копилка", "bunny_olya_room_pig", "-"),
            ("Телевизор", "bunny_day1_olya_room_photon", "-"),
        ]),
        "day1_choice_tv_or_peter": ("Телевизор", [
            ("Настроить", "bunny1_pref1", "-"),
            ("Искать", "bunny1_find1", "-"),
        ]),
        "olya_room_day_1_close_circle": ("Окно", [
            ("Закрыть штору", "__RETURN__", "-"),
        ]),
    }
    _auto_screens = autoload_game_screens()
    for _sname, _sdef in _auto_screens.items():
        MENU_SCREENS.setdefault(_sname, _sdef)
    MENU_SCREENS.update(MANUAL_SCREEN_OVERRIDES)
    MENU_SCREENS_GLOBAL.clear()
    MENU_SCREENS_GLOBAL.update(MENU_SCREENS)

    label_pos: Dict[str, int] = {}
    jump_fixups: List[Tuple[int, str]] = []
    call_fixups: List[Tuple[int, str]] = []
    opt_fixups: List[Tuple[int, str, object, str, int]] = []
    mini_fixups: List[list] = []
    next_fixups: List[int] = []
    phone_fixups: List[Tuple[int, str]] = []
    last_puz = [None, None]
    phone_labels: Dict[str, str] = {}
    import glob as _glob
    for _pf in sorted(_glob.glob(str(SCRIPT_DIR / "scene" / "*.rpy"))) + sorted(_glob.glob(str(SCRIPT_DIR / "sys" / "*.rpy"))):
        try:
            _ptext = Path(_pf).read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for _m in re.finditer(r'RegisterNumber\(\s*["\']([^"\']+)["\']\s*,\s*["\']([^"\']+)["\']\s*\)', _ptext):
            phone_labels[_m.group(1)] = _m.group(2)

    def emit(line: str) -> int:
        events.append(line)
        return len(events) - 1

    def emit_condition_tokens(tokens: List[str]):
        for tok in tokens:
            if tok == "t":
                emit("CHK_HAS\tglobal\t__never__")
                emit("CHK_NOT")
            elif tok == "f":
                emit("CHK_HAS\tglobal\t__never__")
            elif tok.startswith("g:"):
                emit(f"CHK_HAS\tglobal\t{tok[2:]}")
            elif tok.startswith("s:"):
                emit(f"CHK_HAS\tscene\t{tok[2:]}")
            elif tok.startswith("G:"):
                emit(f"CHK_SEEN\tglobal\t{tok[2:]}")
            elif tok.startswith("S:"):
                emit(f"CHK_SEEN\tscene\t{tok[2:]}")
            elif tok == "!":
                emit("CHK_NOT")
            elif tok == "&":
                emit("CHK_AND")
            elif tok == "|":
                emit("CHK_OR")

    def compile_condition(expr: str):
        tokens = expr_to_rpn(expr, CUR_DAY)
        if tokens is None:
            tokens = ["f"]
        emit_condition_tokens(tokens)

    def cond_to_option(cond: str) -> str:
        if not cond or cond.strip() in ("", "-"):
            return "-"
        cond = cond.strip()
        if re.match(r"^[+-][sg]:", cond) or cond.startswith("@"):
            return cond
        tokens = expr_to_rpn(cond, CUR_DAY)
        if tokens is None:
            return "@f"
        return rpn_to_text(tokens)

    def tr_opts(opts):
        return [(tr(c), t, d) for c, t, d in opts]

    def emit_menu_header(title: str, opts):
        emit(f"MENU\t{tr(title)}")
        idxs = []
        for _opt in opts:
            idxs.append(emit("OPT\t0\t0\t-"))
        return idxs, len(events)

    def emit_mini(kind, title, hint, rounds, speed, width, lives, succ, fail, abort):
        idx = emit(f"MINI\t{kind}\t{tr(title)}\t{tr(hint)}\t{rounds},{speed},{width},{lives},-1,-1,-1")
        mini_fixups.append([idx, rounds, speed, width, lives, succ, fail, abort])
        return idx

    def flush_menu_like(screen: str):
        st.screen["menu"] = screen
        flush()
        st.screen["menu"] = None

    def compile_menu(screen: str):
        if screen not in MENU_SCREENS:
            title, opts = screen, [("Продолжить", "__RETURN__", "-")]
        else:
            title, opts = MENU_SCREENS[screen]
        st.screen["menu"] = screen
        flush()
        opts_t = tr_opts(opts)
        idxs, return_pc = emit_menu_header(title, opts_t)
        for idx, (cap, target, cond) in zip(idxs, opts_t):
            opt_fixups.append((idx, cap, target, cond_to_option(cond), return_pc))
        st.screen["menu"] = None

    def compile_shown_screen(screen: str, rest: str):
        """Меню для show screen ... + $ ui.interact() (без лишнего кадра)."""
        if screen in ("day5_interactive_button", "day5_interactive_button_in_dark"):
            argm = re.match(r"\s*\(\s*([A-Za-z_]\w*)", rest or "")
            cap = INTERACTIVE_CAPTIONS.get(argm.group(1)) if argm else ""
            if cap:
                title = cap
                opts = [(cap, "__RETURN__", "-")]
            else:
                title, opts = MENU_SCREENS.get(screen, (screen, [("Продолжить", "__RETURN__", "-")]))
        else:
            if screen not in MENU_SCREENS:
                title, opts = screen, [("Продолжить", "__RETURN__", "-")]
            else:
                title, opts = MENU_SCREENS[screen]
        flush()
        opts_t = tr_opts(opts)
        idxs, return_pc = emit_menu_header(title, opts_t)
        for oi, (cap, target, cond) in zip(idxs, opts_t):
            opt_fixups.append((oi, cap, target, cond_to_option(cond), return_pc))

    def emit_assign_bool(key: str, tokens: List[str]):
        emit_condition_tokens(tokens)
        jf = emit("JFALSE\t0")
        emit(f"SET\tglobal\t{key}")
        gi = emit("GOTO\t0")
        events[jf] = f"JFALSE\t{len(events)}"
        emit(f"DROP\tglobal\t{key}")
        events[gi] = f"GOTO\t{len(events)}"

    def _call_num(call: ast.Call):
        if call.args and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, (int, float)):
            return float(call.args[0].value)
        for kw in call.keywords:
            if kw.arg in ("delay", "duration") and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, (int, float)):
                return float(kw.value.value)
        return None

    def _handle_stmt(stmt):
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            call = stmt.value
            fn = call.func
            if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name):
                base, attr = fn.value.id, fn.attr
                if base == "renpy" and attr == "pause":
                    dur = _call_num(call)
                    if dur is not None and dur > 0:
                        flush()
                        emit(f"PAUSE\t{int(dur * 1000)}\t1")
                    return True
                if base == "renpy" and attr == "call_screen" and call.args:
                    arg = call.args[0]
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        compile_menu(arg.value)
                        return True
                if base == "ui" and attr == "interact":
                    flush()
                    emit(f"WAIT\t{tr('Продолжить')}")
                    return True
                if base == "renpy" and attr == "scene" and call.args:
                    arg = call.args[0]
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        st.clear_layer(arg.value)
                    return True
                if base in ("Flags", "SceneFlags") and attr in ("Raise", "Drop", "Reset"):
                    vault = "scene" if base == "SceneFlags" else "global"
                    if attr == "Reset":
                        emit(f"RESET\t{vault}")
                    elif call.args and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str):
                        act = "SET" if attr == "Raise" else "DROP"
                        emit(f"{act}\t{vault}\t{call.args[0].value}")
                    return True
                if base == "story_manager" and attr == "MarkEvent" and call.args:
                    key = _tuple_key(call.args[0], CUR_DAY)
                    if key:
                        emit(f"SET\tglobal\t{key}")
                    return True
                if base in ("renpy",) or base in ("achievement_grant",):
                    return True
            return False

        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            tgt = stmt.targets[0]
            vk = _var_key(tgt)
            if vk is None:
                return False
            val = stmt.value
            if isinstance(val, ast.Constant):
                if isinstance(val.value, bool):
                    if val.value:
                        emit(f"SET\tglobal\t{vk}")
                    else:
                        emit(f"DROP\tglobal\t{vk}")
                    return True
                if isinstance(val.value, str):
                    emit(f"SET\tglobal\tsv:{vk}={val.value}")
                    return True
                if val.value is None:
                    emit(f"DROP\tglobal\t{vk}")
                    return True
                return False
            tokens = _expr_to_rpn_node(val, CUR_DAY)
            if tokens is not None:
                emit_assign_bool(vk, tokens)
                return True
            return False

        if isinstance(stmt, ast.AugAssign):
            return False
        return False

    def handle_py(py: str, st: State):
        py = py.strip()
        if not py:
            return
        handled_any = False
        try:
            tree = ast.parse(py, mode="exec")
            for stmt in tree.body:
                if _handle_stmt(stmt):
                    handled_any = True
        except Exception:
            pass
        if handled_any:
            return
        # запасной разбор строк, которые не разобрал AST
        m = re.search(r"renpy\.pause\s*\(\s*([0-9.]+)", py)
        if m:
            flush()
            emit(f"PAUSE\t{int(float(m.group(1)) * 1000)}\t1")
            return
        if "renpy.call_screen" in py:
            sm = re.search(r"renpy\.call_screen\(\s*['\"]([^'\"]+)['\"]", py)
            if sm:
                compile_menu(sm.group(1))
            return
        if "ui.interact" in py:
            flush()
            emit(f"WAIT\t{tr('Продолжить')}")
            return
        for fm in re.finditer(r'(SceneFlags|Flags)\.(Raise|Drop|Reset)\s*\((?:(["\'])(.*?)\3)?\)', py):
            vault = "scene" if fm.group(1) == "SceneFlags" else "global"
            if fm.group(2) == "Reset":
                emit(f"RESET\t{vault}")
            else:
                act = "SET" if fm.group(2) == "Raise" else "DROP"
                emit(f"{act}\t{vault}\t{fm.group(4)}")
        if 'renpy.scene("master1")' in py:
            st.clear_layer("master1")

    def get_block(idx: int, indent: int, limit: int):
        j = idx + 1
        while j < limit and not lines[j].strip():
            j += 1
        if j >= limit:
            return None
        cind = len(lines[j]) - len(lines[j].lstrip(" "))
        if cind <= indent:
            return None
        k = j
        while k < limit:
            if not lines[k].strip():
                k += 1
                continue
            ind = len(lines[k]) - len(lines[k].lstrip(" "))
            if ind <= indent:
                break
            k += 1
        return j, k, cind

    def transition_ms(text: str) -> Optional[int]:
        m = re.search(r"(?i)Dissolve\s*\(([^)]*)\)", text)
        if m:
            try:
                return int(float(m.group(1)) * 1000)
            except ValueError:
                return 0
        if re.search(r"\bNone\b", text) or re.search(r"(?i)\b(?:dissolve|vpunch|hpunch|fade)\b", text):
            return 0
        return None

    cur_label = [None]
    pending_screen = [None]

    def compile_block(idx: int, limit: int, indent: int) -> int:
        nonlocal pending_voice, dialogue_count
        while idx < limit:
            while idx < limit and not lines[idx].strip():
                idx += 1
            if idx >= limit:
                break
            raw = lines[idx]
            cur_indent = len(raw) - len(raw.lstrip(" "))
            if cur_indent < indent:
                break
            if cur_indent > indent:
                idx += 1
                continue
            s = raw.strip()

            lm = re.match(r"^label\s+([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*(?:\([^)]*\))?\s*(?:hide)?\s*:\s*$", s)
            if lm:
                lname = lm.group(1)
                label_pos[lname] = len(events)
                old_lab = cur_label[0]
                cur_label[0] = lname
                blk = get_block(idx, indent, limit)
                if blk is None:
                    idx += 1
                else:
                    j, k, cind = blk
                    idx = compile_block(j, k, cind)
                cur_label[0] = old_lab
                continue

            if s.startswith("if "):
                branches = []
                cur = idx
                chain_end = idx + 1
                while True:
                    line_s = lines[cur].strip()
                    if line_s.startswith("if "):
                        cond = line_s[3:].rstrip(":").strip()
                    elif line_s.startswith("elif "):
                        cond = line_s[5:].rstrip(":").strip()
                    elif line_s.startswith("else:"):
                        cond = None
                    else:
                        break
                    blk = get_block(cur, indent, limit)
                    if blk is None:
                        j, k, cind = cur + 1, cur + 1, None
                    else:
                        j, k, cind = blk
                    branches.append((cond, j, k, cind))
                    nxt = k
                    while nxt < limit and not lines[nxt].strip():
                        nxt += 1
                    if cond is not None and nxt < limit and \
                            len(lines[nxt]) - len(lines[nxt].lstrip(" ")) == indent and \
                            (lines[nxt].strip().startswith("elif ") or lines[nxt].strip().startswith("else:")):
                        cur = nxt
                        continue
                    chain_end = nxt
                    break
                end_jumps = []
                for cond, j, k, cind in branches:
                    if cond is not None:
                        compile_condition(cond)
                        jf_idx = emit("JFALSE\t0")
                        if cind is not None:
                            compile_block(j, k, cind)
                        goto_idx = emit("GOTO\t0")
                        end_jumps.append(goto_idx)
                        events[jf_idx] = f"JFALSE\t{len(events)}"
                    else:
                        if cind is not None:
                            compile_block(j, k, cind)
                end_pos = len(events)
                for gi in end_jumps:
                    events[gi] = f"GOTO\t{end_pos}"
                idx = chain_end
                continue

            blk = get_block(idx, indent, limit)
            next_idx = blk[1] if blk else idx + 1
            block_lines = lines[idx + 1:blk[1]] if blk else []
            s_cmd = s[:-1].strip() if s.endswith(":") else s
            if os.environ.get("TB_TRACE"):
                try:
                    _ts, _te = [int(x) for x in os.environ["TB_TRACE"].split("-")]
                    if _ts <= idx + 1 <= _te:
                        print(f"TRACE line {idx+1} ind={cur_indent} next={next_idx+1} {s_cmd[:60]!r}", flush=True)
                except Exception:
                    pass

            if s_cmd == "python" or s_cmd.startswith("python "):
                # Пропускаем весь python-блок, включая многострочные выражения
                # в скобках, которые decompiler может выровнять по нулю.
                k = idx + 1
                acc = ""
                while k < limit:
                    ln = lines[k]
                    if not ln.strip():
                        k += 1
                        continue
                    ind = len(ln) - len(ln.lstrip(" "))
                    if os.environ.get("TB_TRACE") and 21515 <= k + 1 <= 21525:
                        print(f"PYTRACE k={k+1} ind={ind} bal={_expr_balanced(acc)} indent={indent} {ln.strip()[:40]!r}", flush=True)
                    if _expr_balanced(acc) and ind <= indent:
                        break
                    acc += "\n" + ln.strip()
                    k += 1
                idx = k
                continue

            if s_cmd.startswith("$ "):
                _py = s_cmd[2:].strip()
                if "ui.interact" in _py and pending_screen[0] is not None:
                    _sname, _srest = pending_screen[0]
                    pending_screen[0] = None
                    compile_shown_screen(_sname, _srest)
                    idx = next_idx
                    continue
                if "puzKatya" in _py:
                    _wm = re.search(r'win_lbl\s*=\s*["\']([^"\']+)["\']', _py)
                    _lm = re.search(r'lose_lbl\s*=\s*["\']([^"\']+)["\']', _py)
                    if _wm: last_puz[0] = _wm.group(1)
                    if _lm: last_puz[1] = _lm.group(1)
                handle_py(_py, st)
                idx = next_idx
                continue

            if re.match(r"^pause\s+[0-9.]+$", s_cmd):
                flush()
                emit(f"PAUSE\t{int(float(s_cmd.split()[1]) * 1000)}\t1")
                idx = next_idx
                continue

            cm = re.match(r"^call screen\s+(\w+)(?:\s*\(.*\))?\s*$", s_cmd)
            if cm:
                sname = cm.group(1)
                if sname.startswith("forced_pause"):
                    dm = re.search(r"\(\s*([0-9.]+)\s*\)", s_cmd)
                    flush()
                    emit(f"PAUSE\t{int(float(dm.group(1)) * 1000) if dm else 800}\t1")
                elif sname == "forced_timer":
                    flush()
                    emit(f"WAIT\t{tr('Продолжить')}")
                elif sname == "saveKatya":
                    win = last_puz[0] or "sK1_good"
                    lose = last_puz[1] or "sK1_bad"
                    flush_menu_like(sname)
                    emit_mini("save", "Спасти Катю", "Жми A в нужной зоне, чтобы удержать", 5, 520, 190, 2, win, lose, None)
                elif sname in ("puzzle_cipher", "d4_make_photo"):
                    flush_menu_like(sname)
                    if sname == "puzzle_cipher":
                        emit_mini("puzzle", "Собери плакат", "Жми A, когда фрагмент совпадает", 4, 480, 190, 3, None, None, None)
                    else:
                        emit_mini("photo", "Сделай фото", "Поймай кадр: жми A в зоне", 3, 500, 190, 3, None, None, None)
                    cont_idx = emit("GOTO\t0")
                    next_fixups.append(cont_idx)
                    mini_fixups[-1][5:8] = [cont_idx, cont_idx, cont_idx]
                elif sname == "d5_polina_phone_interactive":
                    flush_menu_like(sname)
                    pidx = emit("PHONE\t0")
                    phone_fixups.append((pidx, "event_m_polina_phone.wrong"))
                    for num, lbl in sorted(phone_labels.items()):
                        if not num.isdigit():
                            continue
                        nidx = emit(f"PHONE_NUM\t{num}\t0")
                        phone_fixups.append((nidx, lbl))
                else:
                    compile_menu(sname)
                idx = next_idx
                continue

            shm = re.match(r"^(show|hide)\s+screen\s+(\w+)(.*)$", s_cmd)
            if shm:
                verb, sname, rest = shm.group(1), shm.group(2), shm.group(3)
                if sname == "center_text":
                    if verb == "show":
                        tm = re.search(r'\(_\("([^"]*)"\)(.*)\)', rest)
                        if not tm:
                            tm = re.search(r'\("([^"]*)"', rest)
                        txt = tm.group(1) if tm else ""
                        st.screen["title"] = (tr(txt), "invert=True" in rest)
                    else:
                        st.screen["title"] = None
                    needs_flush = True
                elif sname == "memory_ramka":
                    st.screen["ramka"] = (verb == "show")
                    needs_flush = True
                elif sname == "day5_continue_button":
                    if verb == "show":
                        st.screen["button"] = (tr("Начать"), "invert=True" in rest)
                    else:
                        st.screen["button"] = None
                    needs_flush = True
                elif sname.startswith("StoryExplainer"):
                    # экран-схема в конце дня: показывается как ожидание
                    pass
                elif verb == "show" and is_show_interactive_screen(sname):
                    pending_screen[0] = (sname, rest)
                elif verb == "hide" and pending_screen[0] is not None and pending_screen[0][0] == sname:
                    pending_screen[0] = None
                tm = transition_ms(s_cmd)
                if tm is not None:
                    st.pending_with_ms = tm
                idx = next_idx
                continue

            if s_cmd.startswith(("window ", "scene screen ")):
                idx = next_idx
                continue

            if s_cmd == "pass" or s_cmd.startswith("init") or s_cmd.startswith("default "):
                idx = next_idx
                continue

            if s_cmd.startswith("voice "):
                vm = re.search(r'"([^"]+)"', s_cmd)
                if vm:
                    pending_voice = vm.group(1)
                    used_audio.add(pending_voice)
                idx = next_idx
                continue

            if re.match(r"^(play|queue|stop)\s+\w+", s_cmd):
                rel = parse_audio_command(s_cmd, events, queued)
                if rel:
                    used_audio.add(rel)
                idx = next_idx
                continue

            if s_cmd == "return":
                # Возвраты из подписей титров (.titleN) в Ren'Py обрабатываются
                # экраном endtitles; в линейном потоке просто продолжаем к
                # следующему титру/эпилогу, а не завершаем игру.
                if not (cur_label[0] and re.search(r"\.title\d+$", cur_label[0])):
                    emit("RET")
                idx = next_idx
                continue

            if s_cmd == "menu":
                if blk is None:
                    idx = next_idx
                    continue
                j, k, cind = blk
                menu_title = ""
                menu_opts = []
                p = j
                while p < k:
                    while p < k and not lines[p].strip():
                        p += 1
                    if p >= k:
                        break
                    pind = len(lines[p]) - len(lines[p].lstrip(" "))
                    if pind != cind:
                        p += 1
                        continue
                    ls = lines[p].strip()
                    om = re.match(r'^"((?:[^"\\]|\\.)*)"(?:\s+if\s+(.+?))?\s*:\s*$', ls)
                    if om:
                        cap = re.sub(r"\{[^}]*\}", "", om.group(1)).replace('\\"', '"')
                        cond = om.group(2).strip() if om.group(2) else "-"
                        bb = get_block(p, cind, k)
                        if bb:
                            bj, bk, bind = bb
                        else:
                            bj, bk, bind = p + 1, p + 1, None
                        menu_opts.append((cap, cond, bj, bk, bind))
                        p = max(bk, p + 1)
                        continue
                    tm = re.match(r'^"((?:[^"\\]|\\.)*)"\s*$', ls)
                    if tm and not menu_title:
                        menu_title = re.sub(r"\{[^}]*\}", "", tm.group(1)).replace('\\"', '"')
                    p += 1
                if not menu_opts:
                    idx = k
                    continue
                flush()
                menu_opts_t = [(tr(cap), cond, bj, bk, bind) for cap, cond, bj, bk, bind in menu_opts]
                idxs, after_opts = emit_menu_header(menu_title, menu_opts_t)
                starts = []
                end_jumps = []
                for cap, cond, bj, bk, bind in menu_opts_t:
                    starts.append(len(events))
                    if bind is not None:
                        compile_block(bj, bk, bind)
                    end_jumps.append(emit("GOTO\t0"))
                end_pos = len(events)
                for gi in end_jumps:
                    events[gi] = f"GOTO\t{end_pos}"
                for oidx, start, (cap, cond, _bj, _bk, _bind) in zip(idxs, starts, menu_opts_t):
                    opt_fixups.append((oidx, cap, start, cond_to_option(cond), after_opts))
                idx = k
                continue

            jm = re.match(r"^jump\s+([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*$", s_cmd)
            if jm:
                jlabel = jm.group(1)
                if jlabel == "minigame_case_start" and CUR_DAY == "day3":
                    emit_mini("case", "Дело: открой папку", "Нажми A, когда милиционер отвернётся", 1, 520, 180, 1, None, None, None)
                    ok_idx = len(events)
                    emit("SET\tglobal\tdoc")
                    emit("SET\tglobal\tm:day3|game case|hit1")
                    gj = emit("GOTO\t0")
                    jump_fixups.append((gj, "minigame_after"))
                    fail_idx = len(events)
                    emit("SET\tglobal\tm:day3|game case|fail")
                    gj2 = emit("GOTO\t0")
                    jump_fixups.append((gj2, "minigame_after"))
                    mini_fixups[-1][5:8] = [ok_idx, fail_idx, fail_idx]
                elif jlabel == "goosehunt" and CUR_DAY == "day3":
                    emit_mini("shot", "Охота на гусей", "Стреляй по гусям: жми A в нужный момент", 2, 620, 170, 3, None, None, None)
                    cont_idx = emit("GOTO\t0")
                    next_fixups.append(cont_idx)
                    mini_fixups[-1][5:8] = [cont_idx, cont_idx, cont_idx]
                elif jlabel == "guitar_minigame" and CUR_DAY == "day5":
                    emit_mini("rhythm", "Гитара", "Попадай в такт и жми A", 3, 520, 200, 2,
                              "event_m_polina_guitar.success", "event_m_polina_guitar.abort", "event_m_polina_guitar.abort")
                elif jlabel == "d5_stove_game" and CUR_DAY == "day5":
                    emit_mini("stove", "Готовка", "Жми A, когда курсор в зоне готовности", 6, 560, 170, 3,
                              "event_m_katya_good_game", "event_m_katya_bad_game", "event_m_katya_skip_game")
                else:
                    jidx = emit("GOTO\t0")
                    jump_fixups.append((jidx, jlabel))
                idx = next_idx
                continue

            callm = re.match(r"^call\s+([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*(?:\([^)]*\))?(?:\s+from\s+\S+)?\s*$", s_cmd)
            if callm:
                cidx = emit("CALL\t0")
                call_fixups.append((cidx, callm.group(1)))
                idx = next_idx
                continue

            if s_cmd.startswith("with "):
                tm = transition_ms(s_cmd)
                if tm is not None:
                    st.pending_with_ms = tm
                idx = next_idx
                continue

            sm = re.match(r"^(scene|show|hide)\s+(.*)$", s_cmd)
            if sm and not s_cmd.startswith(("show screen", "hide screen")):
                cmd, arg = sm.group(1), sm.group(2)
                wm = re.search(r"\s+with\s+(.+)$", arg)
                if wm:
                    tm = transition_ms(wm.group(1))
                    st.pending_with_ms = tm if tm is not None else 0
                    arg = arg[:wm.start()].strip()
                lm = re.match(r"^layer\s+(\w+)$", arg)
                if cmd == "show" and lm:
                    attrs = parse_attrs(block_lines)
                    st.layer_alpha[lm.group(1)] = float(attrs.get("alpha", 1.0))
                    needs_flush = True
                else:
                    parse_scene_command(cmd, arg, block_lines, st)
                    needs_flush = True
                idx = next_idx
                continue

            dlg = parse_dialogue_line(s_cmd)
            if dlg is not None:
                spk_code, text_raw = dlg
                text_raw = text_raw.replace('\\"', '"').replace("\\n", " ")
                text = tr(re.sub(r"\{[^}]*\}", "", text_raw))
                if not spk_code:
                    speaker = ""
                elif spk_code in SPEAKERS:
                    speaker = tr(SPEAKERS[spk_code])
                else:
                    speaker = tr(spk_code)
                flush()
                if pending_voice:
                    events.append(f"AUDIO\tvoice\tplay\t{pending_voice}")
                    pending_voice = None
                events.append(f"TEXT\t{speaker}\t{text}")
                dialogue_count += 1
                idx = next_idx
                continue

            idx = next_idx
        return idx

    if use_day1_slice:
        compile_block(INTERACTIVE_START_LINE - 1, min(INTERACTIVE_END_LINE, len(lines)), 0)
    else:
        compile_block(0, len(lines), 0)

    cross_map = {"day_2": "2", "day_3": "3", "day_4": "4", "day_5": "5", "d4_begin": "4"}
    for idx, label in jump_fixups:
        if label in label_pos:
            events[idx] = f"GOTO\t{label_pos[label]}"
            continue
        if os.environ.get("TB_CROSS") == "1" and label in cross_map:
            events[idx] = f"GOTO\t__CROSS__{cross_map[label]}__{label}"
            continue
        if label in ("day_2", "day_3", "day_4", "day_5"):
            events[idx] = f"GOTO\t{len(events)}"
            continue
        if label == "minigame_case_start" and "minigame_after" in label_pos:
            events[idx] = f"GOTO\t{label_pos['minigame_after']}"
            continue
        print(f"  ! метка {label} не найдена (GOTO), пропускаем")
        events[idx] = f"GOTO\t{idx + 1}"
    for idx, label in call_fixups:
        if label not in label_pos:
            print(f"  ! метка {label} не найдена (CALL), пропускаем")
            events[idx] = f"GOTO\t{idx + 1}"
            continue
        events[idx] = f"CALL\t{label_pos[label]}"
    for idx, cap, target, cond, return_pc in opt_fixups:
        if target == "__RETURN__":
            tgt = return_pc
        elif isinstance(target, int):
            tgt = target
        else:
            if target not in label_pos:
                print(f"  ! метка {target} не найдена (OPT {cap!r}), пропускаем")
                tgt = return_pc
            else:
                tgt = label_pos[target]
        events[idx] = f"OPT\t{cap}\t{tgt}\t{cond}"

    for gi in next_fixups:
        events[gi] = f"GOTO\t{gi + 1}"

    def _resolve_target(t):
        if t is None:
            return -1
        if isinstance(t, int):
            return t
        if isinstance(t, str) and t in label_pos:
            return label_pos[t]
        print(f"  ! цель мини-игры не найдена: {t!r}")
        return -1

    for rec in mini_fixups:
        idx, rounds, speed, width, lives, succ, fail, abort = rec
        parts = events[idx].split("\t")
        if len(parts) >= 5:
            parts[4] = f"{rounds},{speed},{width},{lives},{_resolve_target(succ)},{_resolve_target(fail)},{_resolve_target(abort)}"
            events[idx] = "\t".join(parts)

    wrong_tgt = label_pos.get("event_m_polina_phone.wrong", len(events) - 1)
    for idx, lbl in phone_fixups:
        tgt = label_pos.get(lbl, wrong_tgt)
        parts = events[idx].split("\t")
        if parts[0] == "PHONE":
            parts[1] = str(tgt)
        elif parts[0] == "PHONE_NUM" and len(parts) >= 3:
            parts[2] = str(tgt)
        events[idx] = "\t".join(parts)

    # финальный кадр
    flush()
    end_title = os.environ.get("TB_END_TITLE", "Конец первого дня" if day_sel == "1" else f"Конец дня {day_sel}")
    end_title = tr(end_title)
    events.append(f"END\t{end_title}")
    # сохраняем film.txt
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "film.txt").write_text("\n".join(["FILM1"] + events) + "\n", encoding="utf-8")

    print(f"Событий: {len(events)}, реплик: {dialogue_count}, уникальных кадров: {len(frame_states)}")
    meta = {
        "day": day_sel,
        "day_code": CUR_DAY,
        "event_count": len(events),
        "frame_count": len(frame_states),
        "labels": label_pos,
    }
    (OUT / "film_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")

    if os.environ.get("TB_NO_RENDER") == "1":
        from collections import Counter
        miss = Counter()
        allrefs = Counter()
        for _fid, snap in frame_states:
            for v in snap.layers.values():
                allrefs[v["ref"]] += 1
                if not ref_resolvable(v["ref"]):
                    miss[v["ref"]] += 1
        print(f"Разрешимых ref: {len(allrefs) - len(miss)}/{len(allrefs)}; не найдено уникальных: {len(miss)}")
        for r, c in miss.most_common(30):
            print(f"  ? {c:4d} {r}")
        sample = os.environ.get("TB_SAMPLE")
        if sample:
            import time
            n = int(sample)
            outdir = Path(os.environ.get("TB_SAMPLE_DIR", "/tmp/tb_sample"))
            outdir.mkdir(parents=True, exist_ok=True)
            if frame_states:
                idxs = sorted(set(int(i * (len(frame_states) - 1) / max(1, n - 1)) for i in range(n))) if n > 1 else [0]
                t0 = time.time()
                fast = os.environ.get("TB_FAST", "1") != "0"
                for k, si in enumerate(idxs):
                    fid, snap = frame_states[si]
                    (render_state_fast if fast else render_state)(snap, outdir / f"d{day_sel}_{fid:03d}.png")
                    print(f"  sample {k+1}/{len(idxs)} frame {fid}")
                print(f"  sample render time: {time.time()-t0:.2f}s for {len(idxs)} frames")
        return

    # рендер кадров
    global _FRAME_TASKS
    fast_render = os.environ.get("TB_FAST", "1") != "0"
    jobs = int(os.environ.get("TB_JOBS", "4"))
    if keep_existing and frame_states and all((FRAMES / f"f{fid:03d}.t3x").exists() for fid, _snap in frame_states):
        print(f"Кадры: используются готовые {len(frame_states)} t3x")
        skip_frames = True
    else:
        skip_frames = False
    tasks = [(fid, snap, str(FRAMES / f"f{fid:03d}.png")) for fid, snap in frame_states]
    _FRAME_TASKS = tasks
    if skip_frames:
        pass
    elif jobs > 1 and len(tasks) > 8:
        import multiprocessing as mp
        ctx = mp.get_context("fork")
        print(f"  рендер {len(tasks)} кадров в {jobs} потоков...")
        done = 0
        with ctx.Pool(processes=jobs, initializer=_render_worker_init) as pool:
            for _fid in pool.imap_unordered(_render_worker, [(i, fast_render) for i in range(len(tasks))], chunksize=4):
                done += 1
                if done % 50 == 0 or done == len(tasks):
                    print(f"  готово кадров: {done}/{len(tasks)}")
    else:
        for n, (fid, snap) in enumerate(frame_states):
            path = FRAMES / f"f{fid:03d}.png"
            print(f"  кадр {fid:03d} ({n + 1}/{len(frame_states)})...")
            (render_state_fast if fast_render else render_state)(snap, path)

    # конвертация кадров в t3x (параллельно)
    import time as _time
    _t0 = _time.time()
    tex3ds = os.environ.get("TEX3DS") or shutil.which("tex3ds") or "/opt/devkitpro/tools/bin/tex3ds"

    def conv_frame(fid):
        png = FRAMES / f"f{fid:03d}.png"
        t3x = FRAMES / f"f{fid:03d}.t3x"
        subprocess.run([tex3ds, "-f", "rgb565", "-o", str(t3x), str(png)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        png.unlink()

    if not skip_frames:
        if jobs > 1 and len(frame_states) > 4:
            with ThreadPoolExecutor(max_workers=min(12, jobs * 2)) as ex:
                list(ex.map(conv_frame, [fid for fid, _snap in frame_states]))
        else:
            for fid, _snap in frame_states:
                conv_frame(fid)
        print(f"Кадры: {len(frame_states)} t3x ({_time.time() - _t0:.1f}s)")

    # копируем и сжимаем аудио (кэш в build/audio_cache)
    audio_count = 0
    total_bytes = 0
    cache = BUILD / "audio_cache"
    cache.mkdir(parents=True, exist_ok=True)
    todo = [rel for rel in sorted(used_audio) if rel != "font/russia.ttf" and rpa_has(rel)]
    for rel in sorted(used_audio):
        if rel != "font/russia.ttf" and not rpa_has(rel):
            print(f"  ! аудио не найдено: {rel}")

    import threading as _threading

    def enc(rel):
        cached = cache / (rel + ".ogg")
        if not cached.exists():
            cached.parent.mkdir(parents=True, exist_ok=True)
            uniq = f"{os.getpid()}_{_threading.get_ident()}"
            tmp_src = cached.parent / (cached.name + f".{uniq}.src")
            tmp_out = cached.parent / (cached.name + f".{uniq}.tmp.ogg")
            try:
                raw = rpa.read(rpa_actual(rel) or rel)
                ffmpeg = shutil.which("ffmpeg")
                if not ffmpeg:
                    # Без ffmpeg просто кладём оригинальный OGG из архива.
                    tmp_src.unlink(missing_ok=True)
                    return rel, raw
                tmp_src.write_bytes(raw)
                if rel.startswith("music/") or rel.startswith("sounds/fon/"):
                    ac, ar, br = "2", "22050", "48k"
                elif rel.startswith("voice/"):
                    ac, ar, br = "1", "22050", "32k"
                else:
                    ac, ar, br = "1", "22050", "48k"
                ok = False
                last_err = ""
                for attempt in range(2):
                    pr = subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(tmp_src),
                                         "-ac", ac, "-ar", ar, "-c:a", "libvorbis", "-b:a", br,
                                         str(tmp_out)], capture_output=True, text=True)
                    if pr.returncode == 0 and tmp_out.exists():
                        ok = True
                        break
                    last_err = pr.stderr[-200:]
                if not ok:
                    print(f"  ! не удалось закодировать {rel}: {last_err}")
                    return rel, b""
                tmp_out.replace(cached)
            finally:
                try:
                    tmp_src.unlink(missing_ok=True)
                except Exception:
                    pass
                try:
                    tmp_out.unlink(missing_ok=True)
                except Exception:
                    pass
        try:
            return rel, cached.read_bytes()
        except Exception:
            return rel, b""

    _t_audio = __import__("time").time()
    with ThreadPoolExecutor(max_workers=int(os.environ.get("TB_JOBS", "4")) * 2) as ex:
        for rel, data in ex.map(enc, todo):
            if not data:
                continue
            dst = AUDIO / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
            audio_count += 1
            total_bytes += len(data)
    print(f"Аудио: {audio_count} файлов, {total_bytes / 1048576:.1f} МиБ ({__import__('time').time() - _t_audio:.1f}s)")

    # шрифт для движка (атлас + метаданные)
    build_font_atlas()
    subprocess.run([tex3ds, "-f", "rgba8888", "-o", str(OUT / "font_atlas.t3x"),
                    str(OUT / "font_atlas.png")], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    (OUT / "font_atlas.png").unlink(missing_ok=True)
    print("Готово:", OUT)


# ---------------------------------------------------------------------------
# Атлас шрифта для движка
# ---------------------------------------------------------------------------
def build_font_atlas():
    """Собирает atlas.png (RGBA8888) и font.bin для рендера текста в C-движке."""
    font_data = rpa.read("font/russia.ttf")
    f = ImageFont.truetype(io.BytesIO(font_data), 15)
    chars = []
    for cp in range(0x20, 0x7F):
        chars.append(chr(cp))
    for cp in range(0x0400, 0x0500):  # кириллица
        chars.append(chr(cp))
    for ch in "—–…«»„“”‘’№•":
        if ch not in chars:
            chars.append(ch)
    # только те, что есть в шрифте
    glyphs = []
    for ch in chars:
        try:
            if f.getmask(ch).getbbox() is None and ch != " ":
                # пробел/невидимые всё равно нужны
                pass
        except Exception:
            continue
        adv = f.getlength(ch)
        bbox = f.getbbox(ch)
        glyphs.append((ord(ch), ch, adv, bbox))
    pad = 2
    # простая упаковка по полкам
    atlas_w = 512
    x = pad
    y = pad
    row_h = 0
    placed = []
    for cp, ch, adv, bbox in glyphs:
        w = max(1, bbox[2] - bbox[0]) if bbox else 1
        h = max(1, bbox[3] - bbox[1]) if bbox else 1
        gw = max(1, w) + pad
        gh = max(1, h) + pad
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
    draw = ImageDraw.Draw(atlas)
    meta = []
    for cp, ch, adv, bbox, gx, gy, w, h in placed:
        if bbox and ch != " ":
            # рисуем глиф белым
            bx0, by0, bx1, by1 = bbox
            tmp = Image.new("L", (max(1, bx1 - bx0), max(1, by1 - by0)), 0)
            td = ImageDraw.Draw(tmp)
            td.text((-bx0, -by0), ch, font=f, fill=255)
            rgba = Image.new("RGBA", tmp.size, (255, 255, 255, 0))
            rgba.putalpha(tmp)
            atlas.alpha_composite(rgba, dest=(gx, gy))
        meta.append((cp, gx, gy, w, h, bbox[0] if bbox else 0, bbox[1] if bbox else 0, int(round(adv))))
    atlas.save(OUT / "font_atlas.png")
    # бинарный файл: u16 w,h,count; затем записи 8 байт? используем фиксированный формат
    # struct Glyph { u32 cp; u16 x,y,w,h; s16 xoff,yoff,adv; u8 pad[2]; }
    import struct
    buf = bytearray()
    buf += struct.pack("<HHH", atlas_w, atlas_h, len(meta))
    for cp, gx, gy, w, h, xoff, yoff, adv in meta:
        buf += struct.pack("<IHHHHhhhH", cp, gx, gy, w, h, xoff, yoff, adv, 0)
    (OUT / "font.bin").write_bytes(bytes(buf))
    print(f"Шрифт: {len(meta)} глифов, атлас {atlas_w}x{atlas_h}")


if __name__ == "__main__":
    main()
