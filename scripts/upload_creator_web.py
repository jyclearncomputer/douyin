#!/usr/bin/env python3
"""Local Playwright uploader for Douyin Creator Center (https://creator.douyin.com).

Designed to run directly on the user's OWN computer (macOS / Windows / Linux) using their
real local network & local Chrome/Edge browser session:
- Supports persistent local Chrome profile (`~/.douyin-creator-profile`, log in once and reuse)
  OR attaching to an already-open Chrome via `--cdp-url http://127.0.0.1:9222`
- Automatically uploads local MP4/MOV video, fills short title + description + clickable hashtags,
  uploads custom 9:16 cover image, selects visibility, and optionally marks AI-generated disclosure
- Safe by default: fills out the entire form and leaves the browser open for visual review before
  clicking Publish (pass `--auto-publish` with interactive confirmation for one-click submission)
- Never bypasses login, 2FA, or CAPTCHAs; pauses cleanly in the visible window if Douyin asks for
  manual verification
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

UPLOAD_URL = "https://creator.douyin.com/creator-micro/content/upload"

VISIBILITY_LABELS = {
    "public": ("公开", "所有人可见"),
    "friends": ("好友可见", "互相关注的朋友可见"),
    "private": ("私密", "仅自己可见"),
}


def probe_video(video_path: Path) -> str:
    if not shutil.which("ffprobe"):
        return "未安装 ffprobe（跳过编码检测）"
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
        return "ffprobe 解析失败"
    info = json.loads(proc.stdout)
    dur = float(info.get("format", {}).get("duration") or 0)
    v_str = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    a_str = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    audio_desc = a_str.get("codec_name") if a_str else "无音轨"
    return f"{dur:.2f} 秒 | {v_str.get('width', '?')}x{v_str.get('height', '?')} ({v_str.get('codec_name', '?')}) | 音频: {audio_desc}"


def split_caption_and_tags(full_text: str) -> tuple[str, list[str]]:
    """Split body prose from trailing #hashtags so hashtags can be entered as real Douyin topics."""
    tags = re.findall(r"#([^\s#]+)", full_text)
    body = re.sub(r"\s*#[^\s#]+", "", full_text).strip()
    return body, tags


def wait_for_upload_input(page, timeout_sec: int = 300):
    """Wait until the user is logged in and the video file input is ready on the upload page."""
    deadline = time.time() + timeout_sec
    notified_login = False
    while time.time() < deadline:
        url = page.url or ""
        # Check if an mp4/video file input is present on the page
        file_inputs = page.locator('input[type="file"]')
        count = file_inputs.count()
        if "/content/upload" in url and count > 0:
            for idx in range(count):
                accept = (file_inputs.nth(idx).get_attribute("accept") or "").lower()
                if "video" in accept or "mp4" in accept or accept == "":
                    return file_inputs.nth(idx)
        if not notified_login and ("/content/upload" not in url or count == 0):
            print("\n请在弹出的本地浏览器窗口中完成抖音创作者中心登录（扫码 / 短信验证均可）。")
            print("登录成功进入上传页后脚本会自动接管，最长等待 5 分钟...")
            notified_login = True
        if "/creator-micro/home" in url:
            page.goto(UPLOAD_URL, wait_until="domcontentloaded")
        time.sleep(2.0)
    raise TimeoutError("等待登录或上传入口超时（300 秒）。请在本地浏览器完成登录后重试。")


def fill_title_and_caption(page, short_title: str, body: str, tags: list[str]) -> None:
    """Fill Douyin's short title field (if present) and rich description editor with #hashtags."""
    # 1. Optional 30-char short title input
    if short_title:
        title_selectors = [
            'input[placeholder*="作品标题"]',
            'input[placeholder*="填写作品标题"]',
            'input[placeholder*="标题"]',
        ]
        for sel in title_selectors:
            loc = page.locator(sel).first
            if loc.count() > 0 and loc.is_visible():
                loc.click()
                loc.fill(short_title[:30])
                print(f"  ✓ 已填写作品标题：{short_title[:30]}")
                break

    # 2. Main caption / description contenteditable area
    editor_selectors = [
        '.zone-container[contenteditable="true"]',
        'div.ace-line',
        'div[data-placeholder*="作品简介"]',
        'div[contenteditable="true"]',
    ]
    editor = None
    for sel in editor_selectors:
        loc = page.locator(sel).first
        if loc.count() > 0 and loc.is_visible():
            editor = loc
            break

    if editor is None:
        print("  ⚠️ 未自动定位到简介输入框，请在打开的浏览器窗口中手动粘贴文案。")
        return

    editor.click()
    time.sleep(0.3)
    # Clear any auto-filled filename text cleanly
    modifier = "Meta" if sys.platform == "darwin" else "Control"
    page.keyboard.press(f"{modifier}+A")
    page.keyboard.press("Backspace")
    time.sleep(0.2)

    if body:
        page.keyboard.insert_text(body)
        time.sleep(0.3)

    # Type hashtags cleanly so Douyin resolves each into a native topic pill
    for tag in tags:
        page.keyboard.type(f" #{tag}", delay=25)
        time.sleep(0.6)
        page.keyboard.press("Enter")
        time.sleep(0.25)

    print(f"  ✓ 已填写完整文案与 {len(tags)} 个话题标签")


def try_upload_cover(page, cover_path: Path) -> None:
    """Attempt to open Douyin Creator Center's vertical cover uploader and upload custom cover."""
    try:
        cover_triggers = [
            page.get_by_text("选择封面", exact=False).first,
            page.get_by_text("设置封面", exact=False).first,
            page.get_by_text("编辑封面", exact=False).first,
            page.get_by_text("上传封面", exact=False).first,
        ]
        clicked = False
        for trig in cover_triggers:
            if trig.count() > 0 and trig.is_visible():
                trig.click()
                clicked = True
                time.sleep(1.2)
                break
        if not clicked:
            print("  ⚠️ 未找到封面设置按钮，请在浏览器窗口中手动选择封面：", cover_path)
            return

        # Click "上传封面" tab inside the cover modal if visible
        up_tab = page.get_by_text("上传封面", exact=False).first
        if up_tab.count() > 0 and up_tab.is_visible():
            up_tab.click()
            time.sleep(0.8)

        img_inputs = page.locator('input[type="file"][accept*="image"]')
        if img_inputs.count() > 0:
            img_inputs.last.set_input_files(str(cover_path))
            time.sleep(2.0)
            for btn_text in ("完成", "确认", "确定"):
                btn = page.get_by_role("button", name=btn_text).last
                if btn.count() > 0 and btn.is_visible():
                    btn.click()
                    time.sleep(1.0)
                    print(f"  ✓ 已自动上传自定义封面：{cover_path.name}")
                    return
            print(f"  ℹ️ 已载入封面 {cover_path.name}，如弹窗仍打开请在浏览器中点击「完成」确认裁剪。")
        else:
            print(f"  ⚠️ 封面弹窗结构可能已更新，请在浏览器中手动上传封面：{cover_path}")
    except Exception as exc:
        print(f"  ⚠️ 自动上传封面时遇到页面差异（{exc}），请在浏览器窗口中手动选择封面：{cover_path}")


def try_set_visibility_and_ai(page, visibility: str, ai_generated: bool) -> None:
    """Best-effort selection of visibility and official AI content self-declaration."""
    primary_label, alt_label = VISIBILITY_LABELS[visibility]
    try:
        for lbl in (alt_label, primary_label):
            el = page.get_by_text(lbl, exact=False).first
            if el.count() > 0 and el.is_visible():
                el.click()
                time.sleep(0.3)
                print(f"  ✓ 已选择可见范围：{alt_label}")
                break
    except Exception:
        print(f"  ⚠️ 请在浏览器窗口中手动核对可见范围：{alt_label}")

    if ai_generated:
        try:
            decl = page.get_by_text("自主声明", exact=False).first
            if decl.count() > 0 and decl.is_visible():
                decl.scroll_into_view_if_needed()
            for ai_txt in ("内容由AI生成", "由AI生成", "AI生成"):
                el = page.get_by_text(ai_txt, exact=False).first
                if el.count() > 0 and el.is_visible():
                    el.click()
                    time.sleep(0.3)
                    print(f"  ✓ 已勾选自主声明：{ai_txt}")
                    break
        except Exception:
            print("  ⚠️ 请在浏览器窗口中手动确认「自主声明 → 内容由AI生成」。")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="本地浏览器（Playwright）抖音创作者中心自动上传工具：复用你本地电脑的 Chrome 登录态与真实网络，自动填单传片传封面，默认留待人工最后一眼确认发布。"
    )
    parser.add_argument("--video", required=True, help="本地视频文件路径（MP4/MOV）")
    parser.add_argument("--cover", default="", help="可选：本地自定义封面图片路径（9:16 PNG/JPG）")
    parser.add_argument("--short-title", default="", help="可选：30 字以内作品主标题（如不填则留空或仅填下方简介）")
    parser.add_argument("--title", default="", help="视频完整文案（含 #话题）")
    parser.add_argument("--title-file", default="", help="从 UTF-8 文本文件读取完整文案（与 --title 二选一）")
    parser.add_argument(
        "--visibility",
        default="private",
        choices=["private", "friends", "public"],
        help="可见范围（默认 private=仅自己可见，确认满意再公开）",
    )
    parser.add_argument("--ai-generated", action="store_true", help="自动尝试勾选平台「自主声明：内容由AI生成」")
    parser.add_argument(
        "--profile-dir",
        default=str(Path.home() / ".douyin-creator-profile"),
        help="本地持久化浏览器配置目录（首次扫码登录后自动记住登录态，默认 ~/.douyin-creator-profile）",
    )
    parser.add_argument(
        "--cdp-url",
        default="",
        help="可选：直接附着到你本机已开启调试端口的 Chrome（例如 http://127.0.0.1:9222）",
    )
    parser.add_argument(
        "--browser-channel",
        default="chrome",
        choices=["chrome", "msedge", "chromium"],
        help="本地启动的浏览器类型（默认 chrome，未安装时自动回退内置 chromium）",
    )
    parser.add_argument(
        "--auto-publish",
        action="store_true",
        help="填单完成后自动点击「发布」（需终端输入 YES 二次确认；默认不自动点击，留待你在浏览器亲手确认）",
    )
    parser.add_argument("--dry-run", action="store_true", help="仅核对本地文件与参数，不启动浏览器")
    args = parser.parse_args()

    video_path = Path(args.video).resolve()
    if not video_path.is_file():
        raise FileNotFoundError(f"视频文件不存在：{video_path}")

    cover_path = Path(args.cover).resolve() if args.cover else None
    if cover_path and not cover_path.is_file():
        raise FileNotFoundError(f"封面文件不存在：{cover_path}")

    if args.title and args.title_file:
        raise ValueError("--title 与 --title-file 不能同时指定。")
    full_caption = Path(args.title_file).read_text(encoding="utf-8").strip() if args.title_file else args.title.strip()
    if not full_caption:
        raise ValueError("必须通过 --title 或 --title-file 提供非空文案。")

    body, tags = split_caption_and_tags(full_caption)
    _, vis_label = VISIBILITY_LABELS[args.visibility]

    print("=== 抖音创作者中心（本地浏览器）投稿方案核对 ===")
    print(f"成片视频：{video_path.name}（{video_path.stat().st_size / (1024 * 1024):.2f} MB）")
    print(f"视频参数：{probe_video(video_path)}")
    print(f"自定义封面：{cover_path.name if cover_path else '无（使用平台默认抽帧）'}")
    if args.short_title:
        print(f"短标题：{args.short_title[:30]}")
    print(f"正文文案：{body}")
    print(f"话题标签：{' '.join('#' + t for t in tags) if tags else '无'}")
    print(f"可见范围：{vis_label}")
    print(f"AI 自主声明：{'尝试自动勾选' if args.ai_generated else '未自动勾选（请按需在页面手动选择）'}")
    print(f"运行模式：{'附着本机 CDP (' + args.cdp_url + ')' if args.cdp_url else '本机持久化浏览器 (' + args.profile_dir + ')'}")
    print(f"发布策略：{'自动点击发布（需输入 YES 确认）' if args.auto_publish else '填好表单后暂停，由你在浏览器窗口核对后亲手点击发布'}")
    print("================================================")

    if args.dry_run:
        print("当前为 --dry-run 预演模式，未启动浏览器。")
        return

    if args.auto_publish:
        confirm = input("已开启 --auto-publish，确认填完后直接提交发布吗？请输入 YES 继续：").strip()
        if confirm != "YES":
            print("已取消自动发布，退出。")
            return

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "未安装 playwright。请在本机运行：\n"
            "  pip install playwright\n"
            "  playwright install chromium"
        ) from exc

    with sync_playwright() as p:
        attached = False
        if args.cdp_url:
            print(f"1/5 连接本机浏览器 CDP：{args.cdp_url} ...")
            browser = p.chromium.connect_over_cdp(args.cdp_url)
            context = browser.contexts[0] if browser.contexts else browser.new_context()
            page = context.new_page()
            attached = True
        else:
            profile_path = Path(args.profile_dir).expanduser().resolve()
            profile_path.mkdir(parents=True, exist_ok=True)
            print(f"1/5 启动本机可见浏览器（登录态目录：{profile_path}）...")
            launch_kwargs = {
                "user_data_dir": str(profile_path),
                "headless": False,
                "viewport": {"width": 1360, "height": 900},
                "args": ["--disable-blink-features=AutomationControlled"],
            }
            context = None
            if args.browser_channel in ("chrome", "msedge"):
                try:
                    context = p.chromium.launch_persistent_context(channel=args.browser_channel, **launch_kwargs)
                except Exception:
                    print(f"  ℹ️ 未检测到本机 {args.browser_channel}，回退使用 Playwright 内置 Chromium。")
            if context is None:
                context = p.chromium.launch_persistent_context(**launch_kwargs)
            page = context.pages[0] if context.pages else context.new_page()

        try:
            print("2/5 打开抖音创作者中心上传页...")
            page.goto(UPLOAD_URL, wait_until="domcontentloaded")
            file_input = wait_for_upload_input(page, timeout_sec=300)

            print(f"3/5 正在上传视频：{video_path.name} ...")
            file_input.set_input_files(str(video_path))

            # Wait for publish editor form to appear (typically 3-20s depending on file size)
            print("    等待视频上传与编辑表单加载...")
            editor_ready = False
            for _ in range(90):
                if (
                    page.locator('button:has-text("发布")').count() > 0
                    or page.locator('[contenteditable="true"]').count() > 0
                ):
                    editor_ready = True
                    break
                time.sleep(2.0)

            if not editor_ready:
                print("⚠️ 编辑表单加载超时，请在浏览器窗口查看当前上传进度。")
            else:
                time.sleep(1.5)
                print("4/5 自动填写文案、话题、封面与可见范围...")
                fill_title_and_caption(page, args.short_title.strip(), body, tags)
                if cover_path:
                    try_upload_cover(page, cover_path)
                try_set_visibility_and_ai(page, args.visibility, args.ai_generated)

            # Wait until upload finishes (check if "重新上传" appears or progress disappears)
            print("5/5 表单填写完毕！请等待页面上的视频上传进度到达 100%。")
            if args.auto_publish:
                print("    正在等待上传完成并自动点击「发布」...")
                for _ in range(90):
                    pub_btn = page.get_by_role("button", name="发布", exact=True).last
                    if pub_btn.count() > 0 and pub_btn.is_visible() and pub_btn.is_enabled():
                        # Check if uploading indicator text is gone
                        uploading = page.get_by_text("上传中", exact=False).count()
                        if uploading == 0:
                            pub_btn.click()
                            print("  ✓ 已点击「发布」，请观察页面确认是否跳转到作品管理或提示发布成功。")
                            time.sleep(5.0)
                            break
                    time.sleep(2.0)
            else:
                print("    浏览器窗口保持打开：请肉眼核对封面、文案、话题、AI 自主声明与可见范围无误后，手动点击「发布」。")

            input("\n完成操作后按回车键关闭脚本（不会丢失已保存的登录态）...")
        finally:
            if not attached:
                context.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"错误：{exc}", file=sys.stderr)
        sys.exit(1)
