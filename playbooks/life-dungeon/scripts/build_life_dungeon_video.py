#!/usr/bin/env python3
"""End-to-end 9:16 vertical cinema video builder (v3.0) for 「今天要体验的人生副本是……」episodes.

Upgrades in v3.0:
- Zero AI small-text watermark on frames by default (clean theatrical cinema framing; use --show-disclaimer only if opted in)
- 100% full-bleed 9:16 (1080x1920) pure character-in-scene visual presentation (no dashboards / data cards)
- Intro-only hook title that smoothly fades out after ~3.5s (no permanent title clutter)
- Studio-grade audible BGM engine: generates multi-instrument emotional MIDI scores (Grand Piano + Nylon Guitar +
  Warm Strings + Solo Cello + Vibraphone) rendered via FluidSynth + GM SoundFont (graceful pure-Python fallback),
  with automatic volumedetect loudness calibration so BGM is ALWAYS clearly audible and warm on phone speakers,
  gentle sidechaincompress voice ducking, plus musical intro lead-in & lingering outro tail
- Expanded story ambiences (winter_highway, warm_shop, mall_hum, office_night, rain_wind, dawn_city) & natural foley SFX
"""

from __future__ import annotations

import argparse
import array
import asyncio
import json
import math
import random
import re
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
        "line1_color": (254, 240, 138),
        "line2_color": (253, 186, 116),
        "border_glow": (251, 191, 36, 180),
        "bgm_mood": "warm_healing",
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


def probe_mean_volume_db(path: Path) -> float:
    """Measure average RMS volume (dB) via ffmpeg volumedetect for exact BGM/voice balance."""
    res = subprocess.run(
        ["ffmpeg", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    m = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", res.stderr)
    return float(m.group(1)) if m else -20.0


def find_soundfont() -> Path | None:
    candidates = [
        Path("/usr/share/sounds/sf2/FluidR3_GM.sf2"),
        Path("/usr/share/sounds/sf2/default-GM.sf2"),
        Path("/usr/share/sounds/sf2/TimGM6mb.sf2"),
        Path("/usr/share/soundfonts/FluidR3_GM.sf2"),
        Path("/usr/share/soundfonts/default.sf2"),
    ]
    return next((p for p in candidates if p.is_file()), None)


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


# ---------------------------------------------------------------------------
# Studio MIDI Orchestral / Acoustic Soundtrack Composer (FluidSynth + Fallback)
# ---------------------------------------------------------------------------

def _vlq(val: int) -> bytes:
    buf = [val & 0x7F]
    val >>= 7
    while val:
        buf.append((val & 0x7F) | 0x80)
        val >>= 7
    return bytes(reversed(buf))


def _encode_midi_track(events: list[tuple[int, bytes]]) -> bytes:
    """Encode (abs_tick, raw_msg) pairs into a standard MIDI MTrk chunk."""
    events_sorted = sorted(events, key=lambda x: x[0])
    data = bytearray()
    last_tick = 0
    for tick, msg in events_sorted:
        dt = max(0, tick - last_tick)
        data.extend(_vlq(dt))
        data.extend(msg)
        last_tick = tick
    data.extend(b"\x00\xFF\x2F\x00")  # End of track
    return b"MTrk" + struct.pack(">I", len(data)) + bytes(data)


def _add_note(ev: list[tuple[int, bytes]], ch: int, pitch: int, vel: int, start_t: int, dur_t: int) -> None:
    p = max(24, min(108, pitch))
    v = max(1, min(127, vel))
    ev.append((start_t, bytes([0x90 | ch, p, v])))
    ev.append((start_t + max(10, dur_t), bytes([0x80 | ch, p, 0])))


def compose_cinema_midi(duration_sec: float, mood: str, out_mid: Path) -> None:
    """Compose an emotionally expressive multi-instrument anime film score as a Type-1 MIDI file."""
    tpq = 480
    bpm = 74 if mood == "warm_healing" else (70 if mood == "cinematic_night" else 82)
    tempo_us = int(60_000_000 / bpm)
    beats_total = int(math.ceil(duration_sec * bpm / 60.0)) + 8
    bars_total = max(8, (beats_total + 3) // 4)

    # Track 0: Tempo & time signature
    meta_ev: list[tuple[int, bytes]] = [
        (0, b"\xFF\x51\x03" + tempo_us.to_bytes(3, "big")),
        (0, b"\xFF\x58\x04\x04\x02\x18\x08"),
    ]

    # Emotional chord progressions & lyrical anime film melodies (MIDI pitches)
    if mood == "warm_healing":
        # Makoto Shinkai / Joe Hisaishi healing progression in C major: Fmaj7 -> G6 -> Em7 -> Am9
        prog = [
            (41, [53, 57, 60, 64], [69, 67, 64, 60, 62, 64, 67, 64]),  # Fmaj7
            (43, [55, 59, 62, 64], [67, 64, 62, 59, 62, 64, 67, 71]),  # G6
            (40, [52, 55, 59, 62], [71, 67, 64, 62, 64, 67, 71, 69]),  # Em7
            (45, [57, 60, 64, 67], [69, 67, 64, 60, 62, 64, 60, 64]),  # Am9
        ]
        melody_a = [
            [(0.0, 76, 1.5), (1.5, 74, 0.5), (2.0, 72, 1.5), (3.5, 74, 0.5)],
            [(0.0, 76, 1.0), (1.0, 79, 1.0), (2.0, 74, 2.0)],
            [(0.0, 74, 1.5), (1.5, 72, 0.5), (2.0, 71, 1.0), (3.0, 72, 1.0)],
            [(0.0, 72, 1.5), (1.5, 69, 0.5), (2.0, 72, 2.0)],
        ]
        melody_b = [
            [(0.0, 81, 1.5), (1.5, 79, 0.5), (2.0, 76, 1.0), (3.0, 74, 1.0)],
            [(0.0, 79, 1.5), (1.5, 76, 0.5), (2.0, 74, 1.5), (3.5, 76, 0.5)],
            [(0.0, 79, 1.0), (1.0, 76, 1.0), (2.0, 74, 1.0), (3.0, 72, 1.0)],
            [(0.0, 76, 1.5), (1.5, 74, 0.5), (2.0, 72, 2.0)],
        ]
    else:
        # Cinematic nocturnal reflective progression: Am9 -> Fmaj7 -> Dm9 -> E7sus4/G
        prog = [
            (45, [57, 60, 64, 67], [69, 64, 67, 72, 71, 67, 64, 60]),  # Am9
            (41, [53, 57, 60, 64], [69, 64, 65, 69, 72, 69, 64, 60]),  # Fmaj7
            (38, [50, 57, 60, 64], [69, 65, 64, 62, 64, 65, 69, 65]),  # Dm9
            (40, [52, 57, 59, 64], [71, 69, 64, 59, 64, 67, 71, 67]),  # Em7/E7sus
        ]
        melody_a = [
            [(0.0, 76, 1.5), (1.5, 72, 0.5), (2.0, 71, 2.0)],
            [(0.0, 72, 1.5), (1.5, 69, 0.5), (2.0, 67, 2.0)],
            [(0.0, 69, 1.0), (1.0, 72, 1.0), (2.0, 74, 1.5), (3.5, 72, 0.5)],
            [(0.0, 71, 1.5), (1.5, 69, 0.5), (2.0, 64, 2.0)],
        ]
        melody_b = [
            [(0.0, 81, 1.5), (1.5, 79, 0.5), (2.0, 76, 2.0)],
            [(0.0, 79, 1.5), (1.5, 76, 0.5), (2.0, 72, 2.0)],
            [(0.0, 74, 1.0), (1.0, 76, 1.0), (2.0, 79, 1.5), (3.5, 76, 0.5)],
            [(0.0, 76, 1.5), (1.5, 74, 0.5), (2.0, 71, 2.0)],
        ]

    # Channels: 0=Grand Piano, 1=Nylon Acoustic Guitar, 2=Warm Strings Ensemble, 3=Solo Cello, 4=Vibraphone/Celesta
    piano_ev: list[tuple[int, bytes]] = [(0, bytes([0xC0, 0])), (0, bytes([0xB0, 7, 112])), (0, bytes([0xB0, 10, 56])), (0, bytes([0xB0, 91, 78]))]
    guitar_ev: list[tuple[int, bytes]] = [(0, bytes([0xC1, 24])), (0, bytes([0xB1, 7, 86])), (0, bytes([0xB1, 10, 78])), (0, bytes([0xB1, 91, 64]))]
    strings_ev: list[tuple[int, bytes]] = [(0, bytes([0xC2, 49])), (0, bytes([0xB2, 7, 78])), (0, bytes([0xB2, 10, 64])), (0, bytes([0xB2, 91, 92]))]
    cello_ev: list[tuple[int, bytes]] = [(0, bytes([0xC3, 42])), (0, bytes([0xB3, 7, 84])), (0, bytes([0xB3, 10, 48])), (0, bytes([0xB3, 91, 72]))]
    bell_ev: list[tuple[int, bytes]] = [(0, bytes([0xC4, 11])), (0, bytes([0xB4, 7, 62])), (0, bytes([0xB4, 10, 82])), (0, bytes([0xB4, 91, 95]))]

    for bar in range(bars_total):
        bar_t = bar * 4 * tpq
        p_idx = bar % 4
        root, pad_notes, arp_notes = prog[p_idx]
        progress = bar / max(1, bars_total - 1)

        # Sustain pedal lift & press per bar for natural concert piano resonance
        piano_ev.append((bar_t, bytes([0xB0, 64, 0])))
        piano_ev.append((bar_t + 20, bytes([0xB0, 64, 127])))

        # 1. Warm left-hand piano root + fifth
        _add_note(piano_ev, 0, root + 12, 68, bar_t, int(3.8 * tpq))
        _add_note(piano_ev, 0, root + 19, 58, bar_t + tpq // 2, int(3.2 * tpq))

        # 2. Flowing eighth-note piano & acoustic guitar interplay
        for step, note in enumerate(arp_notes):
            st = bar_t + step * (tpq // 2)
            vel_p = 64 + (8 if step % 2 == 0 else -4)
            _add_note(piano_ev, 0, note, vel_p, st, int(0.85 * tpq))
            if step in (0, 2, 3, 5, 6):
                _add_note(guitar_ev, 1, note - 12 if note > 67 else note, 62, st, int(0.95 * tpq))

        # 3. Expressive Piano Top Melody (builds in intensity from intro -> climax -> warm dawn)
        mel_bank = melody_b if (0.45 <= progress <= 0.85) else melody_a
        if bar >= 1:
            for beat_off, m_pitch, m_dur in mel_bank[p_idx]:
                mt = bar_t + int(beat_off * tpq)
                m_vel = int(78 + 16 * math.sin(progress * math.pi))
                _add_note(piano_ev, 0, m_pitch, m_vel, mt, int(m_dur * tpq * 0.94))

        # 4. Lush Warm String Ensemble Pad (enters softly on bar 2, swells emotionally across middle & dawn)
        if bar >= 2:
            str_vel = int(46 + 26 * math.sin(min(1.0, progress) * math.pi))
            for pn in pad_notes:
                _add_note(strings_ev, 2, pn + 12, str_vel, bar_t, int(3.95 * tpq))

        # 5. Deep Soulful Solo Cello (enters bar 4 for movie-grade emotional weight)
        if bar >= 4:
            cel_vel = int(58 + 20 * math.sin(progress * math.pi))
            _add_note(cello_ev, 3, root, cel_vel, bar_t, int(3.9 * tpq))
            if bar % 2 == 1:
                _add_note(cello_ev, 3, root + 7, max(48, cel_vel - 8), bar_t + 2 * tpq, int(1.9 * tpq))

        # 6. Delicate Vibraphone shimmer on bar starts during climax/dawn
        if bar >= 4 and bar % 2 == 0:
            _add_note(bell_ev, 4, pad_notes[-1] + 24, 52, bar_t, int(2.6 * tpq))

    # Final resolved warm chord ring-out
    end_t = bars_total * 4 * tpq
    final_root = 48 if mood == "warm_healing" else 45
    for p in (final_root, final_root + 12, final_root + 16, final_root + 19, final_root + 26):
        _add_note(piano_ev, 0, p, 64, end_t, 6 * tpq)
    for p in (final_root + 12, final_root + 19, final_root + 24):
        _add_note(strings_ev, 2, p, 52, end_t, 6 * tpq)

    tracks = [
        _encode_midi_track(meta_ev),
        _encode_midi_track(piano_ev),
        _encode_midi_track(guitar_ev),
        _encode_midi_track(strings_ev),
        _encode_midi_track(cello_ev),
        _encode_midi_track(bell_ev),
    ]
    header = b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), tpq)
    out_mid.write_bytes(header + b"".join(tracks))


def generate_fallback_bgm(duration_sec: float, mood: str, out_wav: Path) -> None:
    """Pure-Python rich stereo soundtrack fallback when FluidSynth/SoundFont is unavailable."""
    sr = SYNTH_SR
    n_samples = int(duration_sec * sr)
    if mood == "warm_healing":
        chords = [
            [174.61, 220.00, 261.63, 329.63, 440.00],  # Fmaj7
            [196.00, 246.94, 293.66, 329.63, 392.00],  # G6
            [164.81, 196.00, 246.94, 293.66, 392.00],  # Em7
            [110.00, 220.00, 261.63, 329.63, 392.00],  # Am9
        ]
        arp = [523.25, 659.25, 587.33, 493.88, 440.00, 523.25, 659.25, 587.33]
    else:
        chords = [
            [110.00, 164.81, 220.00, 246.94, 329.63],
            [87.31, 130.81, 174.61, 220.00, 261.63],
            [73.42, 146.83, 174.61, 220.00, 329.63],
            [82.41, 123.47, 164.81, 220.00, 246.94],
        ]
        arp = [440.00, 523.25, 659.25, 587.33, 523.25, 440.00, 392.00, 329.63]

    chord_dur = 3.2
    arp_dur = 0.40
    two_pi = 2.0 * math.pi
    sin = math.sin
    exp = math.exp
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
        c_env = sin(math.pi * (c_loc / chord_dur)) ** 0.35
        chord = chords[c_idx]
        p0 = two_pi * chord[0] * t
        bass = 0.24 * (sin(p0) + 0.35 * sin(2.0 * p0))
        pad_l = pad_r = bass
        vib = 1.0 + 0.015 * sin(two_pi * 4.4 * t)
        for freq in chord[1:]:
            p1 = two_pi * freq * t
            p2 = p1 * 1.0035
            pad_l += 0.10 * vib * (sin(p1) + 0.30 * sin(2.0 * p1))
            pad_r += 0.10 * vib * (sin(p2) + 0.30 * sin(2.0 * p2))
        pad_l *= c_env
        pad_r *= c_env

        a_step = int(t / arp_dur)
        a_idx = a_step & 7
        a_loc = t - a_step * arp_dur
        p_env = exp(-a_loc * 3.4) * (1.0 - exp(-a_loc * 180.0))
        pa = two_pi * arp[a_idx] * t
        piano = 0.28 * p_env * (sin(pa) + 0.40 * sin(2.0 * pa) * exp(-a_loc * 4.5) + 0.12 * sin(3.0 * pa) * exp(-a_loc * 7.0))
        pan = 0.30 if (a_idx & 1 == 0) else 0.70

        raw_l = pad_l + piano * (1.0 - pan)
        raw_r = pad_r + piano * pan
        idx1 = i % d1_len
        idx2 = i % d2_len
        wet_l = raw_l + 0.30 * d1_l[idx1]
        wet_r = raw_r + 0.28 * d2_r[idx2]
        d1_l[idx1] = raw_r * 0.62 + d1_l[idx1] * 0.36
        d2_r[idx2] = raw_l * 0.62 + d2_r[idx2] * 0.36

        lp_l = lp_l * 0.40 + wet_l * 0.60
        lp_r = lp_r * 0.40 + wet_r * 0.60

        fade_in = 1.0 if t >= 0.8 else t / 0.8
        rem = duration_sec - t
        fade_out = 1.0 if rem >= 2.2 else (0.0 if rem <= 0.0 else rem / 2.2)
        gain = 0.78 * fade_in * fade_out * 32767.0
        li = int(lp_l * gain)
        ri = int(lp_r * gain)
        pcm[i * 2] = 32767 if li > 32767 else (-32767 if li < -32767 else li)
        pcm[i * 2 + 1] = 32767 if ri > 32767 else (-32767 if ri < -32767 else ri)

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def generate_cinematic_bgm(duration_sec: float, mood: str, out_wav: Path, work_dir: Path) -> None:
    """Render studio-grade soundtrack via FluidSynth + GM SoundFont (or rich fallback if absent)."""
    sf2 = find_soundfont()
    if shutil.which("fluidsynth") and sf2 is not None:
        mid_path = work_dir / "cinema_score.mid"
        compose_cinema_midi(duration_sec + 2.0, mood, mid_path)
        raw_wav = work_dir / "cinema_bgm_raw.wav"
        run([
            "fluidsynth", "-ni", "-g", "0.85", "-r", str(SR),
            "-R", "1", "-C", "1", "-T", "wav",
            "-F", str(raw_wav), str(sf2), str(mid_path),
        ])
        # Warm filmic EQ polish (gentle low-end fullness + silky highs so voice cuts through cleanly)
        run([
            "ffmpeg", "-y", "-i", str(raw_wav),
            "-t", f"{duration_sec:.3f}",
            "-af", "equalizer=f=1800:width_type=o:width=1.4:g=-2.5,lowshelf=f=120:g=2.0,highshelf=f=7000:g=-1.5",
            "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le",
            str(out_wav),
        ])
    else:
        generate_fallback_bgm(duration_sec, mood, out_wav)


def synth_ambience_segment(kind: str, duration: float, out_wav: Path, seed: int = 42) -> None:
    """Generate subtle natural environmental room tone for storytelling immersion."""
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
        lp1 = lp1 * 0.93 + white * 0.07
        lp2 = lp2 * 0.975 + lp1 * 0.025

        if kind == "winter_highway":
            # Cold howling winter night breeze + distant warm kitchen broth simmer + faint truck rumble
            wind = 0.65 + 0.35 * sin(two_pi * 0.18 * t)
            rumble = 0.05 * sin(two_pi * 48.0 * t) + 0.03 * sin(two_pi * 73.0 * t)
            sl[i] = (rumble + lp2 * 0.42 * wind + lp1 * 0.14) * fade * 0.58
            sr_arr[i] = (rumble + lp2 * 0.38 * wind + lp1 * 0.16) * fade * 0.58
        elif kind == "warm_shop":
            # Cozy steaming noodle stall warmth (gentle boiling pot bubble texture + warm interior hush)
            simmer = 0.75 + 0.25 * sin(two_pi * 1.4 * t)
            sl[i] = (lp1 * 0.22 * simmer + lp2 * 0.30) * fade * 0.52
            sr_arr[i] = (lp1 * 0.24 * simmer + lp2 * 0.28) * fade * 0.52
        elif kind == "mall_hum":
            hum = 0.07 * sin(two_pi * 55.0 * t) + 0.04 * sin(two_pi * 110.0 * t)
            val = (hum + lp2 * 0.34) * fade * 0.55
            sl[i] = val
            sr_arr[i] = val * 0.96 + lp1 * 0.03 * fade
        elif kind == "office_night":
            buzz = 0.04 * sin(two_pi * 100.0 * t)
            val = (buzz + lp1 * 0.22) * fade * 0.45
            sl[i] = sr_arr[i] = val
        elif kind == "rain_wind":
            gust = 0.7 + 0.3 * sin(two_pi * 0.22 * t)
            sl[i] = (lp1 * 0.38 + lp2 * 0.46) * gust * fade * 0.58
            sr_arr[i] = (lp1 * 0.35 + lp2 * 0.49) * gust * fade * 0.58
        elif kind == "dawn_city":
            sl[i] = (lp1 * 0.18 + lp2 * 0.28) * fade * 0.46
            sr_arr[i] = (lp1 * 0.20 + lp2 * 0.26) * fade * 0.46
        else:
            sl[i] = sr_arr[i] = lp2 * 0.2 * fade

    write_stereo_wav(sl, sr_arr, out_wav, sr=sr)


def synth_sfx(kind: str, out_wav: Path) -> None:
    """Generate short natural foley accents for dramatic story beats."""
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
        "morning_chime": 2.2,
        "door_chime": 1.6,
        "bowl_clink": 0.65,
        "soup_boil": 2.6,
        "wind_gust": 2.8,
        "water_rinse": 2.6,
    }
    dur = dur_map.get(kind, 0.8)
    n = int(dur * SR)
    sl = [0.0] * n
    sr_arr = [0.0] * n
    two_pi = 2.0 * math.pi
    sin = math.sin
    exp = math.exp

    if kind in ("flashlight_click", "switch_click"):
        for i in range(n):
            t = i / SR
            env1 = exp(-t * 140.0)
            env2 = exp(-max(0.0, t - 0.045) * 160.0) if t >= 0.045 else 0.0
            v = (env1 * 0.65 + env2 * 0.45) * (rng.uniform(-1, 1) * 0.6 + sin(two_pi * 1600 * t) * 0.4)
            sl[i] = sr_arr[i] = v * 0.55
    elif kind == "door_chime":
        # Warm brass shop-door entry chime (E5 -> B5 gentle bell shimmer)
        notes = [(0.05, 659.25), (0.28, 987.77)]
        for st, f in notes:
            start = int(st * SR)
            for k in range(int(1.25 * SR)):
                if start + k >= n:
                    break
                lt = k / SR
                v = 0.28 * exp(-lt * 3.4) * (1.0 - exp(-lt * 220.0)) * (
                    sin(two_pi * f * lt) + 0.35 * sin(two_pi * f * 2.0 * lt) * exp(-lt * 5.0)
                )
                sl[start + k] += v * 0.95
                sr_arr[start + k] += v * 0.85
    elif kind == "bowl_clink":
        # Warm ceramic bowl placed softly on a wooden counter
        for i in range(n):
            t = i / SR
            thud = exp(-t * 42.0) * 0.42 * sin(two_pi * 185 * t)
            ring = exp(-t * 22.0) * 0.24 * (sin(two_pi * 1420 * t) + 0.5 * sin(two_pi * 2380 * t))
            sl[i] = sr_arr[i] = (thud + ring) * 0.72
    elif kind == "soup_boil":
        # Soft bubbling broth & rising steam hiss
        lp = 0.0
        for i in range(n):
            t = i / SR
            env = sin(math.pi * min(1.0, t / dur)) ** 0.5
            lp = lp * 0.88 + rng.uniform(-1, 1) * 0.12
            bub = 0.14 * sin(two_pi * (240 + 90 * sin(two_pi * 7.5 * t)) * t) * (0.5 + 0.5 * sin(two_pi * 4.3 * t))
            sl[i] = (lp * 0.36 + bub) * env * 0.65
            sr_arr[i] = (lp * 0.34 + bub * 0.9) * env * 0.65
    elif kind == "wind_gust":
        # Sweeping cold winter snowstorm gust outside the window
        lp1 = lp2 = 0.0
        for i in range(n):
            t = i / SR
            env = sin(math.pi * min(1.0, t / dur)) ** 1.2
            lp1 = lp1 * 0.96 + rng.uniform(-1, 1) * 0.04
            lp2 = lp2 * 0.985 + lp1 * 0.015
            howl = 0.08 * sin(two_pi * (310 + 75 * sin(two_pi * 0.45 * t)) * t)
            sl[i] = (lp2 * 0.85 + howl) * env * 0.68
            sr_arr[i] = (lp2 * 0.78 + howl * 0.92) * env * 0.68
    elif kind == "water_rinse":
        lp = 0.0
        for i in range(n):
            t = i / SR
            env = sin(math.pi * min(1.0, t / dur)) ** 0.45
            lp = lp * 0.72 + rng.uniform(-1, 1) * 0.28
            sl[i] = lp * env * 0.38
            sr_arr[i] = lp * env * 0.35
    elif kind == "footsteps_echo":
        for st in (0.15, 0.78, 1.42, 2.04):
            for echo_i, (delay, amp) in enumerate([(0.0, 0.48), (0.14, 0.22), (0.28, 0.11)]):
                start = int((st + delay) * SR)
                for k in range(int(0.12 * SR)):
                    if start + k >= n:
                        break
                    lt = k / SR
                    v = exp(-lt * 34.0) * amp * (0.65 * sin(two_pi * (145 - lt * 600) * lt) + 0.35 * rng.uniform(-1, 1))
                    sl[start + k] += v * (0.95 if echo_i % 2 == 0 else 0.75)
                    sr_arr[start + k] += v * (0.75 if echo_i % 2 == 0 else 0.95)
    elif kind == "keyboard":
        t_cur = 0.08
        while t_cur < dur - 0.12:
            start = int(t_cur * SR)
            for k in range(int(0.035 * SR)):
                if start + k >= n:
                    break
                lt = k / SR
                v = exp(-lt * 130.0) * 0.28 * (rng.uniform(-1, 1) * 0.7 + sin(two_pi * 2400 * lt) * 0.3)
                sl[start + k] += v
                sr_arr[start + k] += v
            t_cur += rng.uniform(0.07, 0.19)
    elif kind == "phone_ping":
        for i in range(n):
            t = i / SR
            n1 = exp(-t * 10.0) * sin(two_pi * 987.77 * t)
            n2 = (exp(-(t - 0.14) * 7.5) * sin(two_pi * 1318.51 * (t - 0.14))) if t >= 0.14 else 0.0
            sl[i] = sr_arr[i] = (n1 * 0.32 + n2 * 0.36) * (1.0 - exp(-t * 200.0))
    elif kind == "elevator_clank":
        for i in range(n):
            t = i / SR
            sl[i] = sr_arr[i] = exp(-t * 9.0) * (
                0.45 * sin(two_pi * 185 * t) + 0.35 * sin(two_pi * 312 * t) + 0.20 * rng.uniform(-1, 1) * exp(-t * 28.0)
            ) * 0.65
    elif kind == "heartbeat_low":
        for b in (0.2, 0.46, 1.25, 1.51):
            start = int(b * SR)
            for k in range(int(0.24 * SR)):
                if start + k >= n:
                    break
                lt = k / SR
                v = exp(-lt * 18.0) * sin(two_pi * (58.0 - lt * 40.0) * lt) * 0.65
                sl[start + k] += v
                sr_arr[start + k] += v
    elif kind == "walkie_static":
        for i in range(n):
            t = i / SR
            env = sin(math.pi * min(1.0, t / dur)) ** 0.35
            beep = 0.28 * sin(two_pi * 1750 * t) if t < 0.12 else 0.0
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
                v = exp(-lt * 150.0) * 0.32 * sin(two_pi * freq * lt)
                sl[start + k] += v
                sr_arr[start + k] += v
    elif kind == "morning_chime":
        for st, f in [(0.0, 523.25), (0.18, 659.25), (0.36, 783.99), (0.58, 1046.50)]:
            start = int(st * SR)
            for k in range(int(1.4 * SR)):
                if start + k >= n:
                    break
                lt = k / SR
                v = 0.24 * exp(-lt * 2.8) * (1.0 - exp(-lt * 120.0)) * (sin(two_pi * f * lt) + 0.25 * sin(two_pi * 2 * f * lt))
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
    draw = ImageDraw.Draw(im)
    f_desc = load_font(fonts, True, 44)
    desc = scene.get("visual_desc") or "请将 9:16 人物情景插画或图生视频路径填入 episode.json 的 media 字段"
    lines = wrap_text(draw, desc, f_desc, pw - 180)[:6]
    start_y = ph // 2 - (len(lines) * 66) // 2
    for ln in lines:
        draw.text((pw // 2, start_y), ln, font=f_desc, fill=(248, 250, 252, 255), anchor="mm")
        start_y += 66
    return im.convert("RGB")


def build_fullscreen_scrim(disclaimer: str, fonts) -> Image.Image:
    """Clean cinematic top/bottom gradient scrim (no permanent AI small text unless explicitly provided)."""
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    strip = Image.new("RGBA", (1, H), (0, 0, 0, 0))
    spx = strip.load()
    for y in range(H):
        if y < 220:
            a = int(95 * (1.0 - y / 220.0) ** 1.4)
            spx[0, y] = (6, 9, 16, a)
        elif y > 1340:
            t = (y - 1340) / (H - 1340)
            a = int(195 * (t ** 1.35))
            spx[0, y] = (6, 9, 16, a)
    overlay = Image.alpha_composite(overlay, strip.resize((W, H), Image.Resampling.NEAREST))
    if disclaimer:
        draw = ImageDraw.Draw(overlay)
        f_dis = load_font(fonts, False, 24)
        draw.text((W // 2, 1628), disclaimer, font=f_dis, fill=(226, 232, 240, 165), anchor="mm")
    return overlay


def build_intro_title_overlay(series_title: str, title_lines: list[str], theme: dict, fonts) -> Image.Image:
    """Cinematic intro hook title shown ONLY for the first ~3.5s (and used on cover.png)."""
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    f_badge = load_font(fonts, True, 38)
    bw = int(draw.textlength(series_title, font=f_badge)) + 64
    bx = (W - bw) // 2
    draw.rounded_rectangle(
        (bx, 185, bx + bw, 257),
        radius=36,
        fill=(12, 16, 24, 210),
        outline=(*theme["accent"], 240),
        width=3,
    )
    draw.text((W // 2, 221), series_title, font=f_badge, fill=(255, 255, 255, 255), anchor="mm")

    f_t1 = load_font(fonts, True, 74)
    f_t2 = load_font(fonts, True, 74)
    if len(title_lines) >= 1 and title_lines[0]:
        draw.text(
            (W // 2, 355),
            title_lines[0],
            font=f_t1,
            fill=(*theme["line1_color"], 255),
            anchor="mm",
            stroke_width=10,
            stroke_fill=(8, 10, 18, 255),
        )
    if len(title_lines) >= 2 and title_lines[1]:
        draw.text(
            (W // 2, 460),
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
    """Render a transparent 1080x1920 PNG with crisp theatrical synced subtitle inside Douyin safe area."""
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    max_w = 840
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
    center_y = 1538 if layout == "fullscreen" else 1135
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
    """Build smooth subpixel zoompan filter for diverse dynamic cinema shots."""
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
    return f"zoompan=z='1.00+0.09*on/{n}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={out_w}x{out_h}:fps={FPS}"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="端到端自动合成「今天要体验的人生副本是……」9:16 沉浸电影版（v3.0：无AI小字水印、纯人物情景全屏、录音棚级可读响度BGM自动校准与柔滑闪避）。"
    )
    parser.add_argument("--episode", required=True, help="剧集 JSON 路径")
    parser.add_argument("--out-dir", default="output/life_video", help="输出目录")
    parser.add_argument("--layout", default="", choices=["", "fullscreen", "three_band"], help="覆盖布局模式（默认 fullscreen 全屏沉浸）")
    parser.add_argument("--preset", default="veryfast", choices=["ultrafast", "veryfast", "fast", "medium"])
    parser.add_argument("--bgm-file", default="", help="可选：自定义无版权背景音乐路径")
    parser.add_argument("--no-bgm", action="store_true", help="不添加背景音乐")
    parser.add_argument("--bgm-target-db", type=float, default=-18.5, help="背景音乐自动校准后的基础平均响度（dB，默认 -18.5，手机外放清晰温暖不盖人声）")
    parser.add_argument("--xfade", type=float, default=0.40, help="镜头间电影感交叉淡化转场时长（秒，默认 0.40）")
    parser.add_argument("--show-disclaimer", action="store_true", help="可选：是否在画面底部渲染 disclaimer 小字（默认关闭以保证纯净沉浸感）")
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
    title_overlay_sec = float(ep.get("title_overlay_seconds", 3.5))
    xf = max(0.0, float(ep.get("transition_seconds", args.xfade)))
    intro_music_sec = float(ep.get("intro_music_seconds", 0.8))
    outro_music_sec = float(ep.get("outro_music_seconds", 2.2))

    theme_name = ep.get("theme", "warm_cinema")
    theme = THEMES.get(theme_name, THEMES["warm_cinema"])
    voice_cfg = ep.get("voice") or {}
    voice_name = voice_cfg.get("name", "zh-CN-YunxiNeural")
    default_rate = voice_cfg.get("rate", "+7%")
    default_pitch = voice_cfg.get("pitch", "+0Hz")
    line_pause = float(voice_cfg.get("line_pause", 0.16))
    scene_pause = float(voice_cfg.get("scene_pause", 0.30))

    series_title = ep.get("series_title", "人生副本")
    title_lines = ep.get("episode_title_lines") or ["今天体验的人生副本"]
    # v3.0: Zero permanent AI small text on frames by default!
    disclaimer = (ep.get("disclaimer") or "").strip() if args.show_disclaimer else ""

    out_dir = Path(args.out_dir).resolve()
    work_dir = out_dir / "_work"
    audio_dir = work_dir / "audio"
    out_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)

    fonts = find_cjk_fonts()

    # Step 1: Per-line TTS / audio + musical intro/outro breathing room + exact SRT
    print("1/5 生成情绪化分句配音并测量精确时长...")
    line_pause_wav = audio_dir / "pause_line.wav"
    scene_pause_wav = audio_dir / "pause_scene.wav"
    make_silence_wav(line_pause, line_pause_wav)
    make_silence_wav(scene_pause, scene_pause_wav)

    all_wav_segments: list[Path] = []
    srt_entries: list[tuple[float, float, str]] = []
    scene_timings: list[dict] = []
    global_t = 0.0

    # Musical breathing intro on Scene 0 so BGM hooks audience before first spoken word
    intro_pad_wav: Path | None = None
    if intro_music_sec > 0.05:
        intro_pad_wav = audio_dir / "pause_intro.wav"
        make_silence_wav(intro_music_sec, intro_pad_wav)

    outro_pad_wav: Path | None = None
    if outro_music_sec > 0.05:
        outro_pad_wav = audio_dir / "pause_outro.wav"
        make_silence_wav(outro_music_sec, outro_pad_wav)

    for s_idx, sc in enumerate(scenes):
        raw_lines = sc.get("lines") or []
        if not raw_lines:
            raise ValueError(f"分镜 {s_idx + 1} 缺少 lines 台词。")
        sc_rate = sc.get("voice_rate", default_rate)
        sc_pitch = sc.get("voice_pitch", default_pitch)
        sc_start = global_t
        sub_slices: list[dict] = []

        if s_idx == 0 and intro_pad_wav is not None:
            all_wav_segments.append(intro_pad_wav)
            global_t += intro_music_sec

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

        if s_idx == len(scenes) - 1 and outro_pad_wav is not None:
            all_wav_segments.append(outro_pad_wav)
            global_t += outro_music_sec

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

    # Step 2: Studio-Grade 3-Layer Cinematic Audio Mix with Auto-Calibrated Audible BGM!
    print("2/5 合成录音棚级配乐（自动响度校准 + 柔滑闪避）、环境音与拟音并混音...")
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

    sfx_cues: list[tuple[Path, int]] = []
    for s_idx, info in enumerate(scene_timings):
        sfx_spec = (info["scene"].get("sfx") or "").strip()
        if not sfx_spec:
            continue
        sfx_delay_ms = max(0, int(round((info["start"] + float(info["scene"].get("sfx_offset", 0.18))) * 1000)))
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

    # Calibrate narration gain so voice mean stays cleanly around -15.5 dB (rich, intimate, zero drift)
    voice_raw_db = probe_mean_volume_db(narration_wav)
    voice_boost_db = max(-6.0, min(14.0, -17.0 - voice_raw_db))

    final_audio = work_dir / "mixed_audio.m4a"
    audio_inputs = ["-i", str(narration_wav), "-i", str(ambience_full)]
    fc_a: list[str] = [
        f"[0:a]aresample={SR},highpass=f=75,volume={voice_boost_db:+.2f}dB,"
        f"acompressor=threshold=-20dB:ratio=2.4:attack=15:release=180:makeup=2.0,"
        f"alimiter=limit=0.92,asplit=2[voice_main][voice_sc]",
        f"[1:a]aresample={SR},volume=0.30[amb_bed]",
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
            if not (args.resume and bgm_src.is_file() and probe_duration(bgm_src) >= total_audio_dur - 0.1):
                generate_cinematic_bgm(total_audio_dur + 0.6, theme.get("bgm_mood", "warm_healing"), bgm_src, work_dir)

        # AUTO-CALIBRATE BGM loudness so it is GUARANTEED audible & enveloping on phone speakers!
        bgm_measured_db = probe_mean_volume_db(bgm_src)
        bgm_adjust_db = max(-24.0, min(18.0, args.bgm_target_db - bgm_measured_db))
        print(f"    BGM 响度自动校准：原始 {bgm_measured_db:.1f} dB → 调整 {bgm_adjust_db:+.1f} dB → 目标 {args.bgm_target_db:.1f} dB")

        audio_inputs += ["-stream_loop", "-1", "-i", str(bgm_src)]
        fc_a.append(
            f"[{next_in}:a]aresample={SR},atrim=0:{total_audio_dur:.3f},volume={bgm_adjust_db:+.2f}dB,"
            f"afade=t=in:st=0:d=0.45,afade=t=out:st={max(0.0, total_audio_dur - 1.6):.3f}:d=1.6[bgm_raw]"
        )
        # Gentle musical sidechain ducking (~2.5 dB dip under voice, swells warmly in pauses — NEVER vanishes!)
        fc_a.append(
            "[bgm_raw][voice_sc]sidechaincompress=threshold=0.06:ratio=2.0:attack=160:release=550:makeup=1.0[bgm_ducked]"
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

    # Step 3: Render each pure character-in-scene shot with full-bleed motion + intro-only fading title + synced subtitles
    print(f"3/5 渲染 {len(scene_timings)} 个纯情景全屏镜头（模式：{layout}）与同步字幕...")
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
            if s_idx == 0:
                cov = fit_crop(src_img, W, H).convert("RGBA")
                cov = Image.alpha_composite(cov, Image.open(fs_scrim_path))
                cov = Image.alpha_composite(cov, Image.open(intro_title_path))
                cov.convert("RGB").save(out_dir / "cover.png", quality=95)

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
    cols = 5 if len(preview_frames) == 10 else (4 if len(preview_frames) >= 8 else min(3, len(preview_frames)))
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
    print("成片生成完成（v3.0 沉浸电影版）：")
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
