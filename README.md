# 抖音爆款逆向拆解与「同款复刻」持续运作库

基于抖音开放平台官方客户端 **`douyin-open-cli`** 与 **`ffmpeg` + Python (Pillow)** 构建的短视频持续运作工具库。

> **核心定位**：不是「汇总或总结别人的爆款视频」，而是通过官方 CLI 抓取高赞对标样本的四维互动比、画面/文案结构与高赞热评，**逆向拆解其制作思路与爆款原因，抽象出可复用的爆款骨架，再替换题材与原创素材去制作 100% 原创同款爆款**。

---

## 目录结构

```text
.
├── README.md                                        # 总览与持续运作快速上手
├── docs/
│   ├── viral-playbooks.md                           # 通用方法论：7 维爆款逆向拆解框架 + 5 大爆款模型「同款复刻」方案
│   ├── content-calendar-and-sop.md                  # 每周拆解→复刻排期、筛选漏斗、发布前 8 项检查与复盘诊断表
│   └── douyin-open-cli-guide.md                     # 抖音官方 CLI（v1.0.12 实测）与本机浏览器自动投稿操作手册
├── playbooks/
│   └── life-dungeon/                                # 【专题可产出方案包 v3.0】「今天要体验的人生副本是……」纯电影沉浸版
│       ├── README.md                                # 基于真实爆款拆解与多轮真机体验：纯人物情景9:16/零AI小字/真实乐器BGM手册
│       ├── episode.example.json                     # v3.0 示范剧集 JSON（纯人物情景分镜 + 情绪语速 + 环境音/拟音 + 首尾音乐留白）
│       └── scripts/
│           ├── export_production_pack.py            # 一键导出纯净配音稿、情绪导演稿与逐镜 9:16 人物情景 AI 生图提示词
│           └── build_life_dungeon_video.py          # 一键情绪配音+FluidSynth真实乐器自动校准BGM+环境音/拟音+零水印9:16全屏剪辑
├── skills/
│   └── life-dungeon-video/                          # 【可复用 Agent Skill v3.0】输入一句人生副本设定即可驱动纯电影沉浸全流程
│       ├── SKILL.md                                 # 7 步端到端执行规范（纯人物情景 / 零报表零水印 / 录音棚级自动校准 BGM）
│       └── references/                              # 文案规范 / 100% 人物情景 9:16 视觉规范 / 真实乐器 BGM 与混音参数
├── templates/
│   ├── viral-deconstruction-template.md             # 标准化《爆款逆向拆解与同款复刻工单》模板
│   ├── script-templates.md                          # 5 类原创同款脚本模板与黄金 3 秒钩子句式库
│   ├── original-cards-config.example.json           # 100% 原创同款卡片视频配置示例（无任何他人素材）
│   ├── publish-payload.example.json                 # （旧版 CLI 参考）安全投稿 JSON 模板
│   └── digest-config.example.json                   # （可选辅线）盘点类视频配置模板
└── scripts/
    ├── fetch_hot_topics.py                          # （需支持 search 的 CLI）按关键词抓取对标视频候选池
    ├── analyze_viral_video.py                       # 一键提取作品文本与数据、生成爆款拆解工单与同款草稿
    ├── render_original_cards.py                     # 卡片类：渲染 100% 原创同款 9:16 干货/对比/模板短视频
    ├── upload_creator_web.py                        # 【推荐】本机浏览器（Playwright）抖音创作者中心自动上传/填文案/设封面脚本
    ├── publish_video.py                             # （兼容旧版 CLI）含版本自动检测的官方 CLI 投稿脚本
    └── render_digest_video.py                       # （可选辅线）多条目热榜盘点渲染脚本
```

---

## 环境依赖

1. **抖音官方 CLI**：`douyin-open-cli`（安装、登录及 `v1.0.12` 只读命令说明见 [`docs/douyin-open-cli-guide.md`](docs/douyin-open-cli-guide.md)）
2. **Python 3.10+**、**Pillow**、**edge-tts** 与 **Playwright**（用于本机浏览器自动投稿）：
   ```bash
   pip install pillow edge-tts playwright
   ```
3. **FFmpeg、思源黑体 CJK 与 FluidSynth 音源库**（Ubuntu / Debian；装上 FluidSynth 后自动启用真实采样钢琴/吉他/弦乐/大提琴电影配乐）：
   ```bash
   sudo apt-get update && sudo apt-get install -y ffmpeg fonts-noto-cjk fluidsynth fluid-soundfont-gm
   ```

---

## 专题实战示例：「今天要体验的人生副本是……」一键跑通（v3.0 纯电影沉浸版）

仓库内置了基于真实 8.5 万～62.5 万赞爆款逆向拆解与多轮真机体验迭代的完整专题方案包（**100% 人物情景 9:16 满屏无报表 + 画面零 AI 小字水印 + 开场 3.5 秒标题淡出 + FluidSynth 真实乐器 BGM 自动响度校准与柔滑闪避**），详细方法论见 [`playbooks/life-dungeon/README.md`](playbooks/life-dungeon/README.md)：

```bash
# 1. 导出纯净配音稿、导演稿与逐镜 9:16 人物情景 AI 生图 / 图生视频提示词清单
python3 playbooks/life-dungeon/scripts/export_production_pack.py \
  --episode playbooks/life-dungeon/episode.example.json \
  --out-dir output/life_demo/pack

# 2. 一键完成情绪分句配音、真实乐器电影 BGM 自动校准混音、9:16 纯净全屏剪辑与字幕同步
python3 playbooks/life-dungeon/scripts/build_life_dungeon_video.py \
  --episode playbooks/life-dungeon/episode.example.json \
  --out-dir output/life_demo/video

# 3. 在自己本地电脑上自动打开抖音创作者中心上传视频、封面与文案（默认停在发布前人工核对）
python3 scripts/upload_creator_web.py \
  --video output/life_demo/video/final.mp4 \
  --cover output/life_demo/video/cover.png \
  --title-file output/life_demo/pack/publish_caption.txt \
  --visibility public \
  --ai-generated
```

---

## 主力工作流：4 步完成「拆解爆款 → 制作原创同款 → 本机浏览器安全发布」

### 第 1 步：收集高赞对标样本

- 方式 A（推荐，适配 `douyin-open-cli v1.0.12`）：在手机抖音 App 中把同赛道爆款加入「收藏」，运行 `douyin-open-cli user favorites --count 20` 拿到作品 ID，再用 `douyin-open-cli video text --video-id <作品ID>` 提取完整画面线索与口播文案。
- 方式 B（若环境 CLI 支持搜索）：运行 `scripts/fetch_hot_topics.py` 按关键词批量导出候选池。

### 第 2 步：一键逆向拆解制作思路与爆款原因

```bash
python3 scripts/analyze_viral_video.py \
  --video-id 7714291274303967218 \
  --out-dir output/week01/study
```

输出 `deconstruction_<作品ID>.md`（爆款结构、开头视觉钩子、口播文案拆解）与 `clone_cards_<作品ID>.draft.json` 原创同款草稿骨架。

### 第 3 步：保留爆款骨架、替换原创题材并渲染同款成片

阅读拆解工单，确定你要**保留的爆款机制**，换上你自己的**全新题材与原创文案**（干货卡片类可参考 [`templates/original-cards-config.example.json`](templates/original-cards-config.example.json)；「人生副本」电影故事类直接走上方 `playbooks/life-dungeon/` 流水线）：

```bash
python3 scripts/render_original_cards.py \
  --config templates/original-cards-config.example.json \
  --out-dir output/week01/my_clone
```

### 第 4 步：本机浏览器安全预演 & 自动上传发布

> 说明：抖音官方 `douyin-open-cli` 自 `v1.0.12` 起移除了命令行投稿功能，推荐直接使用 `scripts/upload_creator_web.py` 在**你自己的本地电脑**上复用本地 Chrome 登录态自动上传（支持持久化配置目录 `~/.douyin-creator-profile` 或 `--cdp-url` 附着已开 Chrome，详见 [`docs/douyin-open-cli-guide.md`](docs/douyin-open-cli-guide.md)）。

```bash
# 先预演核对视频参数、封面与文案（不打开浏览器）
python3 scripts/upload_creator_web.py \
  --video output/week01/my_clone/final.mp4 \
  --cover output/week01/my_clone/cover.png \
  --title "平时都在干杂活，怎么把日常琐事写成高价值业绩？3 步直接照抄 #职场干货 #年终总结 #效率提升" \
  --visibility private \
  --dry-run

# 启动本机 Chrome 自动上传并填好全部表单（首次登录一次即持久记住，默认留待你最后一眼确认点发布）
python3 scripts/upload_creator_web.py \
  --video output/week01/my_clone/final.mp4 \
  --cover output/week01/my_clone/cover.png \
  --title "平时都在干杂活，怎么把日常琐事写成高价值业绩？3 步直接照抄 #职场干货 #年终总结 #效率提升" \
  --visibility private
```

---

## 合规与安全约定

- **学思路、不抄袭、不搬运**：只借鉴对标爆款的钩子逻辑、叙事节奏与互动机制，内容题材、脚本、画面和音轨均需原创或拥有合法授权。
- **不提交凭据**：本地登录态、token、私钥和临时渲染大文件均已写入 `.gitignore`。
- **如实标注 AI 内容**：含 AI 生成视觉画面或虚构剧情的作品，发布时请按抖音平台规范添加标识。
