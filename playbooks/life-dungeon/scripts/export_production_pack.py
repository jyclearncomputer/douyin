#!/usr/bin/env python3
"""Export voiceover scripts, director sheet, AI image/I2V prompts, and publish caption from an episode JSON."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def assemble_prompt(scene: dict, character_bible: str, style_prompt: str) -> str:
    raw = (scene.get("image_prompt") or "").strip()
    if not raw:
        raw = f"{scene.get('shot_type', 'Medium shot')} of {character_bible}, {scene.get('visual_desc', '')}, {style_prompt}"
    return (
        raw.replace("{character_bible}", character_bible)
        .replace("{style_prompt}", style_prompt)
        .strip()
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="将人生副本 episode.json 导出为：纯净配音稿、情绪导演稿、逐镜 AI 生图/图生视频提示词清单与发布文案。"
    )
    parser.add_argument("--episode", required=True, help="剧集 JSON 路径（参考 episode.example.json）")
    parser.add_argument("--out-dir", default="output/life_pack", help="导出目录")
    args = parser.parse_args()

    ep = json.loads(Path(args.episode).read_text(encoding="utf-8"))
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    series = ep.get("series_title", "人生副本")
    title_str = " · ".join(ep.get("episode_title_lines") or ["未命名副本"])
    char_bible = (ep.get("character_bible") or "").strip()
    style_prompt = (ep.get("style_prompt") or "").strip()
    scenes = ep.get("scenes") or []

    # 1. Clean voiceover text (ready to paste into MiniMax / Doubao / Jianying TTS)
    clean_lines: list[str] = []
    total_chars = 0
    for sc in scenes:
        for ln in sc.get("lines") or []:
            text = (ln.get("text") if isinstance(ln, dict) else str(ln) or "").strip()
            if text:
                clean_lines.append(text)
                total_chars += len(text)
        clean_lines.append("")
    clean_path = out_dir / "voiceover_clean.txt"
    clean_path.write_text("\n".join(clean_lines).strip() + "\n", encoding="utf-8")

    # 2. Directed voiceover & storyboard script
    est_sec = round(total_chars / 4.2)
    dir_md = [
        f"# {series}｜{title_str} — 配音导演稿与分镜表",
        "",
        f"- 总字数：约 **{total_chars} 字**（按 4.2 字/秒估算，成片约 **{est_sec} 秒**）",
        f"- 推荐声线：`{(ep.get('voice') or {}).get('name', 'zh-CN-YunxiNeural')}`｜默认语速：`{(ep.get('voice') or {}).get('rate', '+6%')}`",
        "",
    ]
    for idx, sc in enumerate(scenes, 1):
        sid = sc.get("id", f"S{idx:02d}")
        dir_md += [
            f"## {sid}｜{sc.get('stage', '')}",
            f"- **情绪与语气**：{sc.get('emotion', '克制平稳')}（语速 `{sc.get('voice_rate', '默认')}` / 音高 `{sc.get('voice_pitch', '默认')}`）",
            f"- **画面内容**：{sc.get('visual_desc', '')}",
            f"- **镜头与声音**：{'⭐ 建议图生视频（5s 动态）' if sc.get('i2v_recommended') else '静态 9:16 竖屏插画 + 动态运镜'} ｜ 运镜 `{sc.get('motion', 'auto')}` ｜ 环境音 `{sc.get('ambience', '无')}` ｜ 音效 `{sc.get('sfx', '无')}`",
            "- **旁白台词**：",
        ]
        for ln in sc.get("lines") or []:
            txt = (ln.get("text") if isinstance(ln, dict) else str(ln) or "").strip()
            if txt:
                dir_md.append(f"  > {txt}")
        dir_md.append("")
    directed_path = out_dir / "voiceover_directed.md"
    directed_path.write_text("\n".join(dir_md), encoding="utf-8")

    # 3. Per-scene AI Image & I2V Prompts sheet
    prompt_md = [
        f"# {series}｜{title_str} — 逐镜 AI 生图与图生视频提示词清单",
        "",
        "## 固定角色定妆（Character Bible）",
        f"```text\n{char_bible}\n```",
        "",
        "## 固定画风后缀（Style Prompt）",
        f"```text\n{style_prompt}\n```",
        "",
        "> 建议生成比例统一设为 **9:16 满屏竖屏（如 1080×1920 或 768×1376）**，保存为 `media/S01.png`、`media/S02.png`……并填回 `episode.json` 的 `scenes[i].media` 字段（图生视频可直接填 `.mp4`）。",
        "",
    ]
    for idx, sc in enumerate(scenes, 1):
        sid = sc.get("id", f"S{idx:02d}")
        full_prompt = assemble_prompt(sc, char_bible, style_prompt)
        tag = "【重点：建议生成图后转 5s 图生视频】" if sc.get("i2v_recommended") else "【9:16 静态插画 + 自动运镜即可】"
        prompt_md += [
            f"### {sid} · {sc.get('stage', '')} {tag}",
            f"- **中文画面描述**：{sc.get('visual_desc', '')}",
            f"- **运镜与声音设计**：运镜 `{sc.get('motion', 'auto')}` ｜ 环境音 `{sc.get('ambience', '无')}` ｜ 音效 `{sc.get('sfx', '无')}`",
            "- **完整生图提示词（9:16 竖屏满画幅）**：",
            f"```text\n{full_prompt}\n```",
        ]
        if sc.get("i2v_recommended") and sc.get("i2v_motion_prompt"):
            prompt_md += [
                "- **图生视频运镜提示词（5 秒）**：",
                f"```text\n{sc['i2v_motion_prompt']}\n```",
            ]
        prompt_md.append("")
    prompts_path = out_dir / "image_prompts.md"
    prompts_path.write_text("\n".join(prompt_md), encoding="utf-8")

    # 4. Publish caption file
    caption_path = out_dir / "publish_caption.txt"
    caption_path.write_text((ep.get("publish_caption") or title_str).strip() + "\n", encoding="utf-8")

    print("制作包导出完成：")
    print(f"  - 纯净配音稿：{clean_path}（约 {total_chars} 字 / ~{est_sec} 秒）")
    print(f"  - 情绪导演稿：{directed_path}")
    print(f"  - AI 生图与图生视频提示词：{prompts_path}")
    print(f"  - 抖音发布文案：{caption_path}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        sys.exit(1)
