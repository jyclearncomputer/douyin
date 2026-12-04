#!/usr/bin/env python3
"""End-to-end 9:16 vertical video builder for 「今天要体验的人生副本是……」episodes.

Features:
- Per-line Chinese TTS via edge-tts (or custom per-line audio files) with exact duration measurement
- Automatic voice-synced .srt export + crisp stroked burned-in subtitles (no drift)
- Authentic 3-band 1080x1920 vertical layout (blurred backdrop, top series title, centered 16:9 frame,
  synced subtitles, yellow/red bold stroked episode title, Douyin safe-zone compliant)
- Mixed 16:9 static image (smooth Ken Burns motion) + 16:9 I2V .mp4 support
- Automatic clean storyboard preview frames when media files are not yet generated
- Ambient piano/pad BGM (or custom --bgm-file) ducked smoothly underneath voiceover
"""

from __future__ import annotations

import argparse
import asyncio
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
FRAME_W, FRAME_H = 1040, 585  # Exact 16:9 centered frame inside 1080x1920
FRAME_X = (W - FRAME_W) // 2
FRAME_Y = 408

THEMES = {
    "warm_cinema": {
        "fallback_top": (18, 24, 38),
        "fallback_bot": (34, 24, 20),
        "accent": (251, 191, 36),
        "line1_color": (253, 224, 71),
        "line2_color": (239, 68, 68),
        "border_glow": (251, 191, 36, 180),
    },
    "dark_comic": {
        "fallback_top": (20, 14, 24),
        "fallback_bot": (34, 14, 26),
        "accent": (244, 63, 94),
        "line1_color": (255, 255, 255),
        "line2_color": (251, 113, 133),
        "border_glow": (244, 63, 94, 210),
    },
    "cool_night": {
        "fallback_top": (10, 18, 34),
        "fallback_bot": (16, 28, 48),
        "accent": (56, 189, 248),
        "line1_color": (253, 224, 71),
        "line2_color": (56, 189, 248),
        "border_glow": (56, 189, 248, 190),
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


def make_silence_wav(duration: float, dest_wav: Path) -> None:
    run([
        "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
        "-t", f"{duration:.3f}", "-c:a", "pcm_s16le", str(dest_wav),
    ])


def normalize_to_wav(src: Path, dest_wav: Path) -> None:
    run([
        "ffmpeg", "-y", "-i", str(src),
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(dest_wav),
    ])


def fmt_srt_time(sec: float) -> str:
    ms_total = max(0, int(round(sec * 1000)))
    h, rem = divmod(ms_total, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def make_storyboard_placeholder(scene: dict, idx: int, total: int, theme: dict, fonts) -> Image.Image:
    """Create a clean 16:9 (1600x900) atmospheric storyboard frame when final AI art isn't attached yet."""
    pw, ph = 1600, 900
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
    ImageDraw.Draw(glow).ellipse((240, 120, 1360, 780), fill=(*accent, 52))
    glow = glow.filter(ImageFilter.GaussianBlur(130))
    im = Image.alpha_composite(im, glow)

    draw = ImageDraw.Draw(im)
    # Subtle cinematic letterbox framing guides
    draw.rectangle((44, 44, pw - 44, ph - 44), outline=(255, 255, 255, 45), width=2)

    sid = scene.get("id", f"S{idx:02d}")
    f_tag = load_font(fonts, True, 36)
    tag_text = f"{sid} / {total:02d}  ·  {scene.get('stage', '分镜样片')}"
    tw = int(draw.textlength(tag_text, font=f_tag)) + 56
    draw.rounded_rectangle((84, 82, 84 + tw, 148), radius=33, fill=(*accent, 235))
    draw.text((84 + tw // 2, 115), tag_text, font=f_tag, fill=(14, 18, 28, 255), anchor="mm")

    if scene.get("i2v_recommended"):
        f_i2v = load_font(fonts, True, 30)
        badge = "建议 5s 图生视频"
        bw = int(draw.textlength(badge, font=f_i2v)) + 44
        draw.rounded_rectangle((pw - 84 - bw, 88, pw - 84, 144), radius=28, fill=(220, 38, 38, 220))
        draw.text((pw - 84 - bw // 2, 116), badge, font=f_i2v, fill=(255, 255, 255, 255), anchor="mm")

    f_desc = load_font(fonts, True, 52)
    desc = scene.get("visual_desc") or "请将 16:9 AI 插画或图生视频路径填入 episode.json 的 media 字段"
    lines = wrap_text(draw, desc, f_desc, pw - 200)[:5]
    start_y = ph // 2 - (len(lines) * 76) // 2 + 20
    for ln in lines:
        draw.text((pw // 2, start_y), ln, font=f_desc, fill=(248, 250, 252, 255), anchor="mm")
        start_y += 76

    f_hint = load_font(fonts, False, 30)
    hint = f"景别：{scene.get('shot_type', 'Medium shot')}  ｜  情绪：{scene.get('emotion', '克制平稳')}  ｜  [样片预览：替换 media 即出正式画质]"
    draw.text((pw // 2, ph - 96), hint, font=f_hint, fill=(203, 213, 225, 220), anchor="mm")
    return im.convert("RGB")


def build_three_band_overlay(
    bg_source: Image.Image,
    series_title: str,
    title_lines: list[str],
    disclaimer: str,
    theme: dict,
    fonts,
) -> Image.Image:
    """Create a 1080x1920 RGBA three-band viral frame with transparent rounded 16:9 cutout."""
    bg = fit_crop(bg_source, W, H).filter(ImageFilter.GaussianBlur(42)).convert("RGBA")
    # Dark cinematic scrim
    scrim = Image.new("RGBA", (1, H))
    spx = scrim.load()
    for y in range(H):
        t = y / (H - 1)
        alpha = int(140 + 65 * t)
        spx[0, y] = (8, 10, 18, alpha)
    bg = Image.alpha_composite(bg, scrim.resize((W, H), Image.Resampling.NEAREST))

    # Drop shadow behind 16:9 window
    x1, y1, x2, y2 = FRAME_X, FRAME_Y, FRAME_X + FRAME_W, FRAME_Y + FRAME_H
    radius = 28
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((x1 - 4, y1 + 10, x2 + 4, y2 + 18), radius=radius + 4, fill=(0, 0, 0, 170))
    shadow = shadow.filter(ImageFilter.GaussianBlur(22))
    bg = Image.alpha_composite(bg, shadow)

    # Anti-aliased transparent cutout for the 16:9 scene window
    mask_hi = Image.new("L", (W * 2, H * 2), 255)
    ImageDraw.Draw(mask_hi).rounded_rectangle((x1 * 2, y1 * 2, x2 * 2, y2 * 2), radius=radius * 2, fill=0)
    mask = mask_hi.resize((W, H), Image.Resampling.LANCZOS)
    r, g, b, a = bg.split()
    new_a = Image.composite(a, Image.new("L", (W, H), 0), mask)
    overlay = Image.merge("RGBA", (r, g, b, new_a))

    draw = ImageDraw.Draw(overlay)
    draw.rounded_rectangle((x1, y1, x2, y2), radius=radius, outline=theme["border_glow"], width=4)

    # Top series title (bold white + heavy dark stroke, matching viral 「人生副本」 header)
    f_series = load_font(fonts, True, 96)
    draw.text(
        (W // 2, 260),
        series_title,
        font=f_series,
        fill=(255, 255, 255, 255),
        anchor="mm",
        stroke_width=10,
        stroke_fill=(10, 12, 20, 255),
    )

    # Bottom dual-color viral title lines (strictly within y=1320..1540 above Douyin UI safe zone)
    f_t1 = load_font(fonts, True, 66)
    f_t2 = load_font(fonts, True, 66)
    if len(title_lines) >= 1 and title_lines[0]:
        draw.text(
            (W // 2, 1365),
            title_lines[0],
            font=f_t1,
            fill=(*theme["line1_color"], 255),
            anchor="mm",
            stroke_width=9,
            stroke_fill=(10, 12, 20, 255),
        )
    if len(title_lines) >= 2 and title_lines[1]:
        draw.text(
            (W // 2, 1465),
            title_lines[1],
            font=f_t2,
            fill=(*theme["line2_color"], 255),
            anchor="mm",
            stroke_width=9,
            stroke_fill=(10, 12, 20, 255),
        )

    if disclaimer:
        f_dis = load_font(fonts, False, 24)
        draw.text((W // 2, 1575), disclaimer, font=f_dis, fill=(203, 213, 225, 190), anchor="mm")

    return overlay


def build_subtitle_png(text: str, fonts) -> Image.Image:
    """Render a transparent 1080x1920 PNG containing crisp stroked synced subtitle centered at y=1145."""
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    f_sub = load_font(fonts, True, 46)
    lines = wrap_text(draw, text, f_sub, 860)[:2]
    start_y = 1130 if len(lines) == 1 else 1105
    for ln in lines:
        draw.text(
            (W // 2, start_y),
            ln,
            font=f_sub,
            fill=(255, 255, 255, 255),
            anchor="mm",
            stroke_width=7,
            stroke_fill=(8, 10, 16, 255),
        )
        start_y += 66
    return canvas


def generate_story_bgm(duration_sec: float, out_wav: Path) -> None:
    """Synthesize a soft melancholic piano-pad ambient bed (48kHz stereo, copyright-free)."""
    sr = 48000
    n_samples = int(duration_sec * sr)
    # Emotional Am9 -> Fmaj7 -> Cmaj9 -> Em7 progression
    chords = [
        [110.00, 164.81, 220.00, 261.63, 329.63],
        [87.31, 130.81, 174.61, 220.00, 261.63],
        [130.81, 196.00, 246.94, 293.66, 329.63],
        [82.41, 123.47, 164.81, 196.00, 246.94],
    ]
    melody = [440.0, 523.25, 493.88, 392.0, 329.63, 392.0, 440.0, 329.63]
    chord_dur = 3.2
    note_dur = 1.6

    frames = bytearray()
    for i in range(n_samples):
        t = i / sr
        c_idx = int(t / chord_dur) % len(chords)
        c_loc = t % chord_dur
        c_env = math.sin(math.pi * min(1.0, c_loc / chord_dur)) ** 0.5
        pl = pr = 0.0
        for j, f in enumerate(chords[c_idx]):
            w = 0.14 if j == 0 else 0.08
            pl += w * math.sin(2.0 * math.pi * f * t)
            pr += w * math.sin(2.0 * math.pi * (f * 1.002) * t)
        pl *= c_env
        pr *= c_env

        n_idx = int(t / note_dur) % len(melody)
        n_loc = t % note_dur
        piano_env = math.exp(-n_loc * 2.8) * (1.0 - math.exp(-n_loc * 70.0))
        mf = melody[n_idx]
        piano = 0.14 * piano_env * (math.sin(2.0 * math.pi * mf * t) + 0.3 * math.sin(4.0 * math.pi * mf * t))

        gain = 0.42 * min(1.0, t / 1.2) * min(1.0, max(0.0, (duration_sec - t) / 2.2))
        left = max(-0.95, min(0.95, (pl + piano * 0.6) * gain))
        right = max(-0.95, min(0.95, (pr + piano * 0.4) * gain))
        frames.extend(struct.pack("<hh", int(left * 32767), int(right * 32767)))

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))


def extract_video_first_frame(mp4: Path, dest_png: Path) -> Image.Image:
    run(["ffmpeg", "-y", "-ss", "0.2", "-i", str(mp4), "-vframes", "1", str(dest_png)])
    return Image.open(dest_png).convert("RGB")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="端到端自动合成「今天要体验的人生副本是……」9:16 三段式竖屏成片（配音+字幕+运镜+混音）。"
    )
    parser.add_argument("--episode", required=True, help="剧集 JSON 路径（参考 episode.example.json）")
    parser.add_argument("--out-dir", default="output/life_video", help="输出目录")
    parser.add_argument("--preset", default="fast", choices=["ultrafast", "veryfast", "fast", "medium"])
    parser.add_argument("--bgm-file", default="", help="可选：自定义无版权背景音乐路径")
    parser.add_argument("--no-bgm", action="store_true", help="不添加背景音乐（仅保留清晰旁白人声）")
    parser.add_argument("--bgm-db", type=float, default=-20.0, help="背景音乐相对人声的压低分贝（默认 -20 dB）")
    args = parser.parse_args()

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise FileNotFoundError("需要安装 ffmpeg 与 ffprobe。")

    ep_path = Path(args.episode).resolve()
    ep = json.loads(ep_path.read_text(encoding="utf-8"))
    scenes = ep.get("scenes") or []
    if not scenes:
        raise ValueError("episode.json 中缺少 scenes。")

    theme_name = ep.get("theme", "warm_cinema")
    theme = THEMES.get(theme_name, THEMES["warm_cinema"])
    voice_cfg = ep.get("voice") or {}
    voice_name = voice_cfg.get("name", "zh-CN-YunxiNeural")
    voice_rate = voice_cfg.get("rate", "+6%")
    voice_pitch = voice_cfg.get("pitch", "+0Hz")
    line_pause = float(voice_cfg.get("line_pause", 0.22))
    scene_pause = float(voice_cfg.get("scene_pause", 0.35))

    series_title = ep.get("series_title", "人生副本")
    title_lines = ep.get("episode_title_lines") or ["今天体验的人生副本"]
    disclaimer = ep.get("disclaimer", "")

    out_dir = Path(args.out_dir).resolve()
    work_dir = out_dir / "_work"
    audio_dir = work_dir / "audio"
    out_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)

    fonts = find_cjk_fonts()

    # Step 1: Synthesize / load per-line voiceover & compute exact timings
    print("1/5 生成逐句配音并测量精确时长...")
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
            if custom_audio:
                src_a = Path(custom_audio)
                if not src_a.is_absolute() and not src_a.is_file():
                    src_a = ep_path.parent / src_a
                if not src_a.is_file():
                    raise FileNotFoundError(f"自定义音频不存在：{custom_audio}")
                normalize_to_wav(src_a, wav_path)
            else:
                mp3_path = audio_dir / f"s{s_idx:02d}_l{l_idx:02d}.mp3"
                asyncio.run(synth_edge_tts(text, voice_name, voice_rate, voice_pitch, mp3_path))
                normalize_to_wav(mp3_path, wav_path)

            dur = probe_duration(wav_path)
            all_wav_segments.append(wav_path)
            sub_start_local = global_t - sc_start
            sub_end_local = sub_start_local + dur
            sub_slices.append({"text": text, "start": sub_start_local, "end": sub_end_local})
            srt_entries.append((global_t, global_t + dur, text))
            global_t += dur

            is_last_line = l_idx == len(raw_lines) - 1
            if not is_last_line:
                all_wav_segments.append(line_pause_wav)
                global_t += line_pause
            else:
                all_wav_segments.append(scene_pause_wav)
                global_t += scene_pause

        scene_timings.append({
            "scene": sc,
            "duration": global_t - sc_start,
            "subtitles": sub_slices,
        })

    # Concatenate full narration WAV
    concat_txt = audio_dir / "concat.txt"
    concat_txt.write_text(
        "\n".join(f"file '{p.as_posix()}'" for p in all_wav_segments) + "\n",
        encoding="utf-8",
    )
    narration_wav = work_dir / "narration.wav"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c:a", "pcm_s16le", str(narration_wav)])
    total_audio_dur = probe_duration(narration_wav)

    # Write SRT subtitles
    srt_lines = []
    for idx, (st, et, txt) in enumerate(srt_entries, 1):
        srt_lines.append(f"{idx}\n{fmt_srt_time(st)} --> {fmt_srt_time(et)}\n{txt}\n")
    srt_path = out_dir / "subtitles.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    # Step 2: Prepare BGM & final audio mix
    print("2/5 合成背景轻音乐并混音（人声优先）...")
    final_audio = work_dir / "mixed_audio.m4a"
    if args.no_bgm:
        run([
            "ffmpeg", "-y", "-i", str(narration_wav),
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(final_audio),
        ])
    else:
        if args.bgm_file:
            bgm_src = Path(args.bgm_file).resolve()
            if not bgm_src.is_file():
                raise FileNotFoundError(f"自定义 BGM 不存在：{bgm_src}")
        else:
            bgm_src = work_dir / "story_bgm.wav"
            generate_story_bgm(total_audio_dur + 0.5, bgm_src)

        vol_linear = 10.0 ** (args.bgm_db / 20.0)
        run([
            "ffmpeg", "-y",
            "-i", str(narration_wav),
            "-stream_loop", "-1", "-i", str(bgm_src),
            "-filter_complex",
            f"[0:a]loudnorm=I=-14:TP=-1.5:LRA=11[voice];"
            f"[1:a]atrim=0:{total_audio_dur:.3f},volume={vol_linear:.4f},afade=t=in:st=0:d=1.2,afade=t=out:st={max(0.0, total_audio_dur - 2.0):.3f}:d=2.0[bgm];"
            f"[voice][bgm]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]",
            "-map", "[aout]",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(final_audio),
        ])

    # Step 3: Render each scene clip with synced subtitles
    print("3/5 渲染各分镜三段式竖屏画面与同步字幕...")
    scene_clips: list[Path] = []
    preview_frames: list[Image.Image] = []

    for s_idx, info in enumerate(scene_timings):
        sc = info["scene"]
        dur = info["duration"]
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
        if media_path is None:
            src_img = make_storyboard_placeholder(sc, s_idx + 1, len(scene_timings), theme, fonts)
            src_img_path = work_dir / f"src_{s_idx:02d}.png"
            src_img.save(src_img_path, quality=95)
        elif is_video:
            first_png = work_dir / f"vframe_{s_idx:02d}.png"
            src_img = extract_video_first_frame(media_path, first_png)
            src_img_path = first_png
        else:
            src_img = fit_crop(Image.open(media_path), 1600, 900)
            src_img_path = work_dir / f"src_{s_idx:02d}.png"
            src_img.save(src_img_path, quality=95)

        overlay_im = build_three_band_overlay(src_img, series_title, title_lines, disclaimer, theme, fonts)
        overlay_path = work_dir / f"overlay_{s_idx:02d}.png"
        overlay_im.save(overlay_path)

        # Save cover.png from Scene 1 (with no subtitle blocking clean cover aesthetics)
        if s_idx == 0:
            cov_bg = Image.new("RGBA", (W, H), (8, 10, 18, 255))
            cov_bg.paste(fit_crop(src_img, FRAME_W, FRAME_H).convert("RGBA"), (FRAME_X, FRAME_Y))
            cov_final = Image.alpha_composite(cov_bg, overlay_im).convert("RGB")
            cov_final.save(out_dir / "cover.png", quality=95)

        # Render synced subtitle PNGs for each line in this scene
        sub_pngs: list[tuple[Path, float, float]] = []
        for l_idx, sl in enumerate(subs):
            sp = work_dir / f"sub_{s_idx:02d}_{l_idx:02d}.png"
            build_subtitle_png(sl["text"], fonts).save(sp)
            sub_pngs.append((sp, sl["start"], sl["end"]))

        # Build composite preview thumbnail (using first subtitle line)
        prev_im = Image.new("RGBA", (W, H), (8, 10, 18, 255))
        prev_im.paste(fit_crop(src_img, FRAME_W, FRAME_H).convert("RGBA"), (FRAME_X, FRAME_Y))
        prev_im = Image.alpha_composite(prev_im, overlay_im)
        if sub_pngs:
            prev_im = Image.alpha_composite(prev_im, Image.open(sub_pngs[0][0]))
        preview_frames.append(prev_im.convert("RGB").resize((360, 640), Image.Resampling.LANCZOS))

        # Build FFmpeg filtergraph for this scene
        clip_mp4 = work_dir / f"scene_{s_idx:02d}.mp4"
        n_frames = max(1, int(round(dur * FPS)))
        ff_inputs: list[str] = []
        fc: list[str] = [f"color=c=#080a12:s={W}x{H}:r={FPS}:d={dur:.3f}[base]"]

        if is_video and media_path is not None:
            v_dur = probe_duration(media_path)
            ff_inputs += ["-i", str(media_path)]
            pad_ext = max(0.0, dur - v_dur + 0.5)
            tpad = f",tpad=stop_mode=clone:stop_duration={pad_ext:.3f}" if pad_ext > 0.05 else ""
            fc.append(
                f"[0:v]fps={FPS},scale={FRAME_W}:{FRAME_H}:force_original_aspect_ratio=increase,"
                f"crop={FRAME_W}:{FRAME_H}{tpad},trim=0:{dur:.3f},setpts=PTS-STARTPTS[win]"
            )
        else:
            ff_inputs += ["-loop", "1", "-i", str(src_img_path)]
            # Smooth alternating zoom-in / zoom-out on 16:9 image
            if s_idx % 2 == 0:
                zp = f"zoompan=z='1+0.00028*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n_frames}:s={FRAME_W}x{FRAME_H}:fps={FPS}"
            else:
                zp = f"zoompan=z='1.07-0.00025*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n_frames}:s={FRAME_W}x{FRAME_H}:fps={FPS}"
            fc.append(f"[0:v]{zp}[win]")

        ff_inputs += ["-loop", "1", "-i", str(overlay_path)]
        fc.append(f"[base][win]overlay=x={FRAME_X}:y={FRAME_Y}:shortest=1[c0]")
        fc.append("[c0][1:v]overlay=0:0:shortest=1[c1]")

        prev_lbl = "[c1]"
        for k, (sp, st, et) in enumerate(sub_pngs):
            in_idx = 2 + k
            ff_inputs += ["-loop", "1", "-i", str(sp)]
            next_lbl = f"[sub{k}]"
            fc.append(f"{prev_lbl}[{in_idx}:v]overlay=0:0:enable='between(t,{st:.3f},{et:.3f})':shortest=1{next_lbl}")
            prev_lbl = next_lbl

        fc.append(f"{prev_lbl}format=yuv420p[out]")

        run([
            "ffmpeg", "-y", *ff_inputs,
            "-filter_complex", ";".join(fc),
            "-map", "[out]",
            "-t", f"{dur:.3f}",
            "-c:v", "libx264", "-preset", args.preset, "-crf", "19", "-pix_fmt", "yuv420p",
            str(clip_mp4),
        ])
        scene_clips.append(clip_mp4)

    # Step 4: Concatenate scene clips cleanly & mux mixed audio
    print("4/5 拼接全部镜头并封装成片...")
    v_concat = work_dir / "v_concat.txt"
    v_concat.write_text(
        "\n".join(f"file '{p.as_posix()}'" for p in scene_clips) + "\n",
        encoding="utf-8",
    )
    final_mp4 = out_dir / "final.mp4"
    run([
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0", "-i", str(v_concat),
        "-i", str(final_audio),
        "-c:v", "copy",
        "-c:a", "copy",
        "-movflags", "+faststart",
        "-shortest",
        str(final_mp4),
    ])

    # Step 5: Export storyboard contact sheet
    print("5/5 生成全片关键帧预览图...")
    cols = min(3, len(preview_frames))
    rows = math.ceil(len(preview_frames) / cols)
    grid = Image.new("RGB", (360 * cols + 10 * (cols + 1), 640 * rows + 10 * (rows + 1)), (15, 23, 42))
    for i, th in enumerate(preview_frames):
        r, c = divmod(i, cols)
        grid.paste(th, (10 + c * 370, 10 + r * 650))
    grid_path = out_dir / "preview_grid.png"
    grid.save(grid_path, quality=92)

    size_mb = final_mp4.stat().st_size / (1024 * 1024)
    final_dur = probe_duration(final_mp4)
    print("成片生成完成：")
    print(f"  - 成片视频：{final_mp4}（{size_mb:.2f} MB，时长 {final_dur:.2f} 秒）")
    print(f"  - 自定义封面：{out_dir / 'cover.png'}")
    print(f"  - 同步字幕：{srt_path}")
    print(f"  - 关键帧预览：{grid_path}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        sys.exit(1)
