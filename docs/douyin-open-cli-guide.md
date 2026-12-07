# 抖音官方 CLI（`douyin-open-cli`）与本机浏览器自动投稿实操手册

本手册基于实测记录（涵盖 `douyin-open-cli` 从 `v1.0.4` 升级至 **`v1.0.12`** 后的实际变化），说明如何组合使用 **官方 CLI（只读查询与文案提取）** 与 **本机 Playwright 浏览器自动投稿脚本（`scripts/upload_creator_web.py`）**，跑通完整的选题、拆解与发布链路。

---

## ⚠️ 重要版本变更说明（`v1.0.12` 实测）

抖音官方客户端 `douyin-open-cli` 每 24 小时会自动检测并升级。实测升级至 **`v1.0.12`** 后，官方调整了命令范围：

- **当前 `v1.0.12` 保留命令（只读与鉴权）**：
  - `auth login` / `auth status` / `auth logout`（扫码登录、登录态检查、退出）
  - `video list`（查询自己已发布作品列表及数据）
  - `video text` / `video parse`（提取作品口播字幕与画面文本解析，非常适合拆解爆款结构）
  - `user favorites`（查询自己收藏的爆款样本作品）
  - `self update` / `help`
- **从 `v1.0.12` 起官方 CLI 已移除的命令**：
  - `video upload`、`video upload-image`、`video publish`（命令行投稿）
  - `search`、`comment`、`user profile` 等原早期实验性命令

> **应对方案**：
> 1. **爆款样本采集**：在抖音 App 中将同赛道爆款加入「收藏」，再用 `douyin-open-cli user favorites` + `video text` 提取完整文案与画面结构进行拆解；
> 2. **自动投稿发布**：统一改用本仓库新增的 **`scripts/upload_creator_web.py`** 在**你自己的本地电脑**复用本地 Chrome 登录态完成自动上传、填文案、设封面与发布（走你本地真实网络与浏览器环境，避免云端异地风控拦截）。

---

## 1. 官方 CLI 安装、登录与只读查询

### 安装与升级（macOS / Linux）

```sh
tmp_dir="$(mktemp -d)"
curl --fail --location --proto '=https' --proto-redir '=https' \
  'https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/install.sh' \
  --output "$tmp_dir/install.sh" &&
sh "$tmp_dir/install.sh"

export PATH="$HOME/.local/bin:$PATH"
douyin-open-cli --version
douyin-open-cli self update --check
```

Windows（PowerShell）参考官方指南：  
https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/douyin-open-cli-installation-guide.md

### 扫码登录与常用只读命令

```sh
# 扫码登录（交互终端）
douyin-open-cli auth login

# 查看当前登录态与权限
douyin-open-cli auth status

# 查看自己近期已发布作品列表（排重 & 复盘数据）
douyin-open-cli video list --count 10

# 查看自己收藏的爆款样本列表
douyin-open-cli user favorites --count 20

# 提取指定作品的画面线索与完整口播/字幕文案
douyin-open-cli video text --video-id <作品ID>
```

> **安全提醒**：切勿打印、截图或提交本地认证文件与 token 到 Git 仓库。

---

## 2. 本机浏览器自动投稿（推荐：`scripts/upload_creator_web.py`）

在你**自己的本地电脑**（macOS / Windows / Linux）上运行，直接调用本地 Chrome / Edge 打开官方 **[抖音创作者中心](https://creator.douyin.com)** 自动完成上传与填单。

### 安装依赖（仅首次）

```bash
pip install playwright
playwright install chromium   # 若本机已安装 Chrome/Edge，脚本会自动优先调用本机浏览器
```

### 方式 A：持久化本地浏览器配置目录（最省心，推荐）

首次运行时会弹出可见的本地 Chrome 窗口，你在窗口内扫码/短信登录一次抖音创作者中心，登录态会自动保存在 `~/.douyin-creator-profile`（位于仓库外，不会被提交到 Git）；后续每次运行都免登录直达上传页：

```bash
# 先预演核对文件与文案（不启动浏览器）
python3 scripts/upload_creator_web.py \
  --video output/ep01/video/final.mp4 \
  --cover output/ep01/video/cover.png \
  --short-title "凌晨三点的高速服务区，给货车司机煮热面的95后" \
  --title-file output/ep01/pack/publish_caption.txt \
  --visibility public \
  --ai-generated \
  --dry-run

# 正式启动本地浏览器自动上传并填好全部表单（默认停在发布前，让你最后一眼核对后亲手点「发布」）
python3 scripts/upload_creator_web.py \
  --video output/ep01/video/final.mp4 \
  --cover output/ep01/video/cover.png \
  --short-title "凌晨三点的高速服务区，给货车司机煮热面的95后" \
  --title-file output/ep01/pack/publish_caption.txt \
  --visibility public \
  --ai-generated
```

> 若确认无需人工复核直接一键提交，可追加 `--auto-publish`（终端输入 `YES` 后会在视频上传 100% 后自动点击「发布」）。

### 方式 B：直接附着到你本机已打开的 Chrome（`--cdp-url`）

如果你希望直接复用自己日常已经登录抖音创作者中心的 Chrome：

1. 用远程调试端口启动本地 Chrome（示例为 macOS；Windows 可在 Chrome 快捷方式追加相同参数）：
   ```bash
   # macOS 示例（使用独立调试配置目录）
   /Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome \
     --remote-debugging-port=9222 \
     --user-data-dir="$HOME/.chrome-douyin-debug"
   ```
2. 在该 Chrome 中登录一次 `https://creator.douyin.com`，随后执行：
   ```bash
   python3 scripts/upload_creator_web.py \
     --cdp-url http://127.0.0.1:9222 \
     --video output/ep01/video/final.mp4 \
     --cover output/ep01/video/cover.png \
     --title-file output/ep01/pack/publish_caption.txt \
     --visibility public \
     --ai-generated
   ```

---

## 3. 旧版 CLI 投稿脚本说明（`scripts/publish_video.py`）

- 仓库仍保留 `scripts/publish_video.py` 兼容早期含 `video upload / video publish` 接口的 CLI 版本；
- 在 `v1.0.12+` 环境下运行 `scripts/publish_video.py` 时，脚本会自动检测并友好提示改用 `scripts/upload_creator_web.py`。
