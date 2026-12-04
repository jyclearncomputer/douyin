#!/usr/bin/env python3
"""Render a 9:16 vertical Douyin hot-topic digest video (1080x1920, 30fps) from a JSON config."""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
FPS = 30

THEMES = {
    "cyber_dark": {
        "bg_top": (9, 13, 28),
        "bg_bot": (16, 21, 42),
        "glows": [
            (220, 320, 340, (56, 189, 248, 72)),
            (860, 740, 360, (168, 85, 247, 68)),
            (540, 1450, 360, (45, 212, 191, 46)),
        ],
        "headline_accent": (56, 189, 248, 255),
        "badge_bg": (22, 36, 62, 255),
        "badge_border": (56, 189, 248, 255),
        "badge_text": (186, 230, 253, 255),
        "outro_badge_bg": (32, 24, 58, 255),
        "outro_badge_border": (168, 85, 247, 255),
        "outro_badge_text": (233, 213, 255, 255),
    },
    "emerald_tech": {
        "bg_top": (7, 20, 22),
        "bg_bot": (12, 30, 34),
        "glows": [
            (240, 340, 340, (16, 185, 129, 72)),
            (840, 760, 360, (45, 212, 191, 60)),
            (540, 1460, 360, (56, 189, 248, 42)),
        ],
        "headline_accent": (52, 211, 153, 255),
        "badge_bg": (14, 46, 42, 255),
        "badge_border": (52, 211, 153, 255),
        "badge_text": (167, 243, 208, 255),
        "outro_badge_bg": (14, 46, 42, 255),
        "outro_badge_border": (45, 212, 191, 255),
        "outro_badge_text": (153, 246, 228, 255),
    },
    "editorial_warm": {
        "bg_top": (26, 18, 16),
        "bg_bot": (36, 24, 20),
        "glows": [
            (220, 320, 340, (251, 146, 60, 68)),
            (860, 740, 360, (244, 63, 94, 52)),
            (540, 1450, 360, (251, 191, 36, 46)),
        ],
        "headline_accent": (251, 191, 36, 255),
        "badge_bg": (56, 34, 22, 255),
        "badge_border": (251, 146, 60, 255),
        "badge_text": (254, 215, 170, 255),
        "outro_badge_bg": (56, 30, 32, 255),
        "outro_badge_border": (251, 113, 133, 255),
        "outro_badge_text": (254, 205, 211, 255),
    },
}

DEFAULT_ACCENTS = ["#FBBF24", "#2DD4BF", "#60A5FA", "#C084FC", "#FB7185", "#34D399"]


def parse_hex_rgb(value: str) -> tuple[int, int, int]:
    s = value.strip().lstrip("#")
    if len(s) != 6:
        raise ValueError(f"无效颜色值：{value}（需要 #RRGGBB）")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def find_cjk_fonts() -> tuple[tuple[str, int], tuple[str, int]]:
    candidates_bold = [
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2),
        ("/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc", 2),
        ("/System/Library/Fonts/PingFang.ttc", 0),
        ("/usr/share/fonts/truetype/noto/NotoSansSC-Bold.ttf", 0),
    ]
    candidates_reg = [
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),
        ("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", 2),
        ("/System/Library/Fonts/PingFang.ttc", 0),
        ("/usr/share/fonts/truetype/noto/NotoSansSC-Regular.ttf", 0),
    ]
    bold = next((c for c in candidates_bold if Path(c[0]).is_file()), None)
    reg = next((c for c in candidates_reg if Path(c[0]).is_file()), None)
    if not bold or not reg:
        raise FileNotFoundError("未找到中文字体，请安装 fonts-noto-cjk（Ubuntu: sudo apt-get install -y fonts-noto-cjk）。")
    return bold, reg


def load_font(fonts: tuple[tuple[str, int], tuple[str, int]], bold: bool, size: int) -> ImageFont.FreeTypeFont:
    path, idx = fonts[0] if bold else fonts[1]
    return ImageFont.truetype(path, size, index=idx)


def trim_black_bars(im: Image.Image) -> Image.Image:
    rgb = im.convert("RGB")
    w, h = rgb.size
    px = rgb.load()

    def row_mean(y: int) -> float:
        step = max(1, w // 40)
        vals = [sum(px[x, y]) / 3.0 for x in range(0, w, step)]
        return sum(vals) / len(vals)

    top = 0
    while top < h // 3 and row_mean(top) < 12:
        top += 1
    bottom = h - 1
    while bottom > (2 * h) // 3 and row_mean(bottom) < 12:
        bottom -= 1

    if top > 10 or (h - 1 - bottom) > 10:
        return rgb.crop((0, top, w, bottom + 1))
    return rgb


def fit_cover(im: Image.Image, target_w: int, target_h: int) -> Image.Image:
    im = trim_black_bars(im)
    iw, ih = im.size
    scale = max(target_w / iw, target_h / ih)
    nw, nh = int(round(iw * scale)), int(round(ih * scale))
    resized = im.resize((nw, nh), Image.Resampling.LANCZOS)
    left = (nw - target_w) // 2
    top = (nh - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h))


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    no_start = set("，。、！？；：）》」】,.!?;:)]")
    lines: list[str] = []
    cur = ""
    for ch in text:
        if ch == "\n":
            if cur:
                lines.append(cur)
                cur = ""
            continue
        test = cur + ch
        if draw.textlength(test, font=font) <= max_w or (ch in no_start and cur):
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines


def make_gradient_bg(theme: dict) -> Image.Image:
    top_rgb = theme["bg_top"]
    bot_rgb = theme["bg_bot"]
    # Build 1px-wide vertical gradient and stretch horizontally for speed
    strip = Image.new("RGBA", (1, H))
    spx = strip.load()
    for y in range(H):
        t = y / (H - 1)
        r = int(top_rgb[0] + (bot_rgb[0] - top_rgb[0]) * t)
        g = int(top_rgb[1] + (bot_rgb[1] - top_rgb[1]) * t)
        b = int(top_rgb[2] + (bot_rgb[2] - top_rgb[2]) * t)
        spx[0, y] = (r, g, b, 255)
    bg = strip.resize((W, H), Image.Resampling.NEAREST)

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for cx, cy, rad, col in theme["glows"]:
        gd.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=col)
    glow = glow.filter(ImageFilter.GaussianBlur(140))
    bg = Image.alpha_composite(bg, glow)

    dots = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dots)
    for y in range(60, H, 64):
        for x in range(54, W, 64):
            dd.ellipse((x - 1, y - 1, x + 1, y + 1), fill=(255, 255, 255, 18))
    return Image.alpha_composite(bg, dots)


def rounded_image(im: Image.Image, radius: int) -> Image.Image:
    im = im.convert("RGBA")
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, im.width, im.height), radius=radius, fill=255)
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.paste(im, (0, 0), mask)
    return out


def render_intro_and_cover(cfg: dict, items: list[dict], theme: dict, fonts, work_dir: Path, out_dir: Path) -> Path:
    canvas = make_gradient_bg(theme)
    draw = ImageDraw.Draw(canvas)

    f_badge = load_font(fonts, True, 30)
    badge_text = cfg.get("badge", "DOUYIN WEEKLY  ·  热门速览")
    bw = int(draw.textlength(badge_text, font=f_badge)) + 64
    bx = (W - bw) // 2
    draw.rounded_rectangle(
        (bx, 185, bx + bw, 250),
        radius=32,
        fill=theme["badge_bg"],
        outline=theme["badge_border"],
        width=2,
    )
    draw.text((W // 2, 217), badge_text, font=f_badge, fill=theme["badge_text"], anchor="mm")

    f_h1 = load_font(fonts, True, 84)
    f_h2 = load_font(fonts, True, 92)
    draw.text((W // 2, 355), cfg.get("intro_title_line1", "本周抖音高赞"), font=f_h1, fill=(255, 255, 255, 255), anchor="mm")
    draw.text((W // 2, 470), cfg.get("intro_title_line2", f"热门盘点 TOP {len(items)}"), font=f_h2, fill=theme["headline_accent"], anchor="mm")

    f_sub = load_font(fonts, False, 34)
    draw.text((W // 2, 560), cfg.get("intro_subtitle", "基于抖音开放 CLI 近期高赞数据精选"), font=f_sub, fill=(180, 196, 220, 235), anchor="mm")

    # Showcase up to 4 covers in a 2x2 grid on the intro/cover slide
    showcase = items[:4]
    cols = 2 if len(showcase) > 1 else 1
    rows = math.ceil(len(showcase) / cols)
    card_w = 410 if cols == 2 else 680
    card_h = 440 if rows == 2 else 740
    gap = 34
    start_x = (W - (card_w * cols + gap * (cols - 1))) // 2
    start_y = 650

    for idx, item in enumerate(showcase):
        row, col = divmod(idx, cols)
        x = start_x + col * (card_w + gap)
        y = start_y + row * (card_h + gap)
        accent = item["_accent_rgb"]

        shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle((x + 4, y + 12, x + card_w + 4, y + card_h + 12), radius=28, fill=(0, 0, 0, 120))
        shadow = shadow.filter(ImageFilter.GaussianBlur(18))
        canvas = Image.alpha_composite(canvas, shadow)

        thumb = fit_cover(Image.open(item["_cover_path"]), card_w, card_h)
        ov = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
        ovd = ImageDraw.Draw(ov)
        for gy in range(int(card_h * 0.52), card_h):
            alpha = int(215 * (max(0.0, (gy - card_h * 0.52) / (card_h * 0.48)) ** 1.3))
            ovd.line((0, gy, card_w, gy), fill=(7, 10, 20, alpha))
        thumb_rgba = Image.alpha_composite(thumb.convert("RGBA"), ov)
        td = ImageDraw.Draw(thumb_rgba)

        f_r = load_font(fonts, True, 24)
        td.rounded_rectangle((18, 18, 146, 56), radius=19, fill=(*accent, 235))
        td.text((82, 37), item["rank"], font=f_r, fill=(10, 14, 24, 255), anchor="mm")

        f_lk = load_font(fonts, True, 22)
        lw = int(td.textlength(item["likes"], font=f_lk)) + 26
        td.rounded_rectangle((card_w - lw - 16, 18, card_w - 16, 56), radius=19, fill=(10, 14, 24, 185))
        td.text((card_w - 16 - lw // 2, 37), item["likes"], font=f_lk, fill=(255, 255, 255, 245), anchor="mm")

        f_mini = load_font(fonts, True, 27)
        lines = wrap_text(td, item["title"], f_mini, card_w - 36)[:2]
        ty = card_h - 24 - len(lines) * 35
        for ln in lines:
            td.text((20, ty), ln, font=f_mini, fill=(255, 255, 255, 255))
            ty += 35

        canvas.alpha_composite(rounded_image(thumb_rgba, 28), (x, y))
        draw = ImageDraw.Draw(canvas)
        draw.rounded_rectangle((x, y, x + card_w, y + card_h), radius=28, outline=(*accent, 175), width=3)

    f_foot = load_font(fonts, False, 30)
    draw.text((W // 2, 1625), cfg.get("intro_footer", "滑走别急 · 20 秒看完近期热门看点"), font=f_foot, fill=(203, 213, 225, 225), anchor="mm")

    intro_path = work_dir / "scene_0_intro.png"
    cover_path = out_dir / "cover.png"
    rgb = canvas.convert("RGB")
    rgb.save(intro_path, quality=95)
    rgb.save(cover_path, quality=95)
    return intro_path


def render_item_overlay_and_cover(idx: int, total: int, item: dict, fonts, work_dir: Path) -> tuple[Path, Path]:
    raw = Image.open(item["_cover_path"])
    accent = item["_accent_rgb"]

    hi_cover = fit_cover(raw, 1110, 1470)
    hi_cover_path = work_dir / f"hi_cover_{idx}.png"
    hi_cover.save(hi_cover_path)

    bg_img = fit_cover(raw, W, H).filter(ImageFilter.GaussianBlur(55)).convert("RGBA")
    scrim = Image.new("RGBA", (1, H))
    spx = scrim.load()
    for y in range(H):
        t = y / (H - 1)
        spx[0, y] = (8, 12, 24, int(175 + 55 * t))
    bg_img = Image.alpha_composite(bg_img, scrim.resize((W, H), Image.Resampling.NEAREST))

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((120, 80, 960, 480), fill=(*accent, 48))
    glow = glow.filter(ImageFilter.GaussianBlur(90))
    bg_img = Image.alpha_composite(bg_img, glow)

    cx1, cy1, cx2, cy2 = 170, 290, 910, 1270
    radius = 36

    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((cx1 - 6, cy1 + 14, cx2 + 6, cy2 + 22), radius=radius + 4, fill=(0, 0, 0, 165))
    shadow = shadow.filter(ImageFilter.GaussianBlur(24))
    bg_img = Image.alpha_composite(bg_img, shadow)

    mask_hi = Image.new("L", (W * 2, H * 2), 255)
    ImageDraw.Draw(mask_hi).rounded_rectangle((cx1 * 2, cy1 * 2, cx2 * 2, cy2 * 2), radius=radius * 2, fill=0)
    mask = mask_hi.resize((W, H), Image.Resampling.LANCZOS)
    r_ch, g_ch, b_ch, a_ch = bg_img.split()
    new_alpha = Image.composite(a_ch, Image.new("L", (W, H), 0), mask)
    overlay = Image.merge("RGBA", (r_ch, g_ch, b_ch, new_alpha))

    draw = ImageDraw.Draw(overlay)
    draw.rounded_rectangle((cx1, cy1, cx2, cy2), radius=radius, outline=(*accent, 210), width=4)

    # Header bar
    f_rank = load_font(fonts, True, 36)
    f_likes = load_font(fonts, True, 32)
    draw.rounded_rectangle((170, 188, 355, 254), radius=33, fill=(*accent, 245))
    draw.text((262, 221), item["rank"], font=f_rank, fill=(10, 14, 24, 255), anchor="mm")

    # Progress dots centered between rank pill and likes pill
    dot_gap = 30
    total_w = (total - 1) * dot_gap
    dot_start = 540 - total_w // 2
    for d_i in range(total):
        dx = dot_start + d_i * dot_gap
        if (d_i + 1) == idx:
            draw.rounded_rectangle((dx - 10, 215, dx + 14, 227), radius=6, fill=(*accent, 255))
        else:
            draw.ellipse((dx - 5, 215, dx + 7, 227), fill=(255, 255, 255, 95))

    lk_text = f"♥ {item['likes']}"
    lw = int(draw.textlength(lk_text, font=f_likes)) + 48
    draw.rounded_rectangle((910 - lw, 188, 910, 254), radius=33, fill=(18, 24, 42, 225), outline=(255, 255, 255, 65), width=2)
    draw.text((910 - lw // 2, 221), lk_text, font=f_likes, fill=(255, 255, 255, 250), anchor="mm")

    # Bottom glass info card inside Douyin safe area
    bx1, by1, bx2, by2 = 76, 1304, 1004, 1604
    draw.rounded_rectangle((bx1, by1, bx2, by2), radius=34, fill=(13, 18, 34, 235), outline=(255, 255, 255, 55), width=2)
    draw.rounded_rectangle((bx1 + 26, by1 + 28, bx1 + 34, by2 - 28), radius=4, fill=(*accent, 245))

    f_tag = load_font(fonts, True, 26)
    f_author = load_font(fonts, False, 28)
    tw = int(draw.textlength(item["tag"], font=f_tag)) + 34
    tx = bx1 + 58
    ty = by1 + 30
    draw.rounded_rectangle((tx, ty, tx + tw, ty + 46), radius=23, fill=(26, 36, 56, 255), outline=(*accent, 210), width=2)
    draw.text((tx + tw // 2, ty + 23), item["tag"], font=f_tag, fill=(*accent, 255), anchor="mm")
    draw.text((tx + tw + 22, ty + 23), f"创作者 {item['author']}", font=f_author, fill=(203, 213, 225, 240), anchor="lm")

    f_title = load_font(fonts, True, 44)
    max_text_w = (bx2 - 44) - tx
    title_lines = wrap_text(draw, item["title"], f_title, max_text_w)[:2]
    cur_y = ty + 66
    for ln in title_lines:
        draw.text((tx, cur_y), ln, font=f_title, fill=(255, 255, 255, 255))
        cur_y += 58

    f_sum = load_font(fonts, False, 31)
    sum_lines = wrap_text(draw, item["summary"], f_sum, max_text_w)[:3]
    cur_y += 12
    for ln in sum_lines:
        draw.text((tx, cur_y), ln, font=f_sum, fill=(203, 213, 225, 240))
        cur_y += 45

    overlay_path = work_dir / f"overlay_{idx}.png"
    overlay.save(overlay_path)
    return hi_cover_path, overlay_path


def render_outro(cfg: dict, items: list[dict], theme: dict, fonts, work_dir: Path) -> Path:
    canvas = make_gradient_bg(theme)
    draw = ImageDraw.Draw(canvas)

    f_badge = load_font(fonts, True, 30)
    badge = cfg.get("outro_badge", "WEEKLY RECAP  ·  热榜总结")
    bw = int(draw.textlength(badge, font=f_badge)) + 64
    bx = (W - bw) // 2
    draw.rounded_rectangle(
        (bx, 220, bx + bw, 284),
        radius=32,
        fill=theme["outro_badge_bg"],
        outline=theme["outro_badge_border"],
        width=2,
    )
    draw.text((W // 2, 252), badge, font=f_badge, fill=theme["outro_badge_text"], anchor="mm")

    f_h1 = load_font(fonts, True, 72)
    draw.text((W // 2, 390), cfg.get("outro_title", f"本期 TOP {len(items)} 一览"), font=f_h1, fill=(255, 255, 255, 255), anchor="mm")

    # Dynamically size recap rows to fit 3..6 items cleanly above y=1480
    avail_h = 940
    gap = 22
    row_h = min(205, (avail_h - gap * (len(items) - 1)) // len(items))
    row_y = 505

    for item in items:
        accent = item["_accent_rgb"]
        draw.rounded_rectangle((84, row_y, W - 84, row_y + row_h), radius=26, fill=(20, 27, 48, 225), outline=(*accent, 130), width=2)
        f_r = load_font(fonts, True, 26)
        draw.rounded_rectangle((114, row_y + 22, 248, row_y + 64), radius=21, fill=(*accent, 240))
        draw.text((181, row_y + 43), item["rank"], font=f_r, fill=(10, 14, 24, 255), anchor="mm")

        f_lk = load_font(fonts, True, 26)
        draw.text((W - 114, row_y + 43), f"♥ {item['likes']}", font=f_lk, fill=(*accent, 255), anchor="rm")

        f_t = load_font(fonts, True, 34 if row_h >= 170 else 30)
        max_lines = 2 if row_h >= 175 else 1
        t_lines = wrap_text(draw, item["title"], f_t, W - 240)[:max_lines]
        ty = row_y + 82
        for ln in t_lines:
            draw.text((114, ty), ln, font=f_t, fill=(255, 255, 255, 255))
            ty += 42
        row_y += row_h + gap

    f_cta = load_font(fonts, True, 40)
    draw.text((W // 2, 1525), cfg.get("outro_cta", "你最关注哪一条？评论区聊聊"), font=f_cta, fill=theme["headline_accent"], anchor="mm")
    f_note = load_font(fonts, False, 28)
    draw.text((W // 2, 1600), cfg.get("outro_note", "数据来源：抖音开放平台官方 CLI"), font=f_note, fill=(148, 163, 184, 220), anchor="mm")

    outro_path = work_dir / "scene_outro.png"
    canvas.convert("RGB").save(outro_path, quality=95)
    return outro_path


def generate_ambient_bgm(duration_sec: float, out_wav: Path) -> None:
    sr = 48000
    n_samples = int(duration_sec * sr)
    chords = [
        [130.81, 196.00, 233.08, 293.66, 311.13],
        [103.83, 155.56, 207.65, 246.94, 311.13],
        [155.56, 233.08, 293.66, 311.13, 392.00],
        [116.54, 174.61, 233.08, 261.63, 293.66],
    ]
    arp_notes = [523.25, 622.25, 783.99, 698.46, 587.33, 622.25, 466.16, 587.33]
    chord_dur = 2.6
    step_dur = 0.65

    frames = bytearray()
    for i in range(n_samples):
        t = i / sr
        c_idx = int(t / chord_dur) % len(chords)
        c_local = t % chord_dur
        c_env = math.sin(math.pi * min(1.0, c_local / chord_dur)) ** 0.45
        pad_l = 0.0
        pad_r = 0.0
        for j, freq in enumerate(chords[c_idx]):
            phase = 2.0 * math.pi * freq * t
            s1 = math.sin(phase) + 0.18 * math.sin(2.0 * phase)
            s2 = math.sin(2.0 * math.pi * (freq * 1.0025) * t) + 0.16 * math.sin(4.0 * math.pi * (freq * 1.0025) * t)
            w = 0.14 if j == 0 else 0.085
            pad_l += w * s1
            pad_r += w * s2
        pad_l *= c_env
        pad_r *= c_env

        s_idx = int(t / step_dur) % len(arp_notes)
        s_local = t % step_dur
        pluck_env = math.exp(-s_local * 6.5) * (1.0 - math.exp(-s_local * 90.0))
        afreq = arp_notes[s_idx]
        pluck = 0.12 * pluck_env * (math.sin(2.0 * math.pi * afreq * t) + 0.25 * math.sin(4.0 * math.pi * afreq * t))
        pan = 0.35 if (s_idx % 2 == 0) else 0.65
        pulse = 0.06 * math.exp(-s_local * 12.0) * math.sin(2.0 * math.pi * 65.4 * t)

        fade_in = min(1.0, t / 1.4)
        fade_out = min(1.0, max(0.0, (duration_sec - t) / 2.0))
        gain = 0.55 * fade_in * fade_out

        left = max(-0.95, min(0.95, (pad_l + pluck * (1.0 - pan) + pulse) * gain))
        right = max(-0.95, min(0.95, (pad_r + pluck * pan + pulse) * gain))
        frames.extend(struct.pack("<hh", int(left * 32767), int(right * 32767)))

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))


def run(cmd: list[str]) -> str:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"命令执行失败：{' '.join(cmd)}\n{res.stderr[-2000:]}")
    return res.stdout


def main() -> None:
    parser = argparse.ArgumentParser(description="根据 JSON 配置文件渲染 9:16 抖音热门盘点短视频与自定义封面。")
    parser.add_argument("--config", required=True, help="配置文件路径（参考 templates/digest-config.example.json）")
    parser.add_argument("--out-dir", default="output/rendered", help="输出目录（默认 output/rendered）")
    parser.add_argument("--preset", default="fast", choices=["ultrafast", "veryfast", "fast", "medium"], help="x264 编码速度预设")
    parser.add_argument("--no-bgm", action="store_true", help="不合成内置轻音乐（适合发抖音时使用站内音乐）")
    parser.add_argument("--bgm-file", default="", help="可选：使用本地自定义音频文件作为背景音")
    args = parser.parse_args()

    if not shutil.which("ffmpeg"):
        raise FileNotFoundError("未找到 ffmpeg，请先安装（Ubuntu: sudo apt-get install -y ffmpeg）。")

    cfg_path = Path(args.config).resolve()
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    theme_name = cfg.get("theme", "cyber_dark")
    if theme_name not in THEMES:
        raise ValueError(f"不支持的主题：{theme_name}，可选：{', '.join(THEMES)}")
    theme = THEMES[theme_name]

    raw_items = cfg.get("items") or []
    if not (1 <= len(raw_items) <= 6):
        raise ValueError("items 数量需在 1～6 条之间。")

    items = []
    for idx, it in enumerate(raw_items, 1):
        cpath = Path(it["cover"])
        if not cpath.is_absolute():
            # Resolve relative to cwd first, fallback to config directory
            if not cpath.is_file():
                alt = cfg_path.parent / cpath
                if alt.is_file():
                    cpath = alt
        if not cpath.is_file():
            raise FileNotFoundError(f"第 {idx} 条封面图不存在：{it['cover']}")
        copied = dict(it)
        copied["_cover_path"] = cpath
        copied["_accent_rgb"] = parse_hex_rgb(it.get("accent") or DEFAULT_ACCENTS[(idx - 1) % len(DEFAULT_ACCENTS)])
        items.append(copied)

    out_dir = Path(args.out_dir).resolve()
    work_dir = out_dir / "_work"
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    fonts = find_cjk_fonts()
    durs_cfg = cfg.get("durations", {})
    d_intro = float(durs_cfg.get("intro", 2.8))
    d_item = float(durs_cfg.get("item", 4.2))
    d_outro = float(durs_cfg.get("outro", 2.8))
    xf = float(durs_cfg.get("transition", 0.45))

    print("1/4 渲染画面与自定义封面...")
    intro_png = render_intro_and_cover(cfg, items, theme, fonts, work_dir, out_dir)
    outro_png = render_outro(cfg, items, theme, fonts, work_dir)
    item_assets = [render_item_overlay_and_cover(i, len(items), it, fonts, work_dir) for i, it in enumerate(items, 1)]

    n_scenes = len(items) + 2
    total_dur = d_intro + len(items) * d_item + d_outro - (n_scenes - 1) * xf

    audio_path: Path | None = None
    if args.bgm_file:
        audio_path = Path(args.bgm_file).resolve()
        if not audio_path.is_file():
            raise FileNotFoundError(f"自定义背景音不存在：{audio_path}")
    elif not args.no_bgm:
        print("2/4 生成原创环境轻音乐...")
        audio_path = work_dir / "bgm.wav"
        generate_ambient_bgm(total_dur + 0.3, audio_path)

    print("3/4 编码各场景动效片段...")
    clips: list[Path] = []
    durs: list[float] = []

    s0 = work_dir / "clip_0.mp4"
    run([
        "ffmpeg", "-y", "-loop", "1", "-i", str(intro_png),
        "-vf", f"scale=1620:2880,zoompan=z='1+0.0005*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={int(round(d_intro * FPS))}:s={W}x{H}:fps={FPS},format=yuv420p",
        "-t", str(d_intro), "-c:v", "libx264", "-preset", args.preset, "-crf", "18", "-pix_fmt", "yuv420p",
        str(s0),
    ])
    clips.append(s0)
    durs.append(d_intro)

    f_item = int(round(d_item * FPS))
    for idx, (hi_cover, overlay) in enumerate(item_assets, 1):
        c_mp4 = work_dir / f"clip_{idx}.mp4"
        zp = (
            f"zoompan=z='1+0.0007*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={f_item}:s=740x980:fps={FPS}"
            if idx % 2 == 1
            else f"zoompan=z='1.08-0.0006*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={f_item}:s=740x980:fps={FPS}"
        )
        fc = (
            f"color=c=#080c18:s={W}x{H}:r={FPS}:d={d_item}[base];"
            f"[0:v]{zp}[cov];"
            f"[base][cov]overlay=x=170:y=290:shortest=1[withcov];"
            f"[withcov][1:v]overlay=0:0:shortest=1,format=yuv420p[out]"
        )
        run([
            "ffmpeg", "-y", "-loop", "1", "-i", str(hi_cover), "-loop", "1", "-i", str(overlay),
            "-filter_complex", fc, "-map", "[out]",
            "-t", str(d_item), "-c:v", "libx264", "-preset", args.preset, "-crf", "18", "-pix_fmt", "yuv420p",
            str(c_mp4),
        ])
        clips.append(c_mp4)
        durs.append(d_item)

    s_end = work_dir / "clip_outro.mp4"
    run([
        "ffmpeg", "-y", "-loop", "1", "-i", str(outro_png),
        "-vf", f"scale=1620:2880,zoompan=z='1.04-0.0004*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={int(round(d_outro * FPS))}:s={W}x{H}:fps={FPS},format=yuv420p",
        "-t", str(d_outro), "-c:v", "libx264", "-preset", args.preset, "-crf", "18", "-pix_fmt", "yuv420p",
        str(s_end),
    ])
    clips.append(s_end)
    durs.append(d_outro)

    print("4/4 拼接转场、混音并生成预览缩略图...")
    inputs: list[str] = []
    for c in clips:
        inputs += ["-i", str(c)]
    if audio_path:
        inputs += ["-i", str(audio_path)]

    trans_cycle = ["smoothleft", "fade", "smoothleft", "fade", "dissolve", "fade", "dissolve"]
    fc_parts = []
    offset = durs[0] - xf
    prev = "[0:v]"
    for i in range(1, len(clips)):
        out_label = f"[v{i}]" if i < len(clips) - 1 else "[vout]"
        fc_parts.append(
            f"{prev}[{i}:v]xfade=transition={trans_cycle[(i - 1) % len(trans_cycle)]}:duration={xf}:offset={offset:.3f}{out_label}"
        )
        prev = out_label
        if i < len(clips) - 1:
            offset += durs[i] - xf

    final_mp4 = out_dir / "final.mp4"
    cmd = [
        "ffmpeg", "-y", *inputs,
        "-filter_complex", ";".join(fc_parts),
        "-map", "[vout]",
    ]
    if audio_path:
        cmd += ["-map", f"{len(clips)}:a", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest"]
    cmd += ["-c:v", "libx264", "-preset", args.preset, "-crf", "19", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(final_mp4)]
    run(cmd)

    # Extract midpoint keyframe of each scene for visual review
    thumbs = []
    cursor = 0.0
    for i, d in enumerate(durs):
        ts = max(0.2, cursor + d * 0.45)
        f_png = work_dir / f"frame_{i}.png"
        run(["ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(final_mp4), "-vframes", "1", str(f_png)])
        thumbs.append(Image.open(f_png).resize((360, 640), Image.Resampling.LANCZOS))
        cursor += d - xf

    cols = 3
    rows = math.ceil(len(thumbs) / cols)
    grid = Image.new("RGB", (360 * cols + 10 * (cols + 1), 640 * rows + 10 * (rows + 1)), (15, 23, 42))
    for i, th in enumerate(thumbs):
        r, c = divmod(i, cols)
        grid.paste(th, (10 + c * 370, 10 + r * 650))
    grid_path = out_dir / "preview_grid.png"
    grid.save(grid_path, quality=92)

    size_mb = final_mp4.stat().st_size / (1024 * 1024)
    print(f"渲染完成：")
    print(f"  - 成片视频：{final_mp4} ({size_mb:.2f} MB, 约 {total_dur:.2f} 秒)")
    print(f"  - 自定义封面：{out_dir / 'cover.png'}")
    print(f"  - 关键帧预览：{grid_path}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        sys.exit(1)
