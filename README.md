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
│   └── douyin-open-cli-guide.md                     # 抖音官方 CLI 安装、授权、拆解 4 件套命令与安全投稿避坑指南
├── playbooks/
│   └── life-dungeon/                                # 【专题可产出方案包 v2.0】「今天要体验的人生副本是……」沉浸全屏方案
│       ├── README.md                                # 基于真实爆款拆解与真机体验：文案/9:16全屏多镜/三层音轨/剪辑手册
│       ├── episode.example.json                     # v2.0 示范剧集 JSON（含分镜运镜、分镜情绪语速、环境音与剧情音效）
│       └── scripts/
│           ├── export_production_pack.py            # 一键导出纯净配音稿、情绪导演稿与逐镜 9:16 AI 生图/图生视频提示词
│           └── build_life_dungeon_video.py          # 一键情绪配音+人声闪避BGM+环境音/音效+9:16全屏高频切镜与开场标题淡出
├── skills/
│   └── life-dungeon-video/                          # 【可复用 Agent Skill v2.0】输入一句人生副本设定即可驱动全流程产出
│       ├── SKILL.md                                 # 7 步端到端执行规范（9:16全屏 / 4-7秒切镜 / 三层电影音轨）
│       └── references/                              # 文案规范 / 9:16视觉与提示词 / 情绪配音、音效与混音参数
├── templates/
│   ├── viral-deconstruction-template.md             # 标准化《爆款逆向拆解与同款复刻工单》模板
│   ├── script-templates.md                          # 5 类原创同款脚本模板与黄金 3 秒钩子句式库
│   ├── original-cards-config.example.json           # 100% 原创同款卡片视频配置示例（无任何他人素材）
│   ├── publish-payload.example.json                 # 安全投稿 JSON 模板（默认仅自己可见）
│   └── digest-config.example.json                   # （可选辅线）盘点类视频配置模板
└── scripts/
    ├── fetch_hot_topics.py                          # 第 1 步：按垂类关键词搜索近 7 天高赞对标视频候选池
    ├── analyze_viral_video.py                       # 第 2 步：一键拆解对标视频（互动比诊断 + 画面/文案 + 高赞热评 + 同款草稿）
    ├── render_original_cards.py                     # 第 3 步（卡片类）：渲染 100% 原创同款 9:16 干货/对比/模板短视频
    ├── publish_video.py                             # 第 4 步：带账号/排重核验与二次确认的官方 CLI 安全投稿脚本
    └── render_digest_video.py                       # （可选辅线）多条目热榜盘点渲染脚本
```

---

## 环境依赖

1. **抖音官方 CLI**：`douyin-open-cli`（安装与扫码授权见 [`docs/douyin-open-cli-guide.md`](docs/douyin-open-cli-guide.md)）
2. **Python 3.10+**、**Pillow** 与 **edge-tts**（免费中文自动配音）：
   ```bash
   pip install pillow edge-tts
   ```
3. **FFmpeg** 与 **思源黑体 CJK**（Ubuntu / Debian）：
   ```bash
   sudo apt-get update && sudo apt-get install -y ffmpeg fonts-noto-cjk
   ```

---

## 专题实战示例：「今天要体验的人生副本是……」一键跑通（v2.0 沉浸全屏版）

仓库内置了基于真实 8.5 万～62.5 万赞爆款逆向拆解与真机体验迭代的完整专题方案包（**9:16 满屏无留白 + 开场 3.5 秒标题自动淡出 + 4～7 秒高频切镜 + 情绪旁白/闪避 BGM/环境音与拟音三层混音**），详细方法论见 [`playbooks/life-dungeon/README.md`](playbooks/life-dungeon/README.md)：

```bash
# 1. 导出纯净配音稿、导演稿与逐镜 9:16 AI 生图 / 图生视频提示词清单
python3 playbooks/life-dungeon/scripts/export_production_pack.py \
  --episode playbooks/life-dungeon/episode.example.json \
  --out-dir output/life_demo/pack

# 2. 一键完成情绪分句配音、三层电影音轨混音、9:16 全屏高频切镜与精确字幕同步
python3 playbooks/life-dungeon/scripts/build_life_dungeon_video.py \
  --episode playbooks/life-dungeon/episode.example.json \
  --out-dir output/life_demo/video
```

---

## 主力工作流：4 步完成「拆解爆款 → 制作原创同款 → 私密发布」

### 第 1 步：搜索同赛道近 7 天高赞对标样本

```bash
python3 scripts/fetch_hot_topics.py \
  --keywords AI 办公 提示词 \
  --topic-label "AI办公" \
  --publish-time 7 \
  --sort-type 1 \
  --out-dir output/week01
```

查看 `output/week01/topics_report.md`，挑出 1～3 条最值得学习制作思路的对标作品 ID。

### 第 2 步：一键逆向拆解制作思路与爆款原因

```bash
# 方式 A：直接指定对标作品 ID
python3 scripts/analyze_viral_video.py \
  --video-id 7714291274303967218 \
  --out-dir output/week01/study

# 方式 B：直接拆解上一步搜出的前 3 条高赞样本
python3 scripts/analyze_viral_video.py \
  --from-topics output/week01/topics.json \
  --top 3 \
  --out-dir output/week01/study
```

脚本会自动调用 `video get`、`video text`、`comment list`，输出：
- `deconstruction_<作品ID>.md`：**自动计算藏/赞、评/赞、转/赞并诊断起量引擎**，分离首帧画面线索与口播/字幕正文，列出高赞热评 Top 10 与高频痛点追问；
- `clone_cards_<作品ID>.draft.json`：为你生成对应的原创同款卡片草稿骨架。

### 第 3 步：保留爆款骨架、替换原创题材并渲染同款成片

阅读拆解工单，确定你要**保留的爆款机制**（例如「痛点反差对比 + 可直接截图照抄公式 + 评论区痛点切入」），换上你自己的**全新题材与原创文案**（可参考 [`templates/original-cards-config.example.json`](templates/original-cards-config.example.json)），运行：

```bash
python3 scripts/render_original_cards.py \
  --config templates/original-cards-config.example.json \
  --out-dir output/week01/my_clone
```

产出（100% 原创画面，不引用任何他人封面）：
- `output/week01/my_clone/final.mp4`：1080×1920、30 fps、H.264 + 原创环境轻音乐（可传 `--bgm-file` 替换为你的口播配音，或 `--no-bgm` 在抖音 App 内配站内热歌）
- `output/week01/my_clone/cover.png`：1080×1920 黄金钩子自定义封面
- `output/week01/my_clone/preview_grid.png`：全幕关键帧拼图，方便投稿前核对安全区与排版

> 若对标的是实拍/录屏/AIGC 微剧情类爆款，可对照拆解工单与 [`templates/script-templates.md`](templates/script-templates.md) 写出原创分镜脚本后剪辑成片，同样接入第 4 步发布。

### 第 4 步：安全预演 & 私密投稿

默认安全预演模式（只核对账号、视频参数和排重，不上传）：

```bash
python3 scripts/publish_video.py \
  --video output/week01/my_clone/final.mp4 \
  --cover output/week01/my_clone/cover.png \
  --title "平时都在干杂活，怎么把日常琐事写成高价值业绩？3 步直接照抄 #职场干货 #年终总结 #效率提升" \
  --visibility private
```

确认无误后，追加 `--execute` 并输入 `YES` 提交投稿（默认先发 **仅自己可见**，在手机端「我 → 私密」真机验收后再转为公开）。

---

## 合规与安全约定

- **学思路、不抄袭、不搬运**：只借鉴对标爆款的钩子逻辑、叙事节奏与互动机制，内容题材、脚本、画面和音轨均需原创或拥有合法授权。
- **不提交凭据**：本地登录态、token、私钥和临时渲染大文件均已写入 `.gitignore`。
- **如实标注 AI 内容**：含 AI 生成视觉画面或虚构剧情的作品，发布时请按抖音平台规范添加标识。
