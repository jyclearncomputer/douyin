---
name: life-dungeon-video
description: 抖音「今天要体验的人生副本是……」系列爆款短视频全链路创作与生产技能。当用户输入一个身份、职业、时代或命运设定（如「今天要体验的人生副本是：凌晨四点摆早餐摊的95后」），或要求按人生副本爆款思路制作文案、分镜提示词、配音、剪辑成片并投稿时使用。
---

# 人生副本短视频全链路制作 Skill

本 Skill 将经过抖音 8.5 万～62.5 万赞样本验证的「今天要体验的人生副本是……」制作方法固化为可执行流水线，覆盖 **对标拆解 → 原创剧本与分镜 → 角色定妆与 AI 出图提示词 → 配音与字幕 → 三段式 9:16 竖屏自动剪辑 → 安全私密投稿**。

## 按阶段读取参考文件

- 写文案、钩子与五段式故事节奏：读 [文案创作规范](references/copywriting-guide.md)。
- 定统一画风、角色定妆与生图/图生视频提示词：读 [视觉与提示词规范](references/visual-and-prompts.md)。
- 选配音音色、语速停顿、三段式布局与 BGM 混音：读 [配音与剪辑规范](references/voice-and-editing.md)。

## 标准执行步骤（7 步闭环）

### 第 1 步：确认题材与规格
向用户确认（如用户未指定则采用默认值）：
1. **副本设定**：例如「凌晨四点摆早餐摊的 95 后」「县城修旧家电的返乡青年」「2008 年网吧夜班网管」。
2. **情绪基调**：现实逆袭 / 温暖治愈 / 荒诞喜剧 / 扎心共鸣。
3. **成片版本**：
   - `试水版`（60～90 秒，约 320～450 字，6～10 镜，适合快速验证选题）
   - `完整爆款版`（3 分 30 秒～5 分钟，约 1100～1600 字，18～30 镜，主力起号形态）
4. **视觉与配音方式**：
   - 视觉：仅先生成故事板样片核验节奏，还是同步生成/接入 16:9 AI 插画与高潮 I2V 片段；
   - 配音：`edge-tts` 自动配音（默认 `zh-CN-YunxiNeural`），还是导出配音稿由外部配音工具/真人录制后回填。

### 第 2 步：可选对标快速校准（结合 `douyin-open-cli`）
若本环境已连接 `douyin-open-cli`，可针对相近情绪或职业题材搜索 1～2 条高赞样本并用 `scripts/analyze_viral_video.py` 核对当前热评风向，确保选题切入点贴近当下观众情绪，**只学节奏与冲突设计，绝不抄袭原故事**。

### 第 3 步：撰写原创五段式文案并结构化为 `episode.json`
严格按 [文案创作规范](references/copywriting-guide.md) 创作 100% 原创故事，遵循：
- **第二人称「你」沉浸代入**（或明确第一人称自述）；
- **前 3 秒感官/数字重击 + 固定口令「今天体验的人生副本是：……」**；
- **密集的具体数字、时间锚点与微动作**，禁止空洞说教；
- **必须有低谷/代价反转**，并以克制的日常动作收尾；
- 输出为标准 JSON（格式参考 `playbooks/life-dungeon/episode.example.json`），包含 `series_title`、`episode_title_lines`、`theme`、`voice`、`character_bible`、`style_prompt`、`scenes[]`（每镜含 `stage`、`visual_desc`、`image_prompt`、`i2v_recommended`、`i2v_motion_prompt`、`lines[]`、`media`）及 `publish_caption`。

### 第 4 步：导出完整制作包（配音稿 + 逐镜 AI 生图提示词）
运行：
```bash
python3 playbooks/life-dungeon/scripts/export_production_pack.py \
  --episode <episode.json> \
  --out-dir <out_dir>/pack
```
产出 `voiceover_clean.txt`、`voiceover_directed.md`、`image_prompts.md`、`publish_caption.txt`。

### 第 5 步：准备 16:9 视觉素材（静态插画 + 重点镜图生视频）
按 [视觉与提示词规范](references/visual-and-prompts.md)：
- 使用 `image_prompts.md` 生成 16:9 统一画风静态插画（若当前宿主具备生图工具，征得用户确认后可直接逐镜生成并写入 `scenes[i].media`）；
- 推荐仅对第 1 镜（黄金 3 秒）与 2～3 个情绪高潮镜制作 5 秒图生视频（`.mp4`），其余镜头使用静态图即可由剪辑脚本自动叠加平滑运镜；
- 若用户暂未生成图片，可直接进入第 6 步输出带分镜说明的**配音样片**先审听文案与节奏。

### 第 6 步：一键配音、字幕同步与三段式 9:16 竖屏合成
运行：
```bash
python3 playbooks/life-dungeon/scripts/build_life_dungeon_video.py \
  --episode <episode.json> \
  --out-dir <out_dir>/video
```
完成后务必检查：
- `final.mp4` 的分辨率（1080×1920）、总时长与音画同步；
- 打开 `preview_grid.png` 与 `cover.png` 肉眼确认安全区无遮挡、字幕折行干净、无错字漏字。

### 第 7 步：展示方案 → 确认后私密投稿
若用户要求发布到抖音：
1. 按 `douyin-open-cli` 规范先向用户完整展示：目标账号、成片文件与大小/时长、`cover.png` 与 `preview_grid.png` 缩略图、最终完整文案与话题、可见范围（默认 **仅自己可见**）、排重结果以及 AI 内容标识提醒；
2. 取得用户明确确认后，再通过 `scripts/publish_video.py --execute` 或 `douyin-open-cli` 上传并提交投稿；
3. 投稿提交后提示用户在手机抖音 App「我 → 私密」真机验收音画与封面，满意后再手动转为公开。

## 绝对约束
- 禁止直接复制对标视频文案、拼接他人原片或编造虚假真实人物事件（虚构人生副本须在画面或文案中体现故事/虚构属性，AI 生成画面须按平台规则声明 AI 标识）。
- 未经用户明确确认完整投稿方案前，禁止上传或发布任何视频与封面。
