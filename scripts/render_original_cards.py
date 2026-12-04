#!/usr/bin/env python3
"""Render a 100% original 9:16 vertical Douyin short video (hook / compare / template / points / cta cards)."""

from __future__ import annotations

import argparse
import json
import math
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
        "bg_bot": (17, 24, 46),
        "glows": [
            (220, 340, 360, (56, 189, 248, 70)),
            (860, 820, 380, (168, 85, 247, 62)),
            (540, 1460, 360, (45, 212, 191, 45)),
        ],
        "accent": (56, 189, 248),
        "accent2": (251, 191, 36),
        "badge_bg": (22, 36, 62),
        "badge_text": (186, 230, 253),
        "card_bg": (16, 23, 42),
        "card_border": (71, 85, 105),
    },
    "editorial_warm": {
        "bg_top": (24, 17, 15),
        "bg_bot": (38, 25, 20),
        "glows": [
            (220, 340, 360, (251, 146, 60, 66)),
            (860, 820, 380, (244, 63, 94, 48)),
            (540, 1460, 360, (251, 191, 36, 44)),
        ],
        "accent": (251, 191, 36),
        "accent2": (251, 113, 133),
        "badge_bg": (56, 34, 22),
        "badge_text": (254, 215, 170),
        "card_bg": (34, 24, 21),
        "card_border": (120, 82, 68),
    },
    "emerald_tech": {
        "bg_top": (7, 20, 22),
        "bg_bot": (12, 32, 36),
        "glows": [
            (220, 340, 360, (16, 185, 129, 72)),
            (860, 820, 380, (45, 212, 191, 56)),
            (540, 1460, 360, (56, 189, 248, 42)),
        ],
        "accent": (52, 211, 153),
        "accent2": (251, 191, 36),
        "badge_bg": (14, 46, 42),
        "badge_text": (167, 243, 208),
        "card_bg": (14, 34, 36),
        "card_border": (51, 95, 92),
    },
}


def parse_hex_rgb(value: str) -> tuple[int, int, int]:
    s = value.strip().lstrip("#")
    if len(s) != 6:
        raise ValueError(f"无效颜色值：{value}")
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
        raise FileNotFoundError("未找到中文字体，请安装 fonts-noto-cjk。")
    return bold, reg


def load_font(fonts, bold: bool, size: int) -> ImageFont.FreeTypeFont:
    path, idx = fonts[0] if bold else fonts[1]
    return ImageFont.truetype(path, size, index=idx)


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


def make_bg(theme: dict) -> Image.Image:
    top_rgb, bot_rgb = theme["bg_top"], theme["bg_bot"]
    strip = Image.new("RGBA", (1, H))
    spx = strip.load()
    for y in range(H):
        t = y / (H - 1)
        spx[0, y] = (
            int(top_rgb[0] + (bot_rgb[0] - top_rgb[0]) * t),
            int(top_rgb[1] + (bot_rgb[1] - top_rgb[1]) * t),
            int(top_rgb[2] + (bot_rgb[2] - top_rgb[2]) * t),
            255,
        )
    bg = strip.resize((W, H), Image.Resampling.NEAREST)

    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for cx, cy, rad, col in theme["glows"]:
        gd.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=col)
    glow = glow.filter(ImageFilter.GaussianBlur(145))
    bg = Image.alpha_composite(bg, glow)

    dots = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dots)
    for y in range(64, H, 64):
        for x in range(54, W, 64):
            dd.ellipse((x - 1, y - 1, x + 1, y + 1), fill=(255, 255, 255, 16))
    return Image.alpha_composite(bg, dots)


def draw_top_badge_and_progress(draw: ImageDraw.ImageDraw, badge: str, idx: int, total: int, theme: dict, fonts) -> None:
    f_badge = load_font(fonts, True, 28)
    accent = theme["accent"]
    bw = int(draw.textlength(badge, font=f_badge)) + 56
    bx = (W - bw) // 2
    draw.rounded_rectangle(
        (bx, 185, bx + bw, 248),
        radius=31,
        fill=(*theme["badge_bg"], 255),
        outline=(*accent, 255),
        width=2,
    )
    draw.text((W // 2, 216), badge, font=f_badge, fill=(*theme["badge_text"], 255), anchor="mm")

    # Compact progress bar below badge
    bar_w = 240
    bar_x = (W - bar_w) // 2
    draw.rounded_rectangle((bar_x, 272, bar_x + bar_w, 280), radius=4, fill=(255, 255, 255, 45))
    fill_w = max(24, int(bar_w * (idx + 1) / max(1, total)))
    draw.rounded_rectangle((bar_x, 272, bar_x + fill_w, 280), radius=4, fill=(*accent, 255))


def render_hook_slide(slide: dict, idx: int, total: int, theme: dict, fonts) -> Image.Image:
    canvas = make_bg(theme)
    draw = ImageDraw.Draw(canvas)
    accent = parse_hex_rgb(slide["accent"]) if slide.get("accent") else theme["accent"]
    accent2 = theme["accent2"]

    draw_top_badge_and_progress(draw, slide.get("badge", "建议先收藏"), idx, total, theme, fonts)

    # Big impactful headline centered in safe area (x: 84..936 to keep right icons clear)
    f_h1 = load_font(fonts, True, 78)
    f_h2 = load_font(fonts, True, 72)
    l1_lines = wrap_text(draw, slide.get("title_line1", ""), f_h1, 860)[:3]
    l2_lines = wrap_text(draw, slide.get("title_line2", ""), f_h2, 880)[:2]

    cur_y = 470
    for ln in l1_lines:
        draw.text((W // 2, cur_y), ln, font=f_h1, fill=(255, 255, 255, 255), anchor="mm")
        cur_y += 108
    cur_y += 28
    for ln in l2_lines:
        # Highlight pill behind key hook line
        tw = int(draw.textlength(ln, font=f_h2)) + 52
        draw.rounded_rectangle((W // 2 - tw // 2, cur_y - 48, W // 2 + tw // 2, cur_y + 48), radius=24, fill=(*accent2, 245))
        draw.text((W // 2, cur_y), ln, font=f_h2, fill=(12, 16, 28, 255), anchor="mm")
        cur_y += 116

    # Subtitle card
    sub = slide.get("subtitle", "")
    if sub:
        f_sub = load_font(fonts, False, 38)
        sub_lines = wrap_text(draw, sub, f_sub, 820)[:3]
        box_h = 64 + len(sub_lines) * 56
        by1 = max(cur_y + 40, 1080)
        draw.rounded_rectangle((96, by1, W - 96, by1 + box_h), radius=30, fill=(*theme["card_bg"], 240), outline=(*accent, 180), width=2)
        sy = by1 + 36
        for ln in sub_lines:
            draw.text((W // 2, sy + 20), ln, font=f_sub, fill=(226, 232, 240, 255), anchor="mm")
            sy += 56

    footer = slide.get("footer", "")
    if footer:
        f_foot = load_font(fonts, True, 32)
        draw.text((W // 2, 1560), footer, font=f_foot, fill=(*accent, 255), anchor="mm")

    return canvas.convert("RGB")


def render_compare_slide(slide: dict, idx: int, total: int, theme: dict, fonts) -> Image.Image:
    canvas = make_bg(theme)
    draw = ImageDraw.Draw(canvas)
    draw_top_badge_and_progress(draw, slide.get("badge", "核心对比"), idx, total, theme, fonts)

    f_title = load_font(fonts, True, 58)
    t_lines = wrap_text(draw, slide.get("title", ""), f_title, 860)[:2]
    cur_y = 370
    for ln in t_lines:
        draw.text((W // 2, cur_y), ln, font=f_title, fill=(255, 255, 255, 255), anchor="mm")
        cur_y += 78

    # Top card: Bad practice (muted red tint)
    card_x1, card_x2 = 84, 946
    bad_y1, bad_y2 = cur_y + 30, cur_y + 440
    draw.rounded_rectangle((card_x1, bad_y1, card_x2, bad_y2), radius=32, fill=(44, 18, 26, 245), outline=(248, 113, 113, 210), width=3)
    f_lbl = load_font(fonts, True, 34)
    bad_lbl = slide.get("bad_label", "普通写法").replace("❌", "").strip()
    draw.rounded_rectangle((card_x1 + 38, bad_y1 + 32, card_x1 + 128, bad_y1 + 76), radius=14, fill=(239, 68, 68, 235))
    draw.text((card_x1 + 83, bad_y1 + 54), "反例", font=load_font(fonts, True, 26), fill=(255, 255, 255, 255), anchor="mm")
    draw.text((card_x1 + 146, bad_y1 + 54), bad_lbl, font=f_lbl, fill=(252, 165, 165, 255), anchor="lm")
    f_body = load_font(fonts, False, 35)
    by = bad_y1 + 108
    for ln in wrap_text(draw, slide.get("bad_text", ""), f_body, card_x2 - card_x1 - 84)[:5]:
        draw.text((card_x1 + 42, by), ln, font=f_body, fill=(226, 232, 240, 235))
        by += 54

    # Bottom card: Good practice (vivid emerald/cyan tint)
    good_y1, good_y2 = bad_y2 + 44, bad_y2 + 540
    accent = theme["accent"]
    draw.rounded_rectangle((card_x1, good_y1, card_x2, good_y2), radius=32, fill=(14, 38, 44, 248), outline=(*accent, 235), width=3)
    good_lbl = slide.get("good_label", "高阶写法").replace("✅", "").strip()
    draw.rounded_rectangle((card_x1 + 38, good_y1 + 32, card_x1 + 128, good_y1 + 76), radius=14, fill=(*accent, 245))
    draw.text((card_x1 + 83, good_y1 + 54), "推荐", font=load_font(fonts, True, 26), fill=(10, 14, 24, 255), anchor="mm")
    draw.text((card_x1 + 146, good_y1 + 54), good_lbl, font=f_lbl, fill=(*accent, 255), anchor="lm")
    gy = good_y1 + 108
    for ln in wrap_text(draw, slide.get("good_text", ""), f_body, card_x2 - card_x1 - 84)[:6]:
        draw.text((card_x1 + 42, gy), ln, font=f_body, fill=(255, 255, 255, 255))
        gy += 54

    return canvas.convert("RGB")


def render_template_slide(slide: dict, idx: int, total: int, theme: dict, fonts) -> Image.Image:
    canvas = make_bg(theme)
    draw = ImageDraw.Draw(canvas)
    accent = parse_hex_rgb(slide["accent"]) if slide.get("accent") else theme["accent"]
    draw_top_badge_and_progress(draw, slide.get("badge", "直接照抄模板"), idx, total, theme, fonts)

    f_title = load_font(fonts, True, 56)
    cur_y = 365
    for ln in wrap_text(draw, slide.get("title", ""), f_title, 860)[:2]:
        draw.text((W // 2, cur_y), ln, font=f_title, fill=(255, 255, 255, 255), anchor="mm")
        cur_y += 74

    # Code/Prompt style framed container
    blocks = slide.get("blocks") or []
    cx1, cx2 = 76, 952
    cy1 = cur_y + 26
    cy2 = 1605
    draw.rounded_rectangle((cx1, cy1, cx2, cy2), radius=34, fill=(*theme["card_bg"], 248), outline=(*accent, 220), width=3)
    # Top mac-style subtle accent dots
    for di, col in enumerate(((248, 113, 113), (251, 191, 36), (52, 211, 153))):
        draw.ellipse((cx1 + 36 + di * 30, cy1 + 30, cx1 + 52 + di * 30, cy1 + 46), fill=(*col, 230))
    f_hint = load_font(fonts, False, 25)
    draw.text((cx2 - 36, cy1 + 38), "暂停截图 · 直接套用", font=f_hint, fill=(148, 163, 184, 240), anchor="rm")
    draw.line((cx1 + 28, cy1 + 74, cx2 - 28, cy1 + 74), fill=(255, 255, 255, 35), width=2)

    inner_y = cy1 + 102
    f_bl = load_font(fonts, True, 34)
    f_bb = load_font(fonts, False, 32)
    max_w = cx2 - cx1 - 84
    for b in blocks[:4]:
        # Pill label
        lbl = b.get("label", "")
        lw = int(draw.textlength(lbl, font=f_bl)) + 34
        draw.rounded_rectangle((cx1 + 38, inner_y, cx1 + 38 + lw, inner_y + 50), radius=14, fill=(*accent, 240))
        draw.text((cx1 + 38 + lw // 2, inner_y + 25), lbl, font=f_bl, fill=(10, 14, 24, 255), anchor="mm")
        inner_y += 66
        for ln in wrap_text(draw, b.get("body", ""), f_bb, max_w)[:4]:
            draw.text((cx1 + 42, inner_y), ln, font=f_bb, fill=(241, 245, 249, 255))
            inner_y += 48
        inner_y += 28

    return canvas.convert("RGB")


def render_points_slide(slide: dict, idx: int, total: int, theme: dict, fonts) -> Image.Image:
    canvas = make_bg(theme)
    draw = ImageDraw.Draw(canvas)
    accent = parse_hex_rgb(slide["accent"]) if slide.get("accent") else theme["accent"]
    draw_top_badge_and_progress(draw, slide.get("badge", "关键要点"), idx, total, theme, fonts)

    f_title = load_font(fonts, True, 58)
    cur_y = 370
    for ln in wrap_text(draw, slide.get("title", ""), f_title, 860)[:2]:
        draw.text((W // 2, cur_y), ln, font=f_title, fill=(255, 255, 255, 255), anchor="mm")
        cur_y += 76

    pts = slide.get("points") or []
    avail = 1600 - (cur_y + 30)
    gap = 28
    card_h = min(310, (avail - gap * max(0, len(pts) - 1)) // max(1, len(pts)))
    y = cur_y + 30

    f_num = load_font(fonts, True, 42)
    f_pt = load_font(fonts, True, 38)
    f_pd = load_font(fonts, False, 31)
    cx1, cx2 = 76, 952

    for pi, p in enumerate(pts[:4], 1):
        draw.rounded_rectangle((cx1, y, cx2, y + card_h), radius=30, fill=(*theme["card_bg"], 244), outline=(*accent, 175), width=2)
        draw.rounded_rectangle((cx1 + 32, y + 34, cx1 + 104, y + 106), radius=22, fill=(*accent, 245))
        draw.text((cx1 + 68, y + 70), f"0{pi}", font=f_num, fill=(10, 14, 24, 255), anchor="mm")

        tx = cx1 + 130
        max_w = cx2 - tx - 36
        draw.text((tx, y + 70), p.get("title", ""), font=f_pt, fill=(255, 255, 255, 255), anchor="lm")
        dy = y + 124
        for ln in wrap_text(draw, p.get("desc", ""), f_pd, max_w)[:3]:
            draw.text((tx, dy), ln, font=f_pd, fill=(203, 213, 225, 245))
            dy += 46
        y += card_h + gap

    return canvas.convert("RGB")


def render_cta_slide(slide: dict, idx: int, total: int, theme: dict, fonts) -> Image.Image:
    canvas = make_bg(theme)
    draw = ImageDraw.Draw(canvas)
    accent = theme["accent"]
    accent2 = theme["accent2"]
    draw_top_badge_and_progress(draw, slide.get("badge", "收藏备用"), idx, total, theme, fonts)

    f_h = load_font(fonts, True, 70)
    cur_y = 660
    for ln in wrap_text(draw, slide.get("title", ""), f_h, 860)[:3]:
        draw.text((W // 2, cur_y), ln, font=f_h, fill=(255, 255, 255, 255), anchor="mm")
        cur_y += 96

    sub = slide.get("subtitle", "")
    if sub:
        f_sub = load_font(fonts, False, 38)
        sub_lines = wrap_text(draw, sub, f_sub, 780)[:4]
        by1 = cur_y + 42
        bh = 68 + len(sub_lines) * 58
        draw.rounded_rectangle((96, by1, W - 96, by1 + bh), radius=32, fill=(*theme["card_bg"], 245), outline=(*accent2, 225), width=3)
        sy = by1 + 38
        for ln in sub_lines:
            draw.text((W // 2, sy + 20), ln, font=f_sub, fill=(254, 243, 199, 255), anchor="mm")
            sy += 58

    footer = slide.get("footer", "")
    if footer:
        f_foot = load_font(fonts, True, 32)
        draw.text((W // 2, 1520), footer, font=f_foot, fill=(*accent, 255), anchor="mm")

    return canvas.convert("RGB")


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
        pad_l = pad_r = 0.0
        for j, freq in enumerate(chords[c_idx]):
            phase = 2.0 * math.pi * freq * t
            w = 0.14 if j == 0 else 0.085
            pad_l += w * (math.sin(phase) + 0.18 * math.sin(2.0 * phase))
            pad_r += w * (math.sin(2.0 * math.pi * (freq * 1.0025) * t) + 0.16 * math.sin(4.0 * math.pi * (freq * 1.0025) * t))
        pad_l *= c_env
        pad_r *= c_env

        s_idx = int(t / step_dur) % len(arp_notes)
        s_local = t % step_dur
        pluck_env = math.exp(-s_local * 6.5) * (1.0 - math.exp(-s_local * 90.0))
        afreq = arp_notes[s_idx]
        pluck = 0.12 * pluck_env * (math.sin(2.0 * math.pi * afreq * t) + 0.25 * math.sin(4.0 * math.pi * afreq * t))
        pan = 0.35 if (s_idx % 2 == 0) else 0.65
        pulse = 0.06 * math.exp(-s_local * 12.0) * math.sin(2.0 * math.pi * 65.4 * t)

        gain = 0.55 * min(1.0, t / 1.4) * min(1.0, max(0.0, (duration_sec - t) / 2.0))
        left = max(-0.95, min(0.95, (pad_l + pluck * (1.0 - pan) + pulse) * gain))
        right = max(-0.95, min(0.95, (pad_r + pluck * pan + pulse) * gain))
        frames.extend(struct.pack("<hh", int(left * 32767), int(right * 32767)))

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))


def run(cmd: list[str]) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"命令失败：{' '.join(cmd)}\n{res.stderr[-2000:]}")


RENDERERS = {
    "hook": render_hook_slide,
    "compare": render_compare_slide,
    "template": render_template_slide,
    "points": render_points_slide,
    "cta": render_cta_slide,
}


def main() -> None:
    parser = argparse.ArgumentParser(description="渲染 100% 原创同款 9:16 竖屏干货/观点/模板卡片短视频。")
    parser.add_argument("--config", required=True, help="JSON 配置文件（参考 templates/original-cards-config.example.json）")
    parser.add_argument("--out-dir", default="output/original_cards", help="输出目录")
    parser.add_argument("--preset", default="fast", choices=["ultrafast", "veryfast", "fast", "medium"])
    parser.add_argument("--no-bgm", action="store_true", help="不生成内置轻音乐")
    parser.add_argument("--bgm-file", default="", help="可选：使用自定义配音/口播或背景音频文件")
    args = parser.parse_args()

    if not shutil.which("ffmpeg"):
        raise FileNotFoundError("未找到 ffmpeg，请先安装。")

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    theme_name = cfg.get("theme", "cyber_dark")
    if theme_name not in THEMES:
        raise ValueError(f"不支持的主题：{theme_name}，可选：{', '.join(THEMES)}")
    theme = THEMES[theme_name]

    slides = cfg.get("slides") or []
    if len(slides) < 2:
        raise ValueError("slides 至少需要 2 屏。")

    out_dir = Path(args.out_dir).resolve()
    work_dir = out_dir / "_work"
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    fonts = find_cjk_fonts()
    xf = float((cfg.get("durations") or {}).get("transition", 0.4))

    print("1/4 渲染各屏原创视觉卡片与封面...")
    slide_pngs: list[Path] = []
    durs: list[float] = []
    for i, sl in enumerate(slides):
        stype = sl.get("type", "points")
        if stype not in RENDERERS:
            raise ValueError(f"第 {i + 1} 屏类型不支持：{stype}，可选：{', '.join(RENDERERS)}")
        img = RENDERERS[stype](sl, i, len(slides), theme, fonts)
        p = work_dir / f"slide_{i}.png"
        img.save(p, quality=95)
        slide_pngs.append(p)
        durs.append(float(sl.get("duration", 4.0)))
        if i == 0:
            img.save(out_dir / "cover.png", quality=95)

    total_dur = sum(durs) - xf * (len(durs) - 1)

    audio_path: Path | None = None
    if args.bgm_file:
        audio_path = Path(args.bgm_file).resolve()
        if not audio_path.is_file():
            raise FileNotFoundError(f"音频文件不存在：{audio_path}")
    elif not args.no_bgm:
        print("2/4 生成原创环境轻音乐...")
        audio_path = work_dir / "bgm.wav"
        generate_ambient_bgm(total_dur + 0.3, audio_path)

    print("3/4 编码各屏微动效片段...")
    clips: list[Path] = []
    for i, (png, dur) in enumerate(zip(slide_pngs, durs)):
        c_mp4 = work_dir / f"clip_{i}.mp4"
        n_frames = int(round(dur * FPS))
        zp = (
            f"scale=1620:2880,zoompan=z='1+0.00045*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n_frames}:s={W}x{H}:fps={FPS},format=yuv420p"
            if i % 2 == 0
            else f"scale=1620:2880,zoompan=z='1.04-0.00035*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n_frames}:s={W}x{H}:fps={FPS},format=yuv420p"
        )
        run([
            "ffmpeg", "-y", "-loop", "1", "-i", str(png),
            "-vf", zp, "-t", str(dur),
            "-c:v", "libx264", "-preset", args.preset, "-crf", "18", "-pix_fmt", "yuv420p",
            str(c_mp4),
        ])
        clips.append(c_mp4)

    print("4/4 拼接转场并导出成片与预览图...")
    inputs: list[str] = []
    for c in clips:
        inputs += ["-i", str(c)]
    if audio_path:
        inputs += ["-i", str(audio_path)]

    trans_cycle = ["smoothleft", "fade", "smoothup", "fade", "dissolve"]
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
    cmd = ["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(fc_parts), "-map", "[vout]"]
    if audio_path:
        cmd += ["-map", f"{len(clips)}:a", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest"]
    cmd += ["-c:v", "libx264", "-preset", args.preset, "-crf", "19", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(final_mp4)]
    run(cmd)

    # Preview contact sheet directly from rendered slides
    thumbs = [Image.open(p).resize((360, 640), Image.Resampling.LANCZOS) for p in slide_pngs]
    cols = min(3, len(thumbs))
    rows = math.ceil(len(thumbs) / cols)
    grid = Image.new("RGB", (360 * cols + 10 * (cols + 1), 640 * rows + 10 * (rows + 1)), (15, 23, 42))
    for i, th in enumerate(thumbs):
        r, c = divmod(i, cols)
        grid.paste(th, (10 + c * 370, 10 + r * 650))
    grid_path = out_dir / "preview_grid.png"
    grid.save(grid_path, quality=92)

    size_mb = final_mp4.stat().st_size / (1024 * 1024)
    print("渲染完成：")
    print(f"  - 原创同款成片：{final_mp4} ({size_mb:.2f} MB, 约 {total_dur:.2f} 秒)")
    print(f"  - 自定义封面：{out_dir / 'cover.png'}")
    print(f"  - 关键帧预览：{grid_path}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        sys.exit(1)
