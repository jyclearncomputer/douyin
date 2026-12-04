#!/usr/bin/env python3
"""Deconstruct benchmark viral Douyin videos (metrics, visual/text script, top comments) to generate original clone blueprints."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path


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


def run_cli_json(cli: str, args: list[str]) -> dict:
    proc = subprocess.run([cli, *args], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"命令失败：{' '.join(args)}\n{proc.stderr or proc.stdout}")
    return json.loads(proc.stdout)


def extract_video_detail(cli: str, video_id: str) -> dict:
    res = run_cli_json(cli, ["video", "get", "--video-id", str(video_id)])
    if not res.get("ok"):
        return {}
    vmap = res.get("data", {}).get("data", {}).get("VideoInfo") or {}
    return vmap.get(str(video_id)) or (next(iter(vmap.values())) if vmap else {})


def extract_video_text(cli: str, video_id: str) -> str:
    res = run_cli_json(cli, ["video", "text", "--video-id", str(video_id)])
    if not res.get("ok"):
        return ""
    return (res.get("data", {}).get("data", {}).get("high_quality_text") or "").strip()


def extract_comments(cli: str, video_id: str, page_size: int) -> tuple[int, list[dict]]:
    res = run_cli_json(cli, ["comment", "list", "--video-id", str(video_id), "--page-size", str(page_size)])
    if not res.get("ok"):
        return 0, []
    data = res.get("data", {})
    # Handle both direct result wrapper and http_responses body wrapper
    body = None
    if isinstance(data.get("result"), dict):
        body = data["result"]
    elif isinstance(data.get("http_responses"), list) and data["http_responses"]:
        body = data["http_responses"][0].get("body")
    else:
        body = data
    inner = (body or {}).get("data") or {}
    total = int(inner.get("total") or 0)
    comments = inner.get("comments") or []
    return total, comments


def split_visual_and_script(raw_text: str) -> tuple[list[str], list[str]]:
    """Separate frame/image descriptions from spoken/caption lines and drop internal image URLs."""
    visual_clues: list[str] = []
    script_lines: list[str] = []
    visual_prefixes = ("图片显示", "画面显示", "画面中", "画面左侧", "画面右侧", "视频画面", "封面显示")
    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if re.match(r"^https?://", line):
            continue
        if (
            any(line.startswith(prefix) for prefix in visual_prefixes)
            or "对应文本中" in line
            or bool(re.match(r"^[\u4e00-\u9fa5]{1,8}(场景|内|门口|走廊)[,，]", line))
        ):
            visual_clues.append(line)
        else:
            script_lines.append(line)
    return visual_clues, script_lines


def diagnose_engines(digg: int, comment: int, collect: int, share: int) -> tuple[dict[str, float], list[str], list[str]]:
    base = max(1, digg)
    ratios = {
        "collect_rate": round(collect * 100.0 / base, 2),
        "comment_rate": round(comment * 100.0 / base, 2),
        "share_rate": round(share * 100.0 / base, 2),
    }
    engines: list[str] = []
    tactics: list[str] = []

    if ratios["collect_rate"] >= 15.0:
        engines.append("强实用 / 收藏工具型引擎（藏赞比高）")
        tactics.append("同款重点：保留「拿来即用模板/步骤清单/参数对比」结构，确保画面清晰便于观众截图收藏。")
    if ratios["share_rate"] >= 15.0:
        engines.append("强社交货币 / 转发扩散引擎（转赞比高）")
        tactics.append("同款重点：放大「惊人反差现场 / 替观众嘴替 / 帮朋友避坑」的分享动机。")
    if ratios["comment_rate"] >= 3.0:
        engines.append("强情绪共鸣 / 争议互动引擎（评赞比高）")
        tactics.append("同款重点：在前 3 秒与结尾保留槽点、立场对比或具体二选一提问，激发评论表达欲。")
    if not engines:
        engines.append("感官爽点 / 完播驱动型引擎（高赞为主）")
        tactics.append("同款重点：重点打磨前 3 秒视觉冲击力、冲突台词与 3～4 秒一次的紧凑切镜节奏。")

    return ratios, engines, tactics


def classify_comment_signals(comments: list[dict]) -> dict[str, list[dict]]:
    sorted_c = sorted(comments, key=lambda c: int(c.get("digg_count") or 0), reverse=True)
    questions = [c for c in sorted_c if any(k in (c.get("text") or "") for k in ("?", "？", "怎么", "如何", "求", "哪里", "能不能", "为啥", "为什么"))]
    mentions = [c for c in sorted_c if "@" in (c.get("text") or "")]
    return {
        "top": sorted_c[:10],
        "questions": questions[:6],
        "mentions": mentions[:5],
    }


def fmt_num(n: int) -> str:
    if n >= 10000:
        return f"{n / 10000:.2f}万（{n}）"
    return str(n)


def analyze_one(cli: str, video_id: str, comment_count: int, out_dir: Path) -> Path:
    detail = extract_video_detail(cli, video_id)
    item_info = detail.get("ItemInfo") or {}
    base_info = item_info.get("BaseInfo") or {}
    stats = item_info.get("StatisticsInfo") or {}

    title = (base_info.get("Desc") or base_info.get("Caption") or "").strip()
    create_ts = int(base_info.get("CreateTime") or 0)
    create_str = datetime.fromtimestamp(create_ts).strftime("%Y-%m-%d %H:%M") if create_ts else "未知"

    digg = int(stats.get("DiggCountI64") or 0)
    comment_total_stat = int(stats.get("CommentCountI64") or 0)
    collect = int(stats.get("CollectCount") or 0)
    share = int(stats.get("ShareCountI64") or 0)

    # Best-effort creator nickname from RelatedUserInfo if present
    author_name = "未知（可在 search 结果中核对）"
    rel_users = detail.get("RelatedUserInfo") or {}
    if isinstance(rel_users, dict) and rel_users:
        first_u = next(iter(rel_users.values()))
        nick = (first_u.get("BaseInfo") or {}).get("Nickname")
        if nick:
            author_name = nick

    raw_text = extract_video_text(cli, video_id)
    visual_clues, script_lines = split_visual_and_script(raw_text)
    comment_total_api, comments = extract_comments(cli, video_id, comment_count)
    comment_total = max(comment_total_stat, comment_total_api)

    ratios, engines, tactics = diagnose_engines(digg, comment_total, collect, share)
    signals = classify_comment_signals(comments)

    # Opening hook heuristic: first 1-2 non-empty script lines
    opening_hook = " / ".join(script_lines[:2])[:140] if script_lines else title[:100]

    # Save structured JSON snapshot
    snapshot = {
        "video_id": str(video_id),
        "analyzed_at": datetime.now().isoformat(timespec="seconds"),
        "title": title,
        "create_time": create_str,
        "author_hint": author_name,
        "stats": {
            "digg": digg,
            "comment": comment_total,
            "collect": collect,
            "share": share,
        },
        "ratios_percent": ratios,
        "diagnosed_engines": engines,
        "visual_clues": visual_clues,
        "script_lines": script_lines,
        "top_comments": [
            {
                "cid": c.get("cid"),
                "digg_count": int(c.get("digg_count") or 0),
                "text": c.get("text") or "",
            }
            for c in signals["top"]
        ],
    }
    json_path = out_dir / f"analysis_{video_id}.json"
    json_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    # Generate Markdown deconstruction & clone-and-adapt report
    md_lines = [
        f"# 爆款逆向拆解与同款复刻工单（`{video_id}`）",
        "",
        f"> 采集时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}｜目标：**拆解制作思路与爆款原因 → 换题材制作 100% 原创同款（而非总结原视频）**",
        "",
        "## 一、数据与爆款引擎诊断",
        "",
        f"- **原始标题 / 文案**：{title or '（无）'}",
        f"- **发布时间**：{create_str}",
        f"- **四维互动数据**：点赞 `{fmt_num(digg)}` · 评论 `{fmt_num(comment_total)}` · 收藏 `{fmt_num(collect)}` · 分享 `{fmt_num(share)}`",
        f"- **关键互动比**：藏/赞 `{ratios['collect_rate']}%` · 评/赞 `{ratios['comment_rate']}%` · 转/赞 `{ratios['share_rate']}%`",
        "- **自动诊断起量引擎**：",
    ]
    for e in engines:
        md_lines.append(f"  - {e}")
    md_lines.append("- **同款复刻侧重点**：")
    for t in tactics:
        md_lines.append(f"  - {t}")

    md_lines += [
        "",
        "## 二、画面与文案结构拆解（来自官方 `video text`）",
        "",
        f"### 1. 疑似前 3 秒开场钩子",
        f"> {opening_hook or '（接口未返回正文，请结合原视频实看补充）'}",
        "",
        "### 2. 画面构图 / 视觉线索",
    ]
    if visual_clues:
        for vc in visual_clues:
            md_lines.append(f"- {vc}")
    else:
        md_lines.append("- （接口未返回帧描述，可补充该视频的景别、背景、花字排版与镜头节奏）")

    md_lines += ["", "### 3. 正文 / 口播分段原文（供拆解叙事骨架，切勿照抄）"]
    if script_lines:
        for idx, sl in enumerate(script_lines[:20], 1):
            md_lines.append(f"{idx}. {sl}")
        if len(script_lines) > 20:
            md_lines.append(f"...（其余 {len(script_lines) - 20} 段见 `analysis_{video_id}.json`）")
    else:
        md_lines.append("- （无文本返回）")

    md_lines += [
        "",
        "## 三、评论区反推：为什么观众互动 & 下一条爆款痛点",
        "",
        "### 高赞热评 Top 10",
        "",
        "| 排名 | 点赞 | 评论内容（提炼情绪/共鸣/需求） |",
        "| --- | --- | --- |",
    ]
    if signals["top"]:
        for idx, c in enumerate(signals["top"], 1):
            ct = (c.get("text") or "").replace("\n", " ").replace("|", "\\|")[:120]
            md_lines.append(f"| {idx} | {int(c.get('digg_count') or 0)} | {ct} |")
    else:
        md_lines.append("| - | - | （未获取到评论或评论为空） |")

    if signals["questions"]:
        md_lines += ["", "### 评论区高频提问 / 衍生痛点（可直接改造成下一条爆款开头钩子）"]
        for q in signals["questions"]:
            qt = (q.get("text") or "").replace("\n", " ")[:120]
            md_lines.append(f"- （{int(q.get('digg_count') or 0)} 赞）{qt}")

    if signals["mentions"]:
        md_lines += ["", "### 评论区 `@` 互动行为（如 `@豆包` 抄文本、艾特好友看）"]
        for m in signals["mentions"]:
            mt = (m.get("text") or "").replace("\n", " ")[:100]
            md_lines.append(f"- （{int(m.get('digg_count') or 0)} 赞）{mt}")

    md_lines += [
        "",
        "## 四、同款原创复刻蓝图（请填写后投入制作）",
        "",
        "1. **抽象爆款公式（去掉原题材名词）**：`[开头钩子结构] + [中段核心结构] + [反转/干货高潮] + [结尾互动引导]`",
        "2. **变量替换（至少替换 2 项，确保 100% 原创）**：",
        "   - 替换场景 / 选题：`[填写你的新选题]`",
        "   - 替换目标人群：`[填写你的受众]`",
        "   - 升级信息增量：`[比对标更直观的对比 / 更短的步骤 / 直接回应热评痛点]`",
        "3. **我的同款新标题与黄金 3 秒**：`[填写 ≤ 16 字强钩子]`",
        "4. **原创制作路径**：",
        f"   - 若复刻高收藏卡片/模板/观点类：编辑同目录下的 `clone_cards_{video_id}.draft.json`，运行 `python3 scripts/render_original_cards.py` 一键生成 100% 原创 9:16 竖屏成片。",
        "   - 若复刻实测/口播/AIGC 短剧类：按 `templates/script-templates.md` 写出原创分镜与台词后剪辑导出。",
    ]

    md_path = out_dir / f"deconstruction_{video_id}.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    # Also write a clean original-cards clone skeleton JSON ready to customize
    draft_cards = {
        "theme": "cyber_dark",
        "meta_note": f"基于对标样本 {video_id} 的爆款机制生成的原创同款草稿（请替换为你的原创主题与文案）",
        "durations": {"transition": 0.4},
        "slides": [
            {
                "type": "hook",
                "duration": 3.0,
                "badge": "干货同款复刻 · 建议先收藏",
                "title_line1": "别再用低效老办法做 [你的新场景] 了",
                "title_line2": "这套直接照抄的高阶公式",
                "subtitle": "30 秒看懂普通做法 vs 高手写法的真正差距",
                "footer": "先点赞收藏 · 结尾附完整可抄模板",
            },
            {
                "type": "compare",
                "duration": 4.8,
                "badge": "STEP 01 · 核心反差对比",
                "title": "为什么你的结果总像套话？",
                "bad_label": "❌ 大多数人的普通写法",
                "bad_text": "在这里填大多数人常犯的空泛错误写法，戳中受众自嘲共鸣。",
                "good_label": "✅ 高赞爆款同款结构写法",
                "good_text": "在这里填带明确约束条件、结构化维度与量化留白的高阶写法。",
            },
            {
                "type": "template",
                "duration": 6.0,
                "badge": "STEP 02 · 直接照抄模板（建议截图）",
                "title": "[你的新场景] 完整实操公式",
                "accent": "#2DD4BF",
                "blocks": [
                    {"label": "1. 明确前提与禁令", "body": "严禁流水账与空泛套话，只保留最体现价值的 3 个核心结果。"},
                    {"label": "2. 固定结构框架", "body": "按「当时难题 → 关键动作 → 实际业务结果」逐条拆透。"},
                    {"label": "3. 标出量化留白", "body": "没写数字的地方标出需补充的真实数据位，拒绝凭空编造。"},
                ],
            },
            {
                "type": "points",
                "duration": 4.5,
                "badge": "STEP 03 · 落地必看 3 个避坑点",
                "title": "照抄前记住这 3 件事",
                "points": [
                    {"title": "不要直接生搬硬套", "desc": "先把你最核心的 1～2 条真实经历或数据填进去，效果立竿见影。"},
                    {"title": "控制语气去官腔", "desc": "要求输出像当面汇报一样简短有力，删掉形容词堆砌。"},
                    {"title": "补充反推亮点", "desc": "结尾加 1 条下一步行动方案，瞬间拉高专业度。"},
                ],
            },
            {
                "type": "cta",
                "duration": 3.0,
                "badge": "收藏备用 · 持续更新同款干货",
                "title": "这套模板对你有帮助吗？",
                "subtitle": "把你最头疼的具体场景打在评论区，点赞最高的我下期直接做成可抄模板！",
                "footer": "原创实操整理 · 建议截图保存",
            },
        ],
    }
    cards_path = out_dir / f"clone_cards_{video_id}.draft.json"
    cards_path.write_text(json.dumps(draft_cards, ensure_ascii=False, indent=2), encoding="utf-8")

    return md_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="逆向拆解抖音对标爆款视频（互动比诊断 + 画面/正文脚本 + 高赞热评），生成同款原创复刻工单与卡片草稿。"
    )
    parser.add_argument("--video-id", nargs="*", default=[], help="一个或多个对标作品 ID")
    parser.add_argument("--from-topics", default="", help="可选：从 fetch_hot_topics.py 生成的 topics.json 读取前 N 条")
    parser.add_argument("--top", type=int, default=3, help="配合 --from-topics 时拆解前几条（默认 3）")
    parser.add_argument("--comments", type=int, default=20, help="每个视频抓取的高赞评论条数（1-50，默认 20）")
    parser.add_argument("--out-dir", default="", help="输出目录（默认 output/analyze-YYYYMMDD-HHMMSS）")
    parser.add_argument("--cli", default=None, help="显式指定 douyin-open-cli 路径")
    args = parser.parse_args()

    ids = [str(v).strip() for v in args.video_id if str(v).strip()]
    if args.from_topics:
        raw = json.loads(Path(args.from_topics).read_text(encoding="utf-8"))
        for item in raw[: args.top]:
            vid = str(item.get("item_id") or "").strip()
            if vid and vid not in ids:
                ids.append(vid)

    if not ids:
        raise ValueError("请通过 --video-id 或 --from-topics 提供至少一个对标作品 ID。")

    cli = find_cli(args.cli)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = Path(args.out_dir) if args.out_dir else Path("output") / f"analyze-{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)

    for vid in ids:
        print(f"正在逆向拆解作品 {vid} ...")
        md_path = analyze_one(cli, vid, max(1, min(50, args.comments)), out_dir)
        print(f"  - 拆解工单：{md_path}")
        print(f"  - 原创同款草稿：{out_dir / f'clone_cards_{vid}.draft.json'}")

    print("\n下一步：阅读拆解工单中的制作思路与高赞热评，替换你的全新题材编辑草稿，再用 scripts/render_original_cards.py 生成 100% 原创同款短视频。")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        sys.exit(1)
