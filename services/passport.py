"""Foydalanuvchi uchun rasm ko'rinishidagi 'Kinoman Pasporti' PNG generatori."""

import io
import os
import time
from PIL import Image, ImageDraw, ImageFont

from config import TOKEN_NAME
from db import get_premium_info, get_tokens, get_user_game_profile, get_user_profile_stats, get_user_quiz_stats


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = (
        [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _safe_text(text: str) -> str:
    return (text or "").replace("'", "'").replace("’", "'").replace("ʻ", "'")


def generate_passport_png(user_id: int, full_name: str = "") -> bytes:
    """820x460 o'lchamdagi zamonaviy Kinoman Pasporti PNG baytlarini qaytaradi."""
    w, h = 820, 460
    img = Image.new("RGB", (w, h), (13, 17, 28))
    draw = ImageDraw.Draw(img)

    # Fon gradienti va ramka
    for y in range(h):
        shade = int(14 + (y / h) * 18)
        draw.line([(0, y), (w, y)], fill=(shade, shade + 4, shade + 18))

    prem_info = get_premium_info(user_id)
    is_vip = bool(prem_info and prem_info[0] > int(time.time()))
    accent = (245, 196, 81) if is_vip else (74, 158, 255)
    draw.rounded_rectangle([(18, 18), (w - 18, h - 18)], radius=24, outline=accent, width=3)

    # Yuqori banner
    draw.rounded_rectangle([(36, 36), (w - 36, 108)], radius=16, fill=(24, 31, 50))
    f_brand = _load_font(28, bold=True)
    f_sub = _load_font(18, bold=False)
    f_name = _load_font(30, bold=True)
    f_stat_val = _load_font(28, bold=True)
    f_stat_lbl = _load_font(16, bold=False)

    draw.text((56, 52), "UZFILM • KINOMAN PASPORTI", fill=(255, 255, 255), font=f_brand)
    badge_text = "VIP PREMIUM" if is_vip else "ODDIY OBUNACHI"
    badge_bg = (245, 196, 81) if is_vip else (56, 70, 98)
    badge_fg = (20, 20, 20) if is_vip else (235, 240, 250)
    draw.rounded_rectangle([(w - 245, 50), (w - 52, 94)], radius=12, fill=badge_bg)
    draw.text((w - 226, 60), badge_text, fill=badge_fg, font=f_sub)

    gp = get_user_game_profile(user_id)
    st = get_user_profile_stats(user_id)
    qst = get_user_quiz_stats(user_id)
    tokens = get_tokens(user_id)

    display_name = _safe_text((full_name or f"Kinoman #{user_id}")[:26])
    draw.text((46, 130), display_name, fill=(255, 255, 255), font=f_name)
    rank_line = _safe_text(f"Unvon: {gp['title']}  |  ID: {user_id}")
    draw.text((46, 170), rank_line, fill=accent, font=f_sub)

    # XP progress bar
    xp = gp["xp"]
    next_xp = gp["next_xp"] or max(xp, 1000)
    pct = min(1.0, xp / max(1, next_xp))
    bar_x1, bar_y1, bar_x2, bar_y2 = 46, 208, w - 46, 232
    draw.rounded_rectangle([(bar_x1, bar_y1), (bar_x2, bar_y2)], radius=10, fill=(32, 41, 64))
    fill_w = max(24, int((bar_x2 - bar_x1) * pct)) if pct > 0 else 0
    if fill_w > 0:
        draw.rounded_rectangle([(bar_x1, bar_y1), (bar_x1 + fill_w, bar_y2)], radius=10, fill=accent)
    xp_label = f"{xp} / {gp['next_xp']} XP" if gp["next_xp"] else f"{xp} XP (MAX)"
    draw.text((bar_x1 + 12, bar_y1 + 2), xp_label, fill=(255, 255, 255), font=f_stat_lbl)

    # 4 ta statistika kartochkasi
    cards = [
        (str(st["watched"]), "Ko'rilgan kinolar"),
        (str(gp["wins"]), "O'yin g'alabalari"),
        (f"{qst['streak']} kun", "Viktorina streak"),
        (f"{tokens}", f"{TOKEN_NAME}"),
    ]
    card_w = 172
    gap = 18
    start_x = 46
    top_y = 262
    for idx, (val, lbl) in enumerate(cards):
        cx1 = start_x + idx * (card_w + gap)
        cx2 = cx1 + card_w
        draw.rounded_rectangle([(cx1, top_y), (cx2, top_y + 115)], radius=16, fill=(24, 31, 50), outline=(48, 60, 90), width=2)
        draw.text((cx1 + 18, top_y + 22), _safe_text(val), fill=accent, font=f_stat_val)
        draw.text((cx1 + 18, top_y + 68), _safe_text(lbl), fill=(185, 196, 220), font=f_stat_lbl)

    draw.text((46, h - 54), "Telegram'dagi eng zo'r kino va o'yin platformasi • @uzfilm", fill=(130, 145, 175), font=f_stat_lbl)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
