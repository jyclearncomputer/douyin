#!/usr/bin/env python3
"""End-to-end 9:16 vertical video builder (v2.0) for 「今天要体验的人生副本是……」episodes.

Upgrades in v2.0:
- Full-bleed 9:16 (1080x1920) default layout with zero wasted borders (optional legacy three_band mode)
- Intro-only title overlay that smoothly fades out after the opening hook (no permanent clutter)
- High-frequency multi-shot editing with 6 camera motions (zoom_in/zoom_out/pan_left/pan_right/pan_up/pan_down)
  and smooth xfade film dissolves between scenes
- Per-scene voice emotion overrides (voice_rate / voice_pitch) via edge-tts or custom audio files
- 3-layer cinematic audio mix: normalized narration + lush multi-layer piano/strings BGM with real-time
  sidechaincompress voice ducking + per-scene ambient soundscapes (ambience) and story SFX (sfx)
"""

from __future__ import annotations

import argparse
import array
import asyncio
import json
import math
import random
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
FPS = 30
SR = 48000
SYNTH_SR = 24000

# Legacy three-band geometry (only used when layout == "three_band")
FRAME_W, FRAME_H = 1040, 585
FRAME_X = (W - FRAME_W) // 2
FRAME_Y = 408

THEMES = {
    "warm_cinema": {
        "fallback_top": (18, 24, 38),
        "fallback_bot": (34, 24, 20),
        "accent": (251, 191, 36),
        "line1_color": (253, 224, 71),
        "line2_color": (248, 113, 113),
        "border_glow": (251, 191, 36, 180),
        "bgm_mood": "warm",
    },
    "dark_comic": {
        "fallback_top": (20, 14, 24),
        "fallback_bot": (34, 14, 26),
        "accent": (244, 63, 94),
        "line1_color": (255, 255, 255),
        "line2_color": (251, 113, 133),
        "border_glow": (244, 63, 94, 210),
        "bgm_mood": "moody",
    },
    "cool_night": {
        "fallback_top": (10, 18, 34),
        "fallback_bot": (16, 28, 48),
        "accent": (56, 189, 248),
        "line1_color": (253, 224, 71),
        "line2_color": (125, 211, 252),
        "border_glow": (56, 189, 248, 190),
        "bgm_mood": "cinematic_night",
    },
}


def run(cmd: list[str]) -> str:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"命令执行失败：{' '.join(cmd)}\n{res.stderr[-2000:]}")
    return res.stdout


def probe_duration(path: Path) -> float:
    out = run([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]).strip()
    return float(out)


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


def fit_crop(im: Image.Image, tw: int, th: int) -> Image.Image:
    im = im.convert("RGB")
    iw, ih = im.size
    scale = max(tw / iw, th / ih)
    nw, nh = int(round(iw * scale)), int(round(ih * scale))
    resized = im.resize((nw, nh), Image.Resampling.LANCZOS)
    l = (nw - tw) // 2
    t = (nh - th) // 2
    return resized.crop((l, t, l + tw, t + th))


async def synth_edge_tts(text: str, voice: str, rate: str, pitch: str, dest_mp3: Path) -> None:
    import edge_tts

    comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
    await comm.save(str(dest_mp3))


def make_silence_wav(duration: float, dest_wav: Path, sr: int = SR) -> None:
    run([
        "ffmpeg", "-y", "-f", "lavfi", "-i", f"anullsrc=r={sr}:cl=stereo",
        "-t", f"{duration:.3f}", "-c:a", "pcm_s16le", str(dest_wav),
    ])


def normalize_to_wav(src: Path, dest_wav: Path) -> None:
    run([
        "ffmpeg", "-y", "-i", str(src),
        "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(dest_wav),
    ])


def fmt_srt_time(sec: float) -> str:
    ms_total = max(0, int(round(sec * 1000)))
    h, rem = divmod(ms_total, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_stereo_wav(samples_l: list[float], samples_r: list[float], dest_wav: Path, sr: int = SR) -> None:
    pcm = array.array("h")
    for l_val, r_val in zip(samples_l, samples_r):
        li = 32767 if l_val >= 1.0 else (-32767 if l_val <= -1.0 else int(l_val * 32767))
        ri = 32767 if r_val >= 1.0 else (-32767 if r_val <= -1.0 else int(r_val * 32767))
        pcm.append(li)
        pcm.append(ri)
    with wave.open(str(dest_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def generate_cinematic_bgm(duration_sec: float, mood: str, out_wav: Path) -> None:
    """Synthesize a rich multi-layer cinema score (piano arpeggio + warm strings + cello bass + gentle pulse)."""
    sr = SYNTH_SR
    n_samples = int(duration_sec * sr)
    if mood == "warm":
        chords = [
            [130.81, 196.00, 246.94, 293.66, 329.63],  # Cmaj9
            [110.00, 164.81, 220.00, 246.94, 329.63],  # Am9
            [87.31, 130.81, 174.61, 220.00, 261.63],   # Fmaj7
            [98.00, 146.83, 196.00, 246.94, 293.66],   # G6
        ]
        arp = [523.25, 659.25, 587.33, 493.88, 440.00, 523.25, 392.00, 440.00]
    else:
        # Emotional cinematic night progression: Am9 -> Fmaj7 -> Dm9 -> E7sus4
        chords = [
            [110.00, 164.81, 220.00, 246.94, 329.63],  # Am9
            [87.31, 130.81, 174.61, 220.00, 261.63],   # Fmaj7
            [73.42, 146.83, 174.61, 220.00, 329.63],   # Dm9
            [82.41, 123.47, 164.81, 220.00, 246.94],   # E7sus4
        ]
        arp = [440.00, 523.25, 659.25, 587.33, 523.25, 440.00, 392.00, 329.63]

    chord_dur = 4.0
    arp_dur = 0.50
    pulse_dur = 1.00
    two_pi = 2.0 * math.pi
    sin = math.sin
    exp = math.exp

    # Stereo delay ring buffer (~240ms & ~370ms) for lush film space
    d1_len = int(0.24 * sr)
    d2_len = int(0.37 * sr)
    d1_l = [0.0] * d1_len
    d2_r = [0.0] * d2_len
    lp_l = lp_r = 0.0
    pcm = array.array("h", [0]) * (n_samples * 2)

    for i in range(n_samples):
        t = i / sr
        c_idx = int(t / chord_dur) & 3
        c_loc = t - int(t / chord_dur) * chord_dur
        c_env = sin(math.pi * (c_loc / chord_dur)) ** 0.38

        chord = chords[c_idx]
        # 1. Deep cello bass + warm stereo strings pad
        p0 = two_pi * chord[0] * t
        bass = 0.22 * (sin(p0) + 0.35 * sin(2.0 * p0))
        pad_l = bass
        pad_r = bass
        vib = 1.0 + 0.014 * sin(two_pi * 4.2 * t)
        for freq in chord[1:]:
            p1 = two_pi * freq * t
            p2 = p1 * 1.003
            pad_l += 0.088 * vib * (sin(p1) + 0.26 * sin(2.0 * p1))
            pad_r += 0.088 * vib * (sin(p2) + 0.26 * sin(2.0 * p2))
        pad_l *= c_env
        pad_r *= c_env

        # 2. Felt piano arpeggio with realistic attack/decay
        a_step = int(t / arp_dur)
        a_idx = a_step & 7
        a_loc = t - a_step * arp_dur
        p_env = exp(-a_loc * 3.8) * (1.0 - exp(-a_loc * 160.0))
        pa = two_pi * arp[a_idx] * t
        piano = 0.21 * p_env * (sin(pa) + 0.35 * sin(2.0 * pa) * exp(-a_loc * 5.0))
        pan = 0.32 if (a_idx & 1 == 0) else 0.68

        # 3. Subtle cinematic sub pulse every second
        pl_loc = t - int(t)
        sub_pulse = 0.11 * exp(-pl_loc * 9.0) * sin(0.5 * p0)

        raw_l = pad_l + piano * (1.0 - pan) + sub_pulse
        raw_r = pad_r + piano * pan + sub_pulse

        idx1 = i % d1_len
        idx2 = i % d2_len
        wet_l = raw_l + 0.28 * d1_l[idx1]
        wet_r = raw_r + 0.26 * d2_r[idx2]
        d1_l[idx1] = raw_r * 0.6 + d1_l[idx1] * 0.35
        d2_r[idx2] = raw_l * 0.6 + d2_r[idx2] * 0.35

        lp_l = lp_l * 0.45 + wet_l * 0.55
        lp_r = lp_r * 0.45 + wet_r * 0.55

        fade_in = 1.0 if t >= 1.2 else t / 1.2
        rem = duration_sec - t
        fade_out = 1.0 if rem >= 2.2 else (0.0 if rem <= 0.0 else rem / 2.2)
        gain = 0.70 * fade_in * fade_out * 32767.0

        li = int(lp_l * gain)
        ri = int(lp_r * gain)
        pcm[i * 2] = 32767 if li > 32767 else (-32767 if li < -32767 else li)
        pcm[i * 2 + 1] = 32767 if ri > 32767 else (-32767 if ri < -32767 else ri)

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def synth_ambience_segment(kind: str, duration: float, out_wav: Path, seed: int = 42) -> None:
    """Generate subtle procedural environmental room tone for storytelling immersion."""
    sr = SYNTH_SR
    rng = random.Random(seed)
    n = int(duration * sr)
    sl = [0.0] * n
    sr_arr = [0.0] * n
    lp1 = lp2 = 0.0
    two_pi = 2.0 * math.pi
    sin = math.sin

    for i in range(n):
        t = i / sr
        fade = min(1.0, t / 0.35) * min(1.0, max(0.0, (duration - t) / 0.35))
        white = rng.uniform(-1.0, 1.0)
        lp1 = lp1 * 0.94 + white * 0.06
        lp2 = lp2 * 0.975 + lp1 * 0.025

        if kind == "mall_hum":
            hum = 0.07 * sin(two_pi * 55.0 * t) + 0.04 * sin(two_pi * 110.0 * t)
            val = (hum + lp2 * 0.34) * fade * 0.55
            sl[i] = val
            sr_arr[i] = val * 0.96 + lp1 * 0.03 * fade
        elif kind == "office_night":
            buzz = 0.04 * sin(two_pi * 100.0 * t)
            val = (buzz + lp1 * 0.22) * fade * 0.45
            sl[i] = val
            sr_arr[i] = val
        elif kind == "rain_wind":
            gust = 0.7 + 0.3 * sin(two_pi * 0.22 * t)
            sl[i] = (lp1 * 0.35 + lp2 * 0.45) * gust * fade * 0.55
            sr_arr[i] = (lp1 * 0.32 + lp2 * 0.48) * gust * fade * 0.55
        elif kind == "dawn_city":
            sl[i] = (lp1 * 0.18 + lp2 * 0.28) * fade * 0.45
            sr_arr[i] = (lp1 * 0.20 + lp2 * 0.26) * fade * 0.45
        else:
            sl[i] = lp2 * 0.2 * fade
            sr_arr[i] = lp2 * 0.2 * fade

    write_stereo_wav(sl, sr_arr, out_wav, sr=sr)


def synth_sfx(kind: str, out_wav: Path) -> None:
    """Generate short procedural foley / UI accent sounds for scene transitions & dramatic beats."""
    rng = random.Random(100 + sum(ord(c) for c in kind))
    dur_map = {
        "flashlight_click": 0.45,
        "footsteps_echo": 2.6,
        "keyboard": 2.2,
        "phone_ping": 0.85,
        "switch_click": 0.45,
        "elevator_clank": 1.3,
        "heartbeat_low": 2.6,
        "walkie_static": 0.95,
        "clock_tick": 2.5,
        "morning_chime": 2.0,
    }
    dur = dur_map.get(kind, 0.8)
    n = int(dur * SR)
    sl = [0.0] * n
    sr_arr = [0.0] * n

    if kind in ("flashlight_click", "switch_click"):
        for i in range(n):
            t = i / SR
            env1 = math.exp(-t * 140.0)
            env2 = math.exp(-max(0.0, t - 0.045) * 160.0) if t >= 0.045 else 0.0
            v = (env1 * 0.65 + env2 * 0.45) * (rng.uniform(-1, 1) * 0.6 + math.sin(2 * math.pi * 1600 * t) * 0.4)
            sl[i] = sr_arr[i] = v * 0.55
    elif kind == "footsteps_echo":
        steps = [0.15, 0.78, 1.42, 2.04]
        for st in steps:
            for echo_i, (delay, amp) in enumerate([(0.0, 0.48), (0.14, 0.22), (0.28, 0.11)]):
                start = int((st + delay) * SR)
                length = int(0.12 * SR)
                for k in range(length):
                    idx = start + k
                    if idx >= n:
                        break
                    lt = k / SR
                    env = math.exp(-lt * 34.0)
                    v = env * amp * (0.65 * math.sin(2 * math.pi * (145 - lt * 600) * lt) + 0.35 * rng.uniform(-1, 1))
                    sl[idx] += v * (0.95 if echo_i % 2 == 0 else 0.75)
                    sr_arr[idx] += v * (0.75 if echo_i % 2 == 0 else 0.95)
    elif kind == "keyboard":
        t_cur = 0.08
        while t_cur < dur - 0.12:
            start = int(t_cur * SR)
            for k in range(int(0.035 * SR)):
                if start + k >= n:
                    break
                lt = k / SR
                v = math.exp(-lt * 130.0) * 0.28 * (rng.uniform(-1, 1) * 0.7 + math.sin(2 * math.pi * 2400 * lt) * 0.3)
                sl[start + k] += v
                sr_arr[start + k] += v
            t_cur += rng.uniform(0.07, 0.19)
    elif kind == "phone_ping":
        for i in range(n):
            t = i / SR
            n1 = math.exp(-t * 10.0) * math.sin(2 * math.pi * 987.77 * t)
            n2 = (math.exp(-(t - 0.14) * 7.5) * math.sin(2 * math.pi * 1318.51 * (t - 0.14))) if t >= 0.14 else 0.0
            v = (n1 * 0.32 + n2 * 0.36) * (1.0 - math.exp(-t * 200.0))
            sl[i] = sr_arr[i] = v
    elif kind == "elevator_clank":
        for i in range(n):
            t = i / SR
            clank = math.exp(-t * 9.0) * (
                0.45 * math.sin(2 * math.pi * 185 * t)
                + 0.35 * math.sin(2 * math.pi * 312 * t)
                + 0.25 * math.sin(2 * math.pi * 590 * t) * math.exp(-t * 14.0)
                + 0.20 * rng.uniform(-1, 1) * math.exp(-t * 28.0)
            )
            sl[i] = sr_arr[i] = clank * 0.65
    elif kind == "heartbeat_low":
        beats = [0.2, 0.46, 1.25, 1.51]
        for b in beats:
            start = int(b * SR)
            for k in range(int(0.24 * SR)):
                if start + k >= n:
                    break
                lt = k / SR
                v = math.exp(-lt * 18.0) * math.sin(2 * math.pi * (58.0 - lt * 40.0) * lt) * 0.65
                sl[start + k] += v
                sr_arr[start + k] += v
    elif kind == "walkie_static":
        for i in range(n):
            t = i / SR
            env = math.sin(math.pi * min(1.0, t / dur)) ** 0.35
            beep = 0.28 * math.sin(2 * math.pi * 1750 * t) if t < 0.12 else 0.0
            crackle = 0.26 * rng.uniform(-1, 1) * (1.0 if 0.10 <= t <= 0.78 else 0.2)
            sl[i] = sr_arr[i] = (beep + crackle) * env * 0.6
    elif kind == "clock_tick":
        for sec_i in range(4):
            start = int((0.15 + sec_i * 0.62) * SR)
            freq = 1850.0 if sec_i % 2 == 0 else 1520.0
            for k in range(int(0.03 * SR)):
                if start + k >= n:
                    break
                lt = k / SR
                v = math.exp(-lt * 150.0) * 0.32 * math.sin(2 * math.pi * freq * lt)
                sl[start + k] += v
                sr_arr[start + k] += v
    elif kind == "morning_chime":
        notes = [(0.0, 523.25), (0.18, 659.25), (0.36, 783.99), (0.58, 1046.50)]
        for st, f in notes:
            start = int(st * SR)
            for k in range(int(1.3 * SR)):
                if start + k >= n:
                    break
                lt = k / SR
                v = 0.20 * math.exp(-lt * 3.2) * (1.0 - math.exp(-lt * 120.0)) * (
                    math.sin(2 * math.pi * f * lt) + 0.25 * math.sin(4 * math.pi * f * lt)
                )
                sl[start + k] += v
                sr_arr[start + k] += v

    write_stereo_wav(sl, sr_arr, out_wav)


def make_storyboard_placeholder(scene: dict, idx: int, total: int, theme: dict, fonts, full_vertical: bool) -> Image.Image:
    pw, ph = (1080, 1920) if full_vertical else (1600, 900)
    top_rgb, bot_rgb = theme["fallback_top"], theme["fallback_bot"]
    strip = Image.new("RGBA", (1, ph))
    spx = strip.load()
    for y in range(ph):
        t = y / (ph - 1)
        spx[0, y] = (
            int(top_rgb[0] + (bot_rgb[0] - top_rgb[0]) * t),
            int(top_rgb[1] + (bot_rgb[1] - top_rgb[1]) * t),
            int(top_rgb[2] + (bot_rgb[2] - top_rgb[2]) * t),
            255,
        )
    im = strip.resize((pw, ph), Image.Resampling.NEAREST)
    glow = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    accent = theme["accent"]
    ImageDraw.Draw(glow).ellipse((pw * 0.15, ph * 0.2, pw * 0.85, ph * 0.8), fill=(*accent, 52))
    glow = glow.filter(ImageFilter.GaussianBlur(130))
    im = Image.alpha_composite(im, glow)

    draw = ImageDraw.Draw(im)
    sid = scene.get("id", f"S{idx:02d}")
    f_tag = load_font(fonts, True, 34)
    tag_text = f"{sid} / {total:02d}  ·  {scene.get('stage', '分镜样片')}"
    tw = int(draw.textlength(tag_text, font=f_tag)) + 52
    draw.rounded_rectangle((pw // 2 - tw // 2, 220 if full_vertical else 80, pw // 2 + tw // 2, (286 if full_vertical else 146)), radius=33, fill=(*accent, 235))
    draw.text((pw // 2, 253 if full_vertical else 113), tag_text, font=f_tag, fill=(14, 18, 28, 255), anchor="mm")

    f_desc = load_font(fonts, True, 48)
    desc = scene.get("visual_desc") or "请将 9:16 竖屏插画或图生视频路径填入 episode.json 的 media 字段"
    lines = wrap_text(draw, desc, f_desc, pw - 180)[:6]
    start_y = ph // 2 - (len(lines) * 70) // 2
    for ln in lines:
        draw.text((pw // 2, start_y), ln, font=f_desc, fill=(248, 250, 252, 255), anchor="mm")
        start_y += 70
    return im.convert("RGB")


def build_fullscreen_scrim(disclaimer: str, fonts) -> Image.Image:
    """Subtle top/bottom cinematic gradient scrim over full-bleed 9:16 footage so subtitles pop cleanly."""
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    strip = Image.new("RGBA", (1, H), (0, 0, 0, 0))
    spx = strip.load()
    for y in range(H):
        if y < 220:
            a = int(105 * (1.0 - y / 220.0) ** 1.4)
            spx[0, y] = (6, 9, 16, a)
        elif y > 1320:
            t = (y - 1320) / (H - 1320)
            a = int(205 * (t ** 1.35))
            spx[0, y] = (6, 9, 16, a)
    overlay = Image.alpha_composite(overlay, strip.resize((W, H), Image.Resampling.NEAREST))
    if disclaimer:
        draw = ImageDraw.Draw(overlay)
        f_dis = load_font(fonts, False, 24)
        draw.text((W // 2, 1622), disclaimer, font=f_dis, fill=(226, 232, 240, 175), anchor="mm")
    return overlay


def build_intro_title_overlay(series_title: str, title_lines: list[str], theme: dict, fonts) -> Image.Image:
    """Cinematic intro hook title shown ONLY for the first ~3.5s (and used on cover.png)."""
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    # Compact glowing series badge at top safe zone
    f_badge = load_font(fonts, True, 38)
    bw = int(draw.textlength(series_title, font=f_badge)) + 64
    bx = (W - bw) // 2
    draw.rounded_rectangle(
        (bx, 200, bx + bw, 272),
        radius=36,
        fill=(10, 14, 24, 210),
        outline=(*theme["accent"], 240),
        width=3,
    )
    draw.text((W // 2, 236), series_title, font=f_badge, fill=(255, 255, 255, 255), anchor="mm")

    # Punchy dual-color hook headline positioned cleanly in upper-mid third (leaves subject visible!)
    f_t1 = load_font(fonts, True, 74)
    f_t2 = load_font(fonts, True, 74)
    if len(title_lines) >= 1 and title_lines[0]:
        draw.text(
            (W // 2, 368),
            title_lines[0],
            font=f_t1,
            fill=(*theme["line1_color"], 255),
            anchor="mm",
            stroke_width=10,
            stroke_fill=(8, 10, 18, 255),
        )
    if len(title_lines) >= 2 and title_lines[1]:
        draw.text(
            (W // 2, 472),
            title_lines[1],
            font=f_t2,
            fill=(*theme["line2_color"], 255),
            anchor="mm",
            stroke_width=10,
            stroke_fill=(8, 10, 18, 255),
        )
    return canvas


def build_three_band_overlay(
    bg_source: Image.Image,
    series_title: str,
    title_lines: list[str],
    disclaimer: str,
    theme: dict,
    fonts,
) -> Image.Image:
    bg = fit_crop(bg_source, W, H).filter(ImageFilter.GaussianBlur(42)).convert("RGBA")
    scrim = Image.new("RGBA", (1, H))
    spx = scrim.load()
    for y in range(H):
        t = y / (H - 1)
        spx[0, y] = (8, 10, 18, int(140 + 65 * t))
    bg = Image.alpha_composite(bg, scrim.resize((W, H), Image.Resampling.NEAREST))

    x1, y1, x2, y2 = FRAME_X, FRAME_Y, FRAME_X + FRAME_W, FRAME_Y + FRAME_H
    radius = 28
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((x1 - 4, y1 + 10, x2 + 4, y2 + 18), radius=radius + 4, fill=(0, 0, 0, 170))
    shadow = shadow.filter(ImageFilter.GaussianBlur(22))
    bg = Image.alpha_composite(bg, shadow)

    mask_hi = Image.new("L", (W * 2, H * 2), 255)
    ImageDraw.Draw(mask_hi).rounded_rectangle((x1 * 2, y1 * 2, x2 * 2, y2 * 2), radius=radius * 2, fill=0)
    mask = mask_hi.resize((W, H), Image.Resampling.LANCZOS)
    r, g, b, a = bg.split()
    new_a = Image.composite(a, Image.new("L", (W, H), 0), mask)
    overlay = Image.merge("RGBA", (r, g, b, new_a))

    draw = ImageDraw.Draw(overlay)
    draw.rounded_rectangle((x1, y1, x2, y2), radius=radius, outline=theme["border_glow"], width=4)
    f_series = load_font(fonts, True, 96)
    draw.text((W // 2, 260), series_title, font=f_series, fill=(255, 255, 255, 255), anchor="mm", stroke_width=10, stroke_fill=(10, 12, 20, 255))
    f_t = load_font(fonts, True, 66)
    if len(title_lines) >= 1 and title_lines[0]:
        draw.text((W // 2, 1365), title_lines[0], font=f_t, fill=(*theme["line1_color"], 255), anchor="mm", stroke_width=9, stroke_fill=(10, 12, 20, 255))
    if len(title_lines) >= 2 and title_lines[1]:
        draw.text((W // 2, 1465), title_lines[1], font=f_t, fill=(*theme["line2_color"], 255), anchor="mm", stroke_width=9, stroke_fill=(10, 12, 20, 255))
    if disclaimer:
        draw.text((W // 2, 1575), disclaimer, font=load_font(fonts, False, 24), fill=(203, 213, 225, 190), anchor="mm")
    return overlay


def build_subtitle_png(text: str, fonts, layout: str) -> Image.Image:
    """Render a transparent 1080x1920 PNG with crisp stroked synced subtitle inside Douyin safe area."""
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    max_w = 840
    # Auto-fit font size so we never silently truncate a single Chinese character
    size_candidates = (48, 44, 40, 36) if layout == "fullscreen" else (46, 42, 38, 34)
    chosen_font = load_font(fonts, True, size_candidates[-1])
    lines: list[str] = []
    for sz in size_candidates:
        f_try = load_font(fonts, True, sz)
        wrapped = wrap_text(draw, text, f_try, max_w)
        if len(wrapped) <= 2:
            chosen_font = f_try
            lines = wrapped
            break
    if not lines:
        chosen_font = load_font(fonts, True, size_candidates[-1])
        lines = wrap_text(draw, text, chosen_font, max_w)[:3]

    line_step = int(chosen_font.size * 1.38)
    center_y = 1518 if layout == "fullscreen" else 1135
    start_y = center_y - int(((len(lines) - 1) * line_step) / 2)

    for ln in lines:
        draw.text(
            (W // 2, start_y),
            ln,
            font=chosen_font,
            fill=(255, 255, 255, 255),
            anchor="mm",
            stroke_width=8,
            stroke_fill=(8, 10, 16, 255),
        )
        start_y += line_step
    return canvas


def extract_video_first_frame(mp4: Path, dest_png: Path) -> Image.Image:
    run(["ffmpeg", "-y", "-ss", "0.2", "-i", str(mp4), "-vframes", "1", str(dest_png)])
    return Image.open(dest_png).convert("RGB")


def motion_zoompan_expr(motion: str, n_frames: int, out_w: int, out_h: int) -> str:
    """Build smooth subpixel zoompan filter for diverse dynamic shots."""
    n = max(2, n_frames)
    if motion == "zoom_out":
        return f"zoompan=z='1.09-0.09*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={out_w}x{out_h}:fps={FPS}"
    if motion == "pan_right":
        return f"zoompan=z='1.10':x='(iw-iw/zoom)*on/{n}':y='ih/2-(ih/zoom/2)':d={n}:s={out_w}x{out_h}:fps={FPS}"
    if motion == "pan_left":
        return f"zoompan=z='1.10':x='(iw-iw/zoom)*(1-on/{n})':y='ih/2-(ih/zoom/2)':d={n}:s={out_w}x{out_h}:fps={FPS}"
    if motion == "pan_up":
        return f"zoompan=z='1.09':x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*(1-on/{n})':d={n}:s={out_w}x{out_h}:fps={FPS}"
    if motion == "pan_down":
        return f"zoompan=z='1.09':x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*on/{n}':d={n}:s={out_w}x{out_h}:fps={FPS}"
    # Default smooth push-in
    return f"zoompan=z='1.00+0.09*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={out_w}x{out_h}:fps={FPS}"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="端到端自动合成「今天要体验的人生副本是……」9:16 竖屏成片（默认全屏沉浸、开场标题自动淡出、高频切镜转场、三层电影音轨混音）。"
    )
    parser.add_argument("--episode", required=True, help="剧集 JSON 路径")
    parser.add_argument("--out-dir", default="output/life_video", help="输出目录")
    parser.add_argument("--layout", default="", choices=["", "fullscreen", "three_band"], help="覆盖布局模式（默认 fullscreen 全屏沉浸）")
    parser.add_argument("--preset", default="veryfast", choices=["ultrafast", "veryfast", "fast", "medium"])
    parser.add_argument("--bgm-file", default="", help="可选：自定义无版权背景音乐路径")
    parser.add_argument("--no-bgm", action="store_true", help="不添加背景音乐")
    parser.add_argument("--bgm-db", type=float, default=-12.5, help="背景音乐相对人声的基础增益（配合自动闪避，默认 -12.5 dB）")
    parser.add_argument("--xfade", type=float, default=0.35, help="镜头间电影感交叉淡化转场时长（秒，默认 0.35）")
    parser.add_argument("--resume", action="store_true", help="复用已有分句配音与完整分镜缓存以快速续跑")
    args = parser.parse_args()

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise FileNotFoundError("需要安装 ffmpeg 与 ffprobe。")

    ep_path = Path(args.episode).resolve()
    ep = json.loads(ep_path.read_text(encoding="utf-8"))
    scenes = ep.get("scenes") or []
    if not scenes:
        raise ValueError("episode.json 中缺少 scenes。")

    layout = args.layout or ep.get("layout", "fullscreen")
    title_overlay_sec = float(ep.get("title_overlay_seconds", 3.6))
    xf = max(0.0, float(ep.get("transition_seconds", args.xfade)))

    theme_name = ep.get("theme", "cool_night")
    theme = THEMES.get(theme_name, THEMES["cool_night"])
    voice_cfg = ep.get("voice") or {}
    voice_name = voice_cfg.get("name", "zh-CN-YunxiNeural")
    default_rate = voice_cfg.get("rate", "+6%")
    default_pitch = voice_cfg.get("pitch", "+0Hz")
    line_pause = float(voice_cfg.get("line_pause", 0.20))
    scene_pause = float(voice_cfg.get("scene_pause", 0.28))

    series_title = ep.get("series_title", "人生副本")
    title_lines = ep.get("episode_title_lines") or ["今天体验的人生副本"]
    disclaimer = ep.get("disclaimer", "")

    out_dir = Path(args.out_dir).resolve()
    work_dir = out_dir / "_work"
    audio_dir = work_dir / "audio"
    out_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)

    fonts = find_cjk_fonts()

    # Step 1: Per-line TTS / audio + exact timing + SRT
    print("1/5 生成情绪化分句配音并测量精确时长...")
    line_pause_wav = audio_dir / "pause_line.wav"
    scene_pause_wav = audio_dir / "pause_scene.wav"
    make_silence_wav(line_pause, line_pause_wav)
    make_silence_wav(scene_pause, scene_pause_wav)

    all_wav_segments: list[Path] = []
    srt_entries: list[tuple[float, float, str]] = []
    scene_timings: list[dict] = []
    global_t = 0.0

    for s_idx, sc in enumerate(scenes):
        raw_lines = sc.get("lines") or []
        if not raw_lines:
            raise ValueError(f"分镜 {s_idx + 1} 缺少 lines 台词。")
        sc_rate = sc.get("voice_rate", default_rate)
        sc_pitch = sc.get("voice_pitch", default_pitch)
        sc_start = global_t
        sub_slices: list[dict] = []

        for l_idx, entry in enumerate(raw_lines):
            if isinstance(entry, dict):
                text = (entry.get("text") or "").strip()
                custom_audio = (entry.get("audio") or "").strip()
            else:
                text = str(entry).strip()
                custom_audio = ""

            wav_path = audio_dir / f"s{s_idx:02d}_l{l_idx:02d}.wav"
            reuse_wav = args.resume and wav_path.is_file() and wav_path.stat().st_size > 1000
            if not reuse_wav:
                if custom_audio:
                    src_a = Path(custom_audio)
                    if not src_a.is_absolute() and not src_a.is_file():
                        src_a = ep_path.parent / src_a
                    if not src_a.is_file():
                        raise FileNotFoundError(f"自定义音频不存在：{custom_audio}")
                    normalize_to_wav(src_a, wav_path)
                else:
                    mp3_path = audio_dir / f"s{s_idx:02d}_l{l_idx:02d}.mp3"
                    asyncio.run(synth_edge_tts(text, voice_name, sc_rate, sc_pitch, mp3_path))
                    normalize_to_wav(mp3_path, wav_path)

            dur = probe_duration(wav_path)
            all_wav_segments.append(wav_path)
            sub_start_local = global_t - sc_start
            sub_end_local = sub_start_local + dur
            sub_slices.append({"text": text, "start": sub_start_local, "end": sub_end_local})
            srt_entries.append((global_t, global_t + dur, text))
            global_t += dur

            if l_idx < len(raw_lines) - 1:
                all_wav_segments.append(line_pause_wav)
                global_t += line_pause
            else:
                all_wav_segments.append(scene_pause_wav)
                global_t += scene_pause

        scene_timings.append({
            "scene": sc,
            "start": sc_start,
            "duration": global_t - sc_start,
            "subtitles": sub_slices,
        })

    concat_txt = audio_dir / "concat.txt"
    concat_txt.write_text("\n".join(f"file '{p.as_posix()}'" for p in all_wav_segments) + "\n", encoding="utf-8")
    narration_wav = work_dir / "narration.wav"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c:a", "pcm_s16le", str(narration_wav)])
    total_audio_dur = probe_duration(narration_wav)

    srt_path = out_dir / "subtitles.srt"
    srt_path.write_text(
        "\n".join(f"{i}\n{fmt_srt_time(st)} --> {fmt_srt_time(et)}\n{txt}\n" for i, (st, et, txt) in enumerate(srt_entries, 1)),
        encoding="utf-8",
    )

    # Step 2: 3-Layer Cinematic Audio Mix (Narration + Sidechain-Ducked BGM + Scene Ambience & SFX)
    print("2/5 合成电影感背景音乐、场景环境音与剧情音效并混音...")
    # 2a. Build ambience track aligned to scenes
    ambience_full = work_dir / "ambience_full.wav"
    if not (args.resume and ambience_full.is_file() and abs(probe_duration(ambience_full) - total_audio_dur) < 0.5):
        amb_segs: list[Path] = []
        for s_idx, info in enumerate(scene_timings):
            amb_kind = (info["scene"].get("ambience") or "").strip()
            amb_wav = audio_dir / f"amb_{s_idx:02d}.wav"
            if amb_kind and Path(amb_kind).is_file():
                run(["ffmpeg", "-y", "-stream_loop", "-1", "-i", amb_kind, "-t", f"{info['duration']:.3f}", "-ar", str(SYNTH_SR), "-ac", "2", "-c:a", "pcm_s16le", str(amb_wav)])
            elif amb_kind:
                synth_ambience_segment(amb_kind, info["duration"], amb_wav, seed=1000 + s_idx)
            else:
                make_silence_wav(info["duration"], amb_wav, sr=SYNTH_SR)
            amb_segs.append(amb_wav)

        amb_concat = audio_dir / "amb_concat.txt"
        amb_concat.write_text("\n".join(f"file '{p.as_posix()}'" for p in amb_segs) + "\n", encoding="utf-8")
        run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(amb_concat), "-c:a", "pcm_s16le", str(ambience_full)])

    # 2b. Collect per-scene SFX cues
    sfx_cues: list[tuple[Path, int]] = []
    for s_idx, info in enumerate(scene_timings):
        sfx_spec = (info["scene"].get("sfx") or "").strip()
        if not sfx_spec:
            continue
        sfx_delay_ms = max(0, int(round((info["start"] + float(info["scene"].get("sfx_offset", 0.12))) * 1000)))
        cand = Path(sfx_spec)
        if not cand.is_absolute() and not cand.is_file():
            cand = ep_path.parent / cand
        sfx_wav = audio_dir / f"sfx_{s_idx:02d}.wav"
        if not (args.resume and sfx_wav.is_file() and sfx_wav.stat().st_size > 1000):
            if cand.is_file():
                normalize_to_wav(cand, sfx_wav)
            else:
                synth_sfx(sfx_spec, sfx_wav)
        sfx_cues.append((sfx_wav, sfx_delay_ms))

    # 2c. Mix Narration + BGM (sidechain ducked) + Ambience + SFX (zero-drift broadcast voice chain)
    final_audio = work_dir / "mixed_audio.m4a"
    audio_inputs = ["-i", str(narration_wav), "-i", str(ambience_full)]
    fc_a: list[str] = [
        f"[0:a]aresample={SR},highpass=f=75,acompressor=threshold=-22dB:ratio=2.8:attack=15:release=180:makeup=3.2,"
        f"volume=1.55,alimiter=limit=0.92,asplit=2[voice_main][voice_sc]",
        f"[1:a]aresample={SR},volume=0.26[amb_bed]",
    ]
    mix_labels = ["[voice_main]", "[amb_bed]"]
    next_in = 2

    if not args.no_bgm:
        if args.bgm_file:
            bgm_src = Path(args.bgm_file).resolve()
            if not bgm_src.is_file():
                raise FileNotFoundError(f"自定义 BGM 不存在：{bgm_src}")
        else:
            bgm_src = work_dir / "cinema_bgm.wav"
            if not (args.resume and bgm_src.is_file() and probe_duration(bgm_src) >= total_audio_dur):
                generate_cinematic_bgm(total_audio_dur + 0.6, theme.get("bgm_mood", "cinematic_night"), bgm_src)

        audio_inputs += ["-stream_loop", "-1", "-i", str(bgm_src)]
        vol_bgm = 10.0 ** (args.bgm_db / 20.0)
        fc_a.append(
            f"[{next_in}:a]aresample={SR},atrim=0:{total_audio_dur:.3f},volume={vol_bgm:.4f},"
            f"afade=t=in:st=0:d=1.2,afade=t=out:st={max(0.0, total_audio_dur - 2.2):.3f}:d=2.2[bgm_raw]"
        )
        # Real-time sidechain ducking: music dips smoothly while narrator speaks and rises in pauses!
        fc_a.append(
            "[bgm_raw][voice_sc]sidechaincompress=threshold=0.03:ratio=4.5:attack=120:release=450:makeup=1[bgm_ducked]"
        )
        mix_labels.append("[bgm_ducked]")
        next_in += 1

    for k, (sfx_wav, delay_ms) in enumerate(sfx_cues):
        audio_inputs += ["-i", str(sfx_wav)]
        fc_a.append(f"[{next_in}:a]aresample={SR},adelay={delay_ms}|{delay_ms},volume=0.45[sfx{k}]")
        mix_labels.append(f"[sfx{k}]")
        next_in += 1

    fc_a.append(
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=2:normalize=0,"
        f"alimiter=limit=0.95[aout]"
    )
    run([
        "ffmpeg", "-y", *audio_inputs,
        "-filter_complex", ";".join(fc_a),
        "-map", "[aout]",
        "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
        str(final_audio),
    ])

    # Step 3: Render each scene with full-bleed motion + intro-only fading title + synced subtitles
    print(f"3/5 渲染 {len(scene_timings)} 个高频分镜（模式：{layout}）与同步字幕...")
    motion_cycle = ["zoom_in", "pan_right", "zoom_out", "pan_left", "pan_up", "zoom_in"]
    fs_scrim_path = work_dir / "fs_scrim.png"
    intro_title_path = work_dir / "intro_title.png"
    if layout == "fullscreen":
        build_fullscreen_scrim(disclaimer, fonts).save(fs_scrim_path)
        build_intro_title_overlay(series_title, title_lines, theme, fonts).save(intro_title_path)

    scene_clips: list[Path] = []
    clip_durs: list[float] = []
    preview_frames: list[Image.Image] = []

    for s_idx, info in enumerate(scene_timings):
        sc = info["scene"]
        # Extend each non-final clip by xf so xfade transitions keep exact total audio alignment!
        extra_tail = xf if (s_idx < len(scene_timings) - 1 and xf > 0.0) else 0.0
        clip_dur = info["duration"] + extra_tail
        subs = info["subtitles"]
        media_raw = (sc.get("media") or "").strip()

        media_path: Path | None = None
        if media_raw:
            cand = Path(media_raw)
            if not cand.is_absolute() and not cand.is_file():
                cand = ep_path.parent / cand
            if not cand.is_file():
                raise FileNotFoundError(f"分镜 {s_idx + 1} 指定的素材不存在：{media_raw}")
            media_path = cand

        is_video = media_path is not None and media_path.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm"}
        full_v = layout == "fullscreen"
        src_tw, src_th = (1188, 2112) if full_v else (1600, 900)

        if media_path is None:
            src_img = make_storyboard_placeholder(sc, s_idx + 1, len(scene_timings), theme, fonts, full_vertical=full_v)
            src_img_path = work_dir / f"src_{s_idx:02d}.png"
            src_img.save(src_img_path, quality=95)
        elif is_video:
            first_png = work_dir / f"vframe_{s_idx:02d}.png"
            src_img = extract_video_first_frame(media_path, first_png)
            src_img_path = first_png
        else:
            src_img = fit_crop(Image.open(media_path), src_tw, src_th)
            src_img_path = work_dir / f"src_{s_idx:02d}.png"
            src_img.save(src_img_path, quality=95)

        # Render subtitle overlays for lines in this scene
        sub_pngs: list[tuple[Path, float, float]] = []
        for l_idx, sl in enumerate(subs):
            sp = work_dir / f"sub_{s_idx:02d}_{l_idx:02d}.png"
            build_subtitle_png(sl["text"], fonts, layout).save(sp)
            sub_pngs.append((sp, sl["start"], sl["end"]))

        clip_mp4 = work_dir / f"scene_{s_idx:02d}.mp4"
        n_frames = max(2, int(round(clip_dur * FPS)))
        motion = sc.get("motion") or motion_cycle[s_idx % len(motion_cycle)]
        reuse_clip = False
        if args.resume and clip_mp4.is_file() and clip_mp4.stat().st_size > 10000:
            try:
                if abs(probe_duration(clip_mp4) - clip_dur) < 0.15:
                    reuse_clip = True
            except Exception:
                reuse_clip = False

        if layout == "fullscreen":
            # Cover from Scene 0 with crisp intro title overlay
            if s_idx == 0:
                cov = fit_crop(src_img, W, H).convert("RGBA")
                cov = Image.alpha_composite(cov, Image.open(fs_scrim_path))
                cov = Image.alpha_composite(cov, Image.open(intro_title_path))
                cov.convert("RGB").save(out_dir / "cover.png", quality=95)

            # Build preview thumbnail
            prev = fit_crop(src_img, W, H).convert("RGBA")
            prev = Image.alpha_composite(prev, Image.open(fs_scrim_path))
            if s_idx == 0:
                prev = Image.alpha_composite(prev, Image.open(intro_title_path))
            if sub_pngs:
                prev = Image.alpha_composite(prev, Image.open(sub_pngs[0][0]))
            preview_frames.append(prev.convert("RGB").resize((270, 480), Image.Resampling.LANCZOS))

            if reuse_clip:
                scene_clips.append(clip_mp4)
                clip_durs.append(probe_duration(clip_mp4))
                continue

            ff_inputs: list[str] = []
            fc: list[str] = []
            if is_video and media_path is not None:
                v_dur = probe_duration(media_path)
                ff_inputs += ["-i", str(media_path)]
                pad_ext = max(0.0, clip_dur - v_dur + 0.5)
                tpad = f",tpad=stop_mode=clone:stop_duration={pad_ext:.3f}" if pad_ext > 0.05 else ""
                fc.append(f"[0:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}{tpad},trim=0:{clip_dur:.3f},setpts=PTS-STARTPTS[v0]")
            else:
                ff_inputs += ["-i", str(src_img_path)]
                fc.append(f"[0:v]{motion_zoompan_expr(motion, n_frames, W, H)}[v0]")

            ff_inputs += ["-framerate", str(FPS), "-loop", "1", "-i", str(fs_scrim_path)]
            fc.append("[v0][1:v]overlay=0:0:shortest=1[v1]")
            prev_lbl = "[v1]"
            in_cursor = 2

            # Intro-only title on Scene 0 with smooth fade-out!
            if s_idx == 0 and title_overlay_sec > 0.2:
                fade_d = min(0.75, title_overlay_sec * 0.25)
                fade_st = max(0.2, title_overlay_sec - fade_d)
                ff_inputs += ["-framerate", str(FPS), "-loop", "1", "-i", str(intro_title_path)]
                fc.append(
                    f"[{in_cursor}:v]format=rgba,fade=t=in:st=0:d=0.35:alpha=1,"
                    f"fade=t=out:st={fade_st:.2f}:d={fade_d:.2f}:alpha=1[ititle]"
                )
                fc.append(f"{prev_lbl}[ititle]overlay=0:0:enable='lte(t,{title_overlay_sec + 0.05:.2f})':shortest=1[v_title]")
                prev_lbl = "[v_title]"
                in_cursor += 1

            for k, (sp, st, et) in enumerate(sub_pngs):
                ff_inputs += ["-framerate", str(FPS), "-loop", "1", "-i", str(sp)]
                nxt = f"[sub{k}]"
                fc.append(f"{prev_lbl}[{in_cursor}:v]overlay=0:0:enable='between(t,{st:.3f},{et:.3f})':shortest=1{nxt}")
                prev_lbl = nxt
                in_cursor += 1

            fc.append(f"{prev_lbl}format=yuv420p[out]")
            run([
                "ffmpeg", "-y", *ff_inputs,
                "-filter_complex", ";".join(fc),
                "-map", "[out]",
                "-t", f"{clip_dur:.3f}",
                "-r", str(FPS),
                "-c:v", "libx264", "-preset", args.preset, "-crf", "19", "-pix_fmt", "yuv420p",
                str(clip_mp4),
            ])
        else:
            # Legacy three_band layout
            overlay_im = build_three_band_overlay(src_img, series_title, title_lines, disclaimer, theme, fonts)
            overlay_path = work_dir / f"overlay_{s_idx:02d}.png"
            overlay_im.save(overlay_path)
            if s_idx == 0:
                cov_bg = Image.new("RGBA", (W, H), (8, 10, 18, 255))
                cov_bg.paste(fit_crop(src_img, FRAME_W, FRAME_H).convert("RGBA"), (FRAME_X, FRAME_Y))
                Image.alpha_composite(cov_bg, overlay_im).convert("RGB").save(out_dir / "cover.png", quality=95)

            prev = Image.new("RGBA", (W, H), (8, 10, 18, 255))
            prev.paste(fit_crop(src_img, FRAME_W, FRAME_H).convert("RGBA"), (FRAME_X, FRAME_Y))
            prev = Image.alpha_composite(prev, overlay_im)
            if sub_pngs:
                prev = Image.alpha_composite(prev, Image.open(sub_pngs[0][0]))
            preview_frames.append(prev.convert("RGB").resize((270, 480), Image.Resampling.LANCZOS))

            if reuse_clip:
                scene_clips.append(clip_mp4)
                clip_durs.append(probe_duration(clip_mp4))
                continue

            ff_inputs = []
            fc = [f"color=c=#080a12:s={W}x{H}:r={FPS}:d={clip_dur:.3f}[base]"]
            if is_video and media_path is not None:
                v_dur = probe_duration(media_path)
                ff_inputs += ["-i", str(media_path)]
                pad_ext = max(0.0, clip_dur - v_dur + 0.5)
                tpad = f",tpad=stop_mode=clone:stop_duration={pad_ext:.3f}" if pad_ext > 0.05 else ""
                fc.append(f"[0:v]fps={FPS},scale={FRAME_W}:{FRAME_H}:force_original_aspect_ratio=increase,crop={FRAME_W}:{FRAME_H}{tpad},trim=0:{clip_dur:.3f},setpts=PTS-STARTPTS[win]")
            else:
                ff_inputs += ["-i", str(src_img_path)]
                fc.append(f"[0:v]{motion_zoompan_expr(motion, n_frames, FRAME_W, FRAME_H)}[win]")
            ff_inputs += ["-framerate", str(FPS), "-loop", "1", "-i", str(overlay_path)]
            fc.append(f"[base][win]overlay=x={FRAME_X}:y={FRAME_Y}:shortest=1[c0]")
            fc.append("[c0][1:v]overlay=0:0:shortest=1[c1]")
            prev_lbl = "[c1]"
            for k, (sp, st, et) in enumerate(sub_pngs):
                ff_inputs += ["-framerate", str(FPS), "-loop", "1", "-i", str(sp)]
                nxt = f"[sub{k}]"
                fc.append(f"{prev_lbl}[{2 + k}:v]overlay=0:0:enable='between(t,{st:.3f},{et:.3f})':shortest=1{nxt}")
                prev_lbl = nxt
            fc.append(f"{prev_lbl}format=yuv420p[out]")
            run([
                "ffmpeg", "-y", *ff_inputs,
                "-filter_complex", ";".join(fc),
                "-map", "[out]",
                "-t", f"{clip_dur:.3f}",
                "-r", str(FPS),
                "-c:v", "libx264", "-preset", args.preset, "-crf", "19", "-pix_fmt", "yuv420p",
                str(clip_mp4),
            ])

        scene_clips.append(clip_mp4)
        clip_durs.append(probe_duration(clip_mp4))

    # Step 4: Smooth xfade film dissolve stitching + mux 3-layer mixed audio
    print("4/5 电影感平滑转场拼接与音画封装...")
    final_mp4 = out_dir / "final.mp4"
    if len(scene_clips) == 1 or xf <= 0.0:
        v_concat = work_dir / "v_concat.txt"
        v_concat.write_text("\n".join(f"file '{p.as_posix()}'" for p in scene_clips) + "\n", encoding="utf-8")
        run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(v_concat),
            "-i", str(final_audio), "-c:v", "copy", "-c:a", "copy", "-movflags", "+faststart", "-shortest", str(final_mp4),
        ])
    else:
        inputs: list[str] = []
        fc_x: list[str] = []
        for idx, c in enumerate(scene_clips):
            inputs += ["-i", str(c)]
            fc_x.append(f"[{idx}:v]fps={FPS},settb=AVTB,setpts=PTS-STARTPTS,format=yuv420p[nv{idx}]")
        inputs += ["-i", str(final_audio)]
        cur_total = clip_durs[0]
        prev_v = "[nv0]"
        for i in range(1, len(scene_clips)):
            xf_i = min(xf, max(0.05, min(cur_total, clip_durs[i]) * 0.4))
            offset = max(0.0, cur_total - xf_i)
            out_v = f"[xv{i}]" if i < len(scene_clips) - 1 else "[vout]"
            fc_x.append(f"{prev_v}[nv{i}]xfade=transition=fade:duration={xf_i:.3f}:offset={offset:.3f}{out_v}")
            prev_v = out_v
            cur_total = offset + clip_durs[i]
        run([
            "ffmpeg", "-y", *inputs,
            "-filter_complex", ";".join(fc_x),
            "-map", "[vout]",
            "-map", f"{len(scene_clips)}:a",
            "-c:v", "libx264", "-preset", args.preset, "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart", "-shortest",
            str(final_mp4),
        ])

    # Step 5: Export multi-shot contact sheet
    print("5/5 生成全片多镜头预览图...")
    cols = 4 if len(preview_frames) >= 8 else min(3, len(preview_frames))
    rows = math.ceil(len(preview_frames) / cols)
    tw, th = preview_frames[0].size
    grid = Image.new("RGB", (tw * cols + 10 * (cols + 1), th * rows + 10 * (rows + 1)), (15, 23, 42))
    for i, img in enumerate(preview_frames):
        r, c = divmod(i, cols)
        grid.paste(img, (10 + c * (tw + 10), 10 + r * (th + 10)))
    grid_path = out_dir / "preview_grid.png"
    grid.save(grid_path, quality=92)

    size_mb = final_mp4.stat().st_size / (1024 * 1024)
    final_dur = probe_duration(final_mp4)
    print("成片生成完成（v2.0）：")
    print(f"  - 成片视频：{final_mp4}（{size_mb:.2f} MB，时长 {final_dur:.2f} 秒，共 {len(scene_clips)} 个镜头）")
    print(f"  - 自定义封面：{out_dir / 'cover.png'}")
    print(f"  - 同步字幕：{srt_path}")
    print(f"  - 多镜头预览：{grid_path}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        sys.exit(1)
