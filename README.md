# 抖音爆款视频制作方案与自动化工具库

基于抖音开放平台官方客户端 **`douyin-open-cli`** 与 **`ffmpeg` + Python (Pillow)** 构建的抖音短视频持续运作方案库，覆盖 **选题采集 → 脚本模板 → 9:16 竖屏动效出片 → 私密质检与安全投稿 → 复盘迭代** 全链路。

---

## 目录结构

```text
.
├── README.md                              # 总览与快速开始
├── docs/
│   ├── viral-playbooks.md                 # 5 套可持续运作的爆款视频制作方案（钩子/节奏/安全区/合规）
│   ├── content-calendar-and-sop.md        # 每周内容排期、选题漏斗、发布前 8 项检查与复盘闭环
│   └── douyin-open-cli-guide.md           # 抖音官方 CLI 安装、授权、搜索、评论与投稿避坑手册
├── templates/
│   ├── script-templates.md                # 5 类爆款脚本填空模板与黄金 3 秒钩子句式
│   ├── digest-config.example.json         # 盘点视频渲染器配置模板
│   └── publish-payload.example.json       # 安全投稿 JSON 模板（默认私密）
└── scripts/
    ├── fetch_hot_topics.py                # 调用官方 CLI 拉取热门视频，生成选题报告与渲染草稿
    ├── render_digest_video.py             # 一键渲染 1080×1920 竖屏动效盘点视频、自定义封面与预览图
    └── publish_video.py                   # 带账号/排重核验与二次确认的官方 CLI 安全投稿脚本
```

---

## 环境依赖

1. **抖音官方 CLI**：`douyin-open-cli`（安装与扫码授权见 [`docs/douyin-open-cli-guide.md`](docs/douyin-open-cli-guide.md)）
2. **Python 3.10+** 与 **Pillow**：`pip install pillow`
3. **FFmpeg** 与 **思源黑体 CJK**（Ubuntu / Debian）：
   ```bash
   sudo apt-get update && sudo apt-get install -y ffmpeg fonts-noto-cjk
   ```

---

## 快速跑通一期「高赞热门 TOP 4」短视频

### 第 1 步：拉取近期高赞选题并下载封面

```bash
python3 scripts/fetch_hot_topics.py \
  --keywords AI 科技 \
  --topic-label "AI 科技" \
  --publish-time 7 \
  --sort-type 1 \
  --top 4 \
  --download-covers \
  --out-dir output/week01
```

会在 `output/week01/` 下生成：
- `topics_report.md`：去重按赞排序的选题表格（含原始标题与视频文本摘要）
- `digest_config.draft.json`：可直接编辑润色的渲染配置草稿
- `covers/`：前 4 条热门视频的封面素材

### 第 2 步：人工润色文案并一键渲染 9:16 竖屏成片

编辑 `output/week01/digest_config.draft.json`（注入你的原创标题、看点点评，并可选配色主题 `cyber_dark` / `emerald_tech` / `editorial_warm`），然后执行渲染：

```bash
python3 scripts/render_digest_video.py \
  --config output/week01/digest_config.draft.json \
  --out-dir output/week01/render
```

产出：
- `output/week01/render/final.mp4`：1080×1920、30 fps、H.264 + 原创环境轻音乐（AAC 立体声）
- `output/week01/render/cover.png`：1080×1920 自定义封面
- `output/week01/render/preview_grid.png`：各幕关键帧拼图，方便投稿前肉眼验收排版与安全区

> 若打算发布后在抖音 App 内使用站内热门配乐，可加 `--no-bgm` 生成静音成片，或用 `--bgm-file <音频>` 指定自有版权配乐。

### 第 3 步：安全预演 & 私密投稿

默认仅做账号/排重/参数预演，不上传任何文件：

```bash
python3 scripts/publish_video.py \
  --video output/week01/render/final.mp4 \
  --cover output/week01/render/cover.png \
  --title "本周抖音 AI 科技高赞热门 TOP 4 速览，你最关注哪一条？ #AI科技 #热门盘点 #人工智能" \
  --visibility private
```

确认无误后，追加 `--execute` 并按终端提示输入 `YES` 提交投稿（默认先发 **仅自己可见**，在手机端「我 → 私密」真机确认播放效果后再改为公开）。

---

## 合规与安全约定

- 本仓库所有方案均遵循抖音开放平台官方接口能力，**不下载、不搬运他人视频原片**，通过公开元数据、原创看点提炼与合规视觉重构产出内容。
- 严禁将本地登录态、token、私钥等敏感文件提交到 Git（已在 `.gitignore` 中默认排除）。
- 涉及 AI 生成剧情或视觉画面的作品，请按抖音内容标识规范如实添加标识。
