# 「今天要体验的人生副本是……」爆款同款完整制作方案（v3.0 纯电影沉浸版）

本方案基于抖音官方 `douyin-open-cli` 实测拆解的 **4 条 8.5 万～62.5 万赞真实爆款样本**，并结合多轮手机真机发布反馈持续打磨至 **v3.0 纯电影沉浸版**，覆盖 **爆款基因拆解 → 文案公式 → 100% 人物情景 9:16 全屏画面 → 录音棚级自动校准 BGM 与三层音轨 → 一键脚本与 Agent Skill**。

---

## 一、爆款机制与 v3.0 真机迭代铁律

### 实测 4 条 8.5W～62.5W 赞样本规律
1. **第二人称「你」强沉浸**：让观众瞬间代入角色视角的「人生模拟器」。
2. **密集具象细节 + 真实情感**：靠微动作、环境气候与具象生活细节撑起高完播，绝不空喊大道理。
3. **奇趣/烟火气 → 真实代价反转 → 克制余韵收尾**：不写假大空爽文，让评论区自发共鸣与点单下期副本。

### v3.0 核心升级（彻底解决真机 5 大体验痛点）
1. **去掉画面常驻 AI 小字水印**：默认不在成片底部印「AI 辅助制作」等破坏电影感的灰色小字（如需开启可手动加 `--show-disclaimer`）；AI 内容合规声明统一在抖音发布流程按平台规范标注。
2. **100% 纯人物情景画面，严禁数字报表/UI 卡片充数**：全片拒绝数据仪表盘、步数环、电闸面板、手机截图小票等“报表感”画面，每一镜必须是**带有人物表情、动作、光影与环境氛围的 9:16 电影情景画幅**（人物全景、过肩互动、手部与食物/工具特写、情绪近景、冷夜到暖晨的光影转场）。
3. **9:16 满屏无留白 + 标题仅前 3.5 秒淡出**：全屏 `1080×1920` 占满视野；主标题仅在开场 3.5 秒钩住注意力后柔和淡出，正文全程还给干净电影画面与安全区同步字幕。
4. **真正听得见、够沉浸的电影级背景 BGM（自动响度校准）**：
   - 内置 **FluidSynth + GM 音源库多乐器原声作曲引擎**（真实采样三角钢琴 + 尼龙吉他 + 温暖弦乐群 + 独奏大提琴 + 颤音琴，随剧情推进层层递进；无 FluidSynth 时自动平滑降级为多声部合成）；
   - 通过 FFmpeg `volumedetect` **自动校准 BGM 响度至 `-18.5 dB`**（与 `-15 dB` 旁白保持电影级黄金比例），搭配温和实时闪避（`ratio=2.2`）与 **0.8s 开场音乐引入 + 2.2s 结尾音乐余韵**，彻底杜绝手机外放听不见 BGM 的问题；
   - 叠加场景环境音（`winter_highway`、`warm_shop`、`rain_wind`、`mall_hum`、`dawn_city` 等）与自然拟音（`door_chime`、`bowl_clink`、`soup_boil`、`wind_gust`、`water_rinse`、`morning_chime` 等）。
5. **精悍高频切镜（65～95 秒 / 10～14 镜）**：每镜 5～8 秒，搭配 6 种运镜与 `0.40s` 丝滑电影溶解转场（`xfade`），兼顾完播率与电影呼吸感。

---

## 二、4 大制作环节规范速查

| 环节 | 核心要求 | 详细参考手册 |
| --- | --- | --- |
| **文案制作** | 第二人称「你」、前 3 秒钩子 + 口令、五段式结构、单句 12～24 字、必须有代价反转与无说教收尾 | [`copywriting-guide.md`](../../skills/life-dungeon-video/references/copywriting-guide.md) |
| **图片与画面** | **100% 人物情景 9:16 全屏**、画面零文字零报表零水印、固定 `character_bible` + 参考图锁角色、交替全景/过肩/手部特写/情绪近景/光影变化 | [`visual-and-prompts.md`](../../skills/life-dungeon-video/references/visual-and-prompts.md) |
| **配音与 BGM** | 分镜情绪语速/音高微调 + FluidSynth 真实采样多乐器电影 BGM（自动校准 `-18.5 dB` + 柔滑闪避 + 开场/结尾留白）+ 场景环境音与自然拟音 | [`voice-and-editing.md`](../../skills/life-dungeon-video/references/voice-and-editing.md) |
| **剪辑与发布** | 画面零 AI 小字 + 开场 3.5 秒标题淡出 + 6 种运镜 + `xfade` 溶解转场 + 安全区字幕 + 先预览确认再发布 | [`SKILL.md`](../../skills/life-dungeon-video/SKILL.md) |

---

## 三、一键运行完整流水线

```bash
# 推荐安装 FluidSynth 与 GM 音源库（让脚本直接输出真实钢琴/弦乐/大提琴电影配乐）
sudo apt-get update && sudo apt-get install -y ffmpeg fonts-noto-cjk fluidsynth fluid-soundfont-gm

# 1. 导出纯净配音稿、情绪导演稿与逐镜 9:16 人物情景生图提示词清单
python3 playbooks/life-dungeon/scripts/export_production_pack.py \
  --episode playbooks/life-dungeon/episode.example.json \
  --out-dir output/ep01/pack

# 2. 一键完成情绪配音 + 真实乐器电影 BGM 自动校准混音 + 9:16 纯净全屏剪辑
python3 playbooks/life-dungeon/scripts/build_life_dungeon_video.py \
  --episode playbooks/life-dungeon/episode.example.json \
  --out-dir output/ep01/video

# 3. 本机浏览器自动上传至抖音创作者中心（默认填完表单后暂停待你最后确认发布）
python3 scripts/upload_creator_web.py \
  --video output/ep01/video/final.mp4 \
  --cover output/ep01/video/cover.png \
  --title-file output/ep01/pack/publish_caption.txt \
  --visibility public \
  --ai-generated
```
