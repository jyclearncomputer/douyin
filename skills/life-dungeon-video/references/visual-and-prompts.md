# 「人生副本」视觉、画风与 AI 提示词规范（v2.0 全屏高频切镜版）

## 一、画幅与留白铁律：首选「9:16 全屏沉浸」，告别大片留白！

实测在手机端真机观看时，把一张小 16:9 图塞在 9:16 竖屏正中并常驻大标题，容易显得画面单薄、留白过多、压抑观感。因此 **v2.0 默认采用「9:16 满屏沉浸构图」（`1080×1920`）**：

1. **全屏占满，零黑边零大留白**：生图直接出 **`9:16` 竖屏**（如 `1080×1920` 或 `768×1376`）；若已有 `16:9` 宽画，可用高分辨率不同局部竖切（全景/中景/特写）或横向慢摇运镜占满全屏。
2. **标题只在开场前 3.5 秒出现并柔和淡出**：开场用高辨识度封面标题钩住观众，3.5 秒后自动淡出，正文播放期间**还观众 100% 干净的电影感画面**，底部仅保留安全区同步字幕。
3. **高频切镜，拒绝单调盯图**：
   - **单镜停留严格控制在 4～7 秒**（通常 **1～2 句台词就切一镜**！）；
   - 一条 90 秒试水片至少 **14～16 镜**，一条 3～4 分钟完整版至少 **30～45 镜**；
   - 严禁连续两镜停在相同构图与景别，必须按 `环境全景 → 人物中景 → 道具/手部特写 → 手机/账本/界面特写 → 面部情绪近景 → 氛围空镜` 交替切换，再配合 6 种运镜（`zoom_in` / `zoom_out` / `pan_left` / `pan_right` / `pan_up` / `pan_down`）与 `0.35s` 电影感交叉淡化转场。

---

## 二、角色一致性铁律（Character Bible）

生成整集 14～40 张图之前，**先写死一段不可变更的 `character_bible`**，所有含主角的镜头提示词都原样前置该段描述：

```text
[角色定妆示例]
a 26-year-old Chinese young man with neat short black hair, calm slightly tired eyes, wearing a dark navy utility jacket with subtle reflective stripes over a charcoal hoodie and a lanyard badge, natural realistic anime proportions
```

- **锁定 4 要素**：年龄性别 + 发型脸型 + 标志性服装配色 + 体型气质。
- **使用参考图（Reference Image）**：先生成第 1 镜主角标准定妆照，后续所有含人物的分镜均把第 1 镜作为角色与画风参考图传入，确保脸型与画风高度统一。
- **空镜与道具特写穿插**：每 2～3 个人物镜头穿插 1 个**无人物的氛围空镜或道具特写**（如手电光束下的空扶梯、深夜亮屏的手机通知、凌晨热气腾腾的肉包、窗帘缝隙里的一束阳光），既极大丰富视觉节奏，又能彻底避免 AI 连续出人脸导致的视觉疲劳！

---

## 三、3 套实测高赞画风词库（9:16 竖屏版）

### 风格 A：电影感日系厚涂动漫风（最通用：现实逆袭 / 奇趣职业 / 治愈成长）
```text
Style suffix:
cinematic Japanese anime movie still, Makoto Shinkai inspired atmospheric lighting, semi-realistic painterly shading, rich depth and everyday Chinese urban detail, subtle film grain, moody warm-and-cool contrast, full-bleed vertical composition, no text, no watermark, 9:16 vertical aspect ratio
```

### 风格 B：暗黑粗线条讽刺漫风（猎奇荒诞 / 宿舍职场吐槽）
```text
Style suffix:
gritty comic book illustration, bold dark ink outlines, dramatic chiaroscuro shadows, expressive realism, dense interior storytelling details, graphic novel texture, full-bleed vertical composition, no text, no watermark, 9:16 vertical aspect ratio
```

### 风格 C：高情绪现实主义电影分镜风（情感反转 / 悬疑微惊悚 / 真实年代感）
```text
Style suffix:
emotional anime film still, dramatic rim lighting, melancholic cool blue shadows with warm tungsten highlights, expressive eyes and hands, authentic contemporary Chinese city details, shallow depth of field, full-bleed vertical composition, no text, no watermark, 9:16 vertical aspect ratio
```

---

## 四、80/20 静态图 + 图生视频（I2V）降本提质配比

- **前 3 秒开场镜 + 2～3 个情绪转折高潮镜**：推荐用图生视频（即梦 / 可灵 / Seedance）生成 5 秒微动态（如蒸笼白雾、手电扫过黑暗、雨滴滑落玻璃）。
- **其余 80% 高频镜头**：用 9:16 静态高清插画 + `build_life_dungeon_video.py` 的 6 种运镜 + 平滑电影淡入淡出转场即可做出流畅动态质感。
- **合规声明**：AI 生成画面严禁夹带真人明星姓名或带水印文字；发布时按平台规范标注虚构故事与 AI 辅助制作。
