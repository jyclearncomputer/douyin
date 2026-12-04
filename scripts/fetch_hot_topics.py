#!/usr/bin/env python3
"""Fetch trending Douyin videos via official douyin-open-cli and generate a topic sheet + render config draft."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

DEFAULT_ACCENTS = ["#FBBF24", "#2DD4BF", "#60A5FA", "#C084FC", "#FB7185", "#34D399"]


def find_cli(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    found = shutil.which("douyin-open-cli")
    if found:
        return found
    fallback = Path.home() / ".local" / "bin" / "douyin-open-cli"
    if fallback.is_file():
        return str(fallback)
    raise FileNotFoundError("未找到 douyin-open-cli，请先按 docs/douyin-open-cli-guide.md 安装。")


def run_search(cli: str, keyword: str, publish_time: int, sort_type: int, count: int) -> list[dict]:
    cmd = [
        cli,
        "search",
        "video",
        "--keyword",
        keyword,
        "--publish-time",
        str(publish_time),
        "--sort-type",
        str(sort_type),
        "--count",
        str(count),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"search video 失败（关键词={keyword}）：{proc.stderr or proc.stdout}")
    payload = json.loads(proc.stdout)
    if not payload.get("ok"):
        raise RuntimeError(f"CLI 返回失败（关键词={keyword}）：{json.dumps(payload, ensure_ascii=False)}")
    body = payload.get("data", {})
    if body.get("err_no", 0) != 0:
        raise RuntimeError(f"接口业务错误（关键词={keyword}）：{body.get('err_msg')} log_id={body.get('log_id')}")
    items = body.get("data", {}).get("video_list") or []
    for it in items:
        it["_keyword"] = keyword
    return items


def format_likes(n: int) -> str:
    if n >= 10000:
        return f"{n / 10000:.1f}万 赞"
    return f"{n} 赞"


def clean_title(raw: str) -> str:
    # Strip hashtags and @mentions to create a clean base headline for editing
    text = re.sub(r"[#@]\S+", "", raw or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text or (raw or "").strip()[:36]


def summarize_text(item: dict) -> str:
    txt = (item.get("high_quality_text") or "").strip()
    if txt:
        txt = re.sub(r"\s+", " ", txt)
        return txt[:46].rstrip("，。、 ") + ("…" if len(txt) > 46 else "")
    return f"近 7 天点赞 {format_likes(item.get('statistics', {}).get('digg_count', 0))}，请结合原视频看点补充原创点评。"


def download_cover(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp, open(dest, "wb") as out:
        out.write(resp.read())


def main() -> None:
    parser = argparse.ArgumentParser(
        description="调用官方 douyin-open-cli 按关键词拉取热门视频，输出选题报告与盘点视频配置草稿。"
    )
    parser.add_argument(
        "-k",
        "--keywords",
        nargs="+",
        required=True,
        help="一个或多个搜索关键词，例如：-k AI 科技",
    )
    parser.add_argument("--publish-time", type=int, default=7, choices=[0, 1, 7, 180], help="发布时间窗口：0不限/1一天/7七天/180半年")
    parser.add_argument("--sort-type", type=int, default=1, choices=[0, 1, 2], help="排序方式：0综合/1最多点赞/2最新")
    parser.add_argument("--count", type=int, default=10, help="每个关键词拉取条数（默认 10）")
    parser.add_argument("--top", type=int, default=4, help="写入配置草稿的条数（推荐 4 条）")
    parser.add_argument("--topic-label", default="", help="盘点栏目赛道名称（默认取首个关键词）")
    parser.add_argument("--out-dir", default="", help="输出目录（默认 output/run-YYYYMMDD-HHMMSS）")
    parser.add_argument("--download-covers", action="store_true", help="同时下载 Top N 封面图用于渲染")
    parser.add_argument("--cli", default=None, help="显式指定 douyin-open-cli 路径")
    args = parser.parse_args()

    cli = find_cli(args.cli)
    topic_label = args.topic_label or args.keywords[0]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = Path(args.out_dir) if args.out_dir else Path("output") / f"run-{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)

    dedup: dict[str, dict] = {}
    for kw in args.keywords:
        for v in run_search(cli, kw, args.publish_time, args.sort_type, args.count):
            vid = str(v.get("item_id", ""))
            if not vid:
                continue
            likes = int(v.get("statistics", {}).get("digg_count") or 0)
            if vid not in dedup or likes > int(dedup[vid].get("statistics", {}).get("digg_count") or 0):
                dedup[vid] = v

    ranked = sorted(
        dedup.values(),
        key=lambda x: int(x.get("statistics", {}).get("digg_count") or 0),
        reverse=True,
    )

    # 1. Save full structured candidate list
    topics_json = out_dir / "topics.json"
    topics_json.write_text(json.dumps(ranked, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2. Write Markdown topic sheet for fast human screening
    lines = [
        f"# 抖音热门选题单（{topic_label}）",
        "",
        f"- 采集时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- 关键词：{', '.join(args.keywords)}｜时间窗口：{args.publish_time} 天｜去重后共 {len(ranked)} 条",
        "",
        "| 序号 | 作品 ID | 创作者 | 点赞 | 时长(秒) | 原始标题 | 文本摘要 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for i, v in enumerate(ranked, 1):
        likes = int(v.get("statistics", {}).get("digg_count") or 0)
        dur = round(int(v.get("duration") or 0) / 1000.0, 1)
        title = (v.get("title") or "").replace("\n", " ").replace("|", "\\|")[:60]
        snippet = (v.get("high_quality_text") or "").replace("\n", " ").replace("|", "\\|")[:55]
        lines.append(f"| {i} | `{v.get('item_id')}` | {v.get('nickname', '')} | {format_likes(likes)} | {dur} | {title} | {snippet} |")

    report_md = out_dir / "topics_report.md"
    report_md.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 3. Generate digest_config.draft.json for Top N
    top_items = ranked[: args.top]
    config_items = []
    for idx, v in enumerate(top_items, 1):
        likes = int(v.get("statistics", {}).get("digg_count") or 0)
        cover_rel = out_dir / "covers" / f"cover_{idx}.jpg"
        if args.download_covers and v.get("cover"):
            download_cover(v["cover"], cover_rel)
        config_items.append(
            {
                "rank": f"TOP {idx:02d}",
                "accent": DEFAULT_ACCENTS[(idx - 1) % len(DEFAULT_ACCENTS)],
                "likes": format_likes(likes),
                "tag": f"{v.get('_keyword', topic_label)} 热门",
                "author": f"@{v.get('nickname', '未知创作者')}",
                "title": clean_title(v.get("title", ""))[:24],
                "summary": summarize_text(v),
                "cover": str(cover_rel),
                "source_item_id": str(v.get("item_id", "")),
            }
        )

    draft_cfg = {
        "theme": "cyber_dark",
        "badge": f"DOUYIN WEEKLY  ·  {topic_label} 热门速览",
        "intro_title_line1": f"本周抖音 {topic_label}",
        "intro_title_line2": f"高赞热门 TOP {len(config_items)}",
        "intro_subtitle": "基于抖音开放 CLI 近期高赞数据精选",
        "intro_footer": f"滑走别急 · 20 秒看完近期高赞 {topic_label} 热点",
        "outro_badge": f"WEEKLY RECAP  ·  {topic_label} 热榜",
        "outro_title": f"本期 TOP {len(config_items)} 一览",
        "outro_cta": f"你最关注哪一条 {topic_label} 热点？",
        "outro_note": "数据来源：抖音开放平台官方 CLI · 仅作热点盘点参考",
        "durations": {"intro": 2.8, "item": 4.2, "outro": 2.8, "transition": 0.45},
        "items": config_items,
    }
    draft_path = out_dir / "digest_config.draft.json"
    draft_path.write_text(json.dumps(draft_cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"已抓取 {len(ranked)} 条去重热门视频：")
    print(f"  - 选题报告：{report_md}")
    print(f"  - 原始数据：{topics_json}")
    print(f"  - 渲染草稿：{draft_path}")
    print("提示：请人工润色 digest_config.draft.json 中的标题、标签与原创看点后再执行 render_digest_video.py。")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        sys.exit(1)
