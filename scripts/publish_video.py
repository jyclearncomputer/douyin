#!/usr/bin/env python3
"""Safe Douyin video publisher wrapping douyin-open-cli with pre-flight checks and private-first defaults."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

VISIBILITY_MAP = {
    "private": (1, "仅自己可见"),
    "friends": (2, "好友可见"),
    "public": (0, "所有人可见"),
}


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


def probe_video(video_path: Path) -> str:
    if not shutil.which("ffprobe"):
        return "未安装 ffprobe，跳过流参数检测"
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return "ffprobe 无法解析视频信息"
    info = json.loads(proc.stdout)
    dur = float(info.get("format", {}).get("duration") or 0)
    v_str = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    a_str = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    audio_desc = a_str.get("codec_name") if a_str else "无音轨"
    return f"{dur:.2f} 秒 | {v_str.get('width', '?')}x{v_str.get('height', '?')} ({v_str.get('codec_name', '?')}) | 音频: {audio_desc}"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="安全封装 douyin-open-cli 投稿流程：先核对账号/排重/参数，默认仅预览，明确确认后再上传发布。"
    )
    parser.add_argument("--video", required=True, help="本地视频文件路径（MP4/MOV）")
    parser.add_argument("--cover", default="", help="可选：自定义封面图片路径（PNG/JPG/WEBP）")
    parser.add_argument("--title", default="", help="视频完整文案（含话题）")
    parser.add_argument("--title-file", default="", help="从 UTF-8 文本文件读取完整文案（与 --title 二选一）")
    parser.add_argument(
        "--visibility",
        default="private",
        choices=["private", "friends", "public"],
        help="可见范围（默认 private=仅自己可见）",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="执行真实上传与投稿（不传此参数时仅做本地核对与预演，不上传任何文件）",
    )
    parser.add_argument("--cli", default=None, help="显式指定 douyin-open-cli 路径")
    args = parser.parse_args()

    video_path = Path(args.video).resolve()
    if not video_path.is_file():
        raise FileNotFoundError(f"视频文件不存在：{video_path}")

    cover_path = Path(args.cover).resolve() if args.cover else None
    if cover_path and not cover_path.is_file():
        raise FileNotFoundError(f"封面文件不存在：{cover_path}")

    if args.title and args.title_file:
        raise ValueError("--title 与 --title-file 不能同时指定。")
    text = Path(args.title_file).read_text(encoding="utf-8").strip() if args.title_file else args.title.strip()
    if not text:
        raise ValueError("必须通过 --title 或 --title-file 提供非空文案。")

    cli = find_cli(args.cli)
    private_status, vis_label = VISIBILITY_MAP[args.visibility]

    # 0. Detect whether the installed douyin-open-cli version still provides video upload/publish
    video_help = subprocess.run([cli, "video", "--help"], capture_output=True, text=True).stdout
    cli_supports_publish = ("upload" in video_help) and ("publish" in video_help)
    if not cli_supports_publish:
        cli_ver = subprocess.run([cli, "--version"], capture_output=True, text=True).stdout.strip() or "当前版本"
        print(f"⚠️ 检测到本机 {cli_ver} 已下线命令行投稿命令（video upload / video publish）。")
        print("推荐改用本仓库新增的「本机浏览器自动投稿脚本」在你本地电脑完成上传：")
        print(
            f"  python3 scripts/upload_creator_web.py --video \"{video_path}\""
            + (f" --cover \"{cover_path}\"" if cover_path else "")
            + (f" --title-file \"{Path(args.title_file).resolve()}\"" if args.title_file else f" --title \"{text}\"")
            + f" --visibility {args.visibility}"
        )
        if args.execute:
            raise RuntimeError("当前 douyin-open-cli 版本不支持命令行投稿，请改用 scripts/upload_creator_web.py。")

    # 1. Verify login & optional profile
    status = run_cli_json(cli, ["auth", "status"])
    if not status.get("ok") or not status.get("data", {}).get("logged_in"):
        raise RuntimeError("当前未登录抖音开放 CLI，请先运行 douyin-open-cli auth login。")

    nickname = "已登录账号"
    unique_id = status.get("data", {}).get("open_id", "未知")[:12] + "..."
    user_help = subprocess.run([cli, "user", "--help"], capture_output=True, text=True).stdout
    if "profile" in user_help:
        try:
            profile = run_cli_json(cli, ["user", "profile"])
            uinfo = profile.get("data", {}).get("data", {}).get("UserInfo", {})
            nickname = uinfo.get("Nickname", nickname)
            unique_id = uinfo.get("UniqueId") or uinfo.get("ShortId") or unique_id
        except Exception:
            pass

    # 2. Check recent videos for duplicate awareness
    vlist = run_cli_json(cli, ["video", "list", "--count", "10"])
    awemes = vlist.get("data", {}).get("data", {}).get("AwemeList") or []
    dup_titles = [
        (a.get("ItemInfo", {}).get("BaseInfo", {}).get("Desc") or "")[:40]
        for a in awemes
        if text[:16] in (a.get("ItemInfo", {}).get("BaseInfo", {}).get("Desc") or "")
    ]

    print("=== 投稿方案核对 ===")
    print(f"目标账号：{nickname}（抖音号：{unique_id}）")
    print(f"成片文件：{video_path.name}（{video_path.stat().st_size / (1024 * 1024):.2f} MB）")
    print(f"视频参数：{probe_video(video_path)}")
    print(f"自定义封面：{cover_path.name if cover_path else '无（使用平台默认帧）'}")
    print(f"可见范围：{vis_label}（private_status={private_status}）")
    print(f"排重检查：近期已有 {len(awemes)} 条作品" + (f"；⚠️ 发现相似标题：{dup_titles}" if dup_titles else "，未发现明显重复"))
    print(f"最终文案：\n{text}")
    print("====================")

    if not args.execute:
        print("当前为安全预演模式（未上传或发布）。确认无误后加 --execute 执行正式投稿。")
        return

    confirm = input("确认按以上方案上传并投稿吗？请输入 YES 继续：").strip()
    if confirm != "YES":
        print("已取消投稿，未上传任何文件。")
        return

    print("1/3 上传视频中...")
    up_vid = run_cli_json(cli, ["video", "upload", "--file", str(video_path), "--yes"])
    if not up_vid.get("ok"):
        raise RuntimeError(f"视频上传失败：{json.dumps(up_vid, ensure_ascii=False)}")
    encrypted_vid = up_vid["data"]["video_id"]
    print("视频上传成功。")

    image_id = None
    if cover_path:
        print("2/3 上传自定义封面中...")
        up_img = run_cli_json(cli, ["video", "upload-image", "--file", str(cover_path), "--yes"])
        if not up_img.get("ok"):
            raise RuntimeError(f"封面上传失败（已上传视频，请勿盲目重复上传）：{json.dumps(up_img, ensure_ascii=False)}")
        image_id = up_img["data"]["image_id"]
        print("封面上传成功。")

    payload = {
        "video_id": encrypted_vid,
        "text": text,
        "private_status": private_status,
        "publish_way": 0,
    }
    if image_id:
        payload["custom_cover_image_url"] = image_id

    payload_file = video_path.parent / "publish_payload.tmp.json"
    payload_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    try:
        print("3/3 提交投稿中...")
        pub = run_cli_json(cli, ["video", "publish", "--data", f"@{payload_file}", "--yes"])
    finally:
        payload_file.unlink(missing_ok=True)

    result_data = pub.get("data", {}).get("result", {}).get("data", {})
    if pub.get("ok") and result_data.get("error_code") == 0:
        print(f"运行成功，投稿已提交！作品 ID：{result_data.get('video_id')}")
        print("提示：平台转码审核需要片刻；若设为「仅自己可见」，请在手机抖音 App「我 → 私密」核验效果。")
    else:
        raise RuntimeError(f"投稿接口返回异常，请先检查账号作品列表再决定下一步：{json.dumps(pub, ensure_ascii=False)}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        sys.exit(1)
