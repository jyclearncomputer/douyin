# 「今天要体验的人生副本是……」爆款同款完整制作方案（v2.0 沉浸全屏版）

本方案基于抖音官方 `douyin-open-cli` 实测拆解的 **4 条 8.5 万～62.5 万赞真实爆款样本**，并结合真机发布后的观看体验迭代至 **v2.0 全屏沉浸 + 高频切镜 + 三层电影音轨版**，覆盖 **爆款基因拆解 → 文案公式 → 9:16 全屏多镜头画面 → 情绪配音与环境音效混音 → 一键脚本与 Agent Skill**。

---

## 一、爆款机制与 v2.0 真机体验优化点

### 实测 4 条 8.5W～62.5W 赞样本规律
1. **第二人称「你」强沉浸**：让观众瞬间代入角色视角的「人生模拟器」。
2. **密集具象细节 + 真实数字**：靠微动作、精确金额与时间锚点撑起高完播，绝不空喊大道理。
3. **爽感/奇趣 → 真实代价/危机反转 → 克制无说教收尾**：避免浮夸爽文，让评论区自发代入讨论与点单下期副本。

### v2.0 重点优化（解决真机观看 4 大痛点）
1. **9:16 全屏占满，消除大片留白**：默认 `layout: "fullscreen"`（`1080×1920` 满屏画面，零黑边、零上下大片模糊空白；仍保留 `--layout three_band` 兼容传统三段式）。
2. **标题仅开场 3.5 秒淡出，不再常驻挡画面**：黄金 3 秒展示主标题钩子与封面，随后平滑淡出，正文全程还给电影感画面与底部安全区同步字幕。
3. **高频多镜头切镜（每 4～7 秒切一镜）**：1～2 句台词即切新画面，90 秒成片至少 14～16 镜，交替全景/中景/特写/界面特写/空镜 + 6 种动态运镜 + `0.35s` 电影感淡入淡出转场，彻底告别单调盯图。
4. **三层电影级音轨混音，彻底告别干巴巴念稿**：
   - **情绪动态旁白**：分镜级 `voice_rate` / `voice_pitch` 随情绪起伏变化；
   - **富层次电影 BGM + 自动人声闪避**：钢琴分解和弦 + 弦乐长音 + 低音大提琴，基础音量 `-12.5 dB` 并通过 `sidechaincompress` 实时闪避（人声说话轻退、句间停顿自然浮起）；
   - **环境音（`ambience`）+ 剧情拟音（`sfx`）**：按分镜自动触发深夜空调低鸣、回声脚步、手电咔哒、键盘声、消息提示、扶梯异响、低频心跳、时钟嘀嗒、清晨钟声等（也支持接入本地真实音效文件）。

---

## 二、4 大制作环节规范速查

| 环节 | 核心要求 | 详细参考手册 |
| --- | --- | --- |
| **文案制作** | 第二人称「你」、前 3 秒钩子 + 口令、五段式结构、单句 12～24 字、必须有代价反转与无说教收尾 | [`copywriting-guide.md`](../../skills/life-dungeon-video/references/copywriting-guide.md) |
| **图片与画面** | 首选 **9:16 全屏竖屏**、固定 `character_bible` + 单一画风、每 4～7 秒切一镜、穿插空镜与道具/界面特写、80% 静态运镜 + 20% 重点 I2V | [`visual-and-prompts.md`](../../skills/life-dungeon-video/references/visual-and-prompts.md) |
| **配音与音效** | 克制故事旁白 + 分镜情绪语速/音高微调 + 富层次 BGM 自动人声闪避 + `ambience` 环境音 + `sfx` 剧情拟音（支持 `edge-tts` / MiniMax / 真人录音） | [`voice-and-editing.md`](../../skills/life-dungeon-video/references/voice-and-editing.md) |
| **剪辑与发布** | 开场 3.5 秒标题淡出 + 6 种动态运镜 + `xfade` 转场 + 底部安全区同步字幕 + 先预览确认再发布 | [`SKILL.md`](../../skills/life-dungeon-video/SKILL.md) |

---

## 三、一键运行完整流水线

```bash
# 1. 导出纯净配音稿、情绪导演稿与逐镜 9:16 AI 生图/图生视频提示词清单
python3 playbooks/life-dungeon/scripts/export_production_pack.py \
  --episode playbooks/life-dungeon/episode.example.json \
  --out-dir output/ep01/pack

# 2. 一键完成情绪分句配音 + 三层音轨混音 + 9:16 全屏高频切镜 + 精确字幕同步
python3 playbooks/life-dungeon/scripts/build_life_dungeon_video.py \
  --episode playbooks/life-dungeon/episode.example.json \
  --out-dir output/ep01/video

# 3. 安全预演 & 确认后通过官方 CLI 投稿
python3 scripts/publish_video.py \
  --video output/ep01/video/final.mp4 \
  --cover output/ep01/video/cover.png \
  --title-file output/ep01/pack/publish_caption.txt \
  --visibility private
```
