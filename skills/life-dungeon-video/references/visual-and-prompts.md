# 「人生副本」视觉、画风与 AI 提示词规范（v3.0 纯人物情景沉浸版）

## 一、画面沉浸感 4 条铁律

真机反馈明确指出：**任何数字报表卡片、UI 仪表盘、手机截图面板和常驻底部的 AI 灰色小字，都会瞬间打断故事沉浸感。** v3.0 严格执行以下 4 条视觉铁律：

1. **100% 纯人物情景画面，彻底禁用报表/UI 面板**：
   - 严禁出现步数圆环、配电闸界面、外卖小票、招聘 App 卡片、监控 HUD 边框、数据看板等“数字感/报表感”画面；
   - 每一镜都必须是**活生生的电影画面**：人物的动作、眼神、衣着皱褶、手上的热碗或工具、窗外的风雪/雨夜/晨光，用**画面叙事**而不是“文字卡片”讲故事。
2. **画面零水印、零常驻 AI 小字、零画面杂字**：
   - 生图提示词末尾固定强制：`zero text, zero signage characters, zero numbers, zero UI overlays, no watermark`；
   - 剪辑脚本默认关闭底部 `disclaimer` 灰色小字（AI 标识按抖音官方发布入口规范声明，不污染每一帧画面）。
3. **9:16 满屏沉浸 + 标题仅前 3.5 秒淡出**：
   - 所有分镜直接以 `9:16` 竖屏占满 `1080×1920`，零黑边、零上下模糊大留白；
   - 主标题仅在开场前 3.5 秒展示并柔和淡出，正文全片只保留干净电影画面与底部安全区双行同步字幕。
4. **景别、构图与光影节奏交替（每镜 5～8 秒）**：
   - 一条 70～95 秒高完播成片安排 **10～14 镜**，严禁相邻两镜停在相同构图；
   - 按 `环境人物全景 → 器物/食物手部特写 → 回忆冷色调人物景 → 互动过肩景 → 劳作细节近景 → 孤独侧影 → 暖金日出终景` 交替切换，并用色温对比讲情绪（例如：**冰蓝雪夜 ↔ 暖黄热汤 ↔ 粉金晨光**）。

---

## 二、角色一致性铁律（Character Bible + 参考图锁脸）

1. **先写死不可变更的 `character_bible`**（锁定年龄性别 + 发型微特征 + 标志性服装材质配色 + 气质比例）：
   ```text
   a 26-year-old Chinese young man with neat slightly tousled short black hair, gentle tired warm eyes, subtle light stubble, wearing a dark olive quilted work jacket over a charcoal knit sweater and a faded dark denim canvas apron, realistic Makoto Shinkai anime film proportions
   ```
2. **主锚点参考图法**：先生成第 1 镜作为角色与画风锚点，肉眼确认无畸变、无杂字后，把第 1 镜作为参考图传入后续所有含主角的生图调用中，锁死人物脸型与绘画笔触。
3. **高质量主画多景别电影化切分技巧**：若单次生图额度有限（例如单窗口 3～5 张高质量 9:16 主画），**严禁用 HTML 报表凑数**，而应按电影剪辑思维对高分辨率主画做不同景别与光影调度（人物全景 / 环境空镜窗景 / 手部与热食特写 / 人物情绪特写 / 深夜蓝调 vs 清晨粉金日出调色），保证全片 100% 保持统一的电影画风与沉浸感！

---

## 三、3 套实测高赞 9:16 电影画风词库

### 风格 A：新海诚 / CoMix Wave 电影感厚涂动漫风（最适合温暖烟火、深夜治愈、现实打拼）
```text
Style suffix:
cinematic Japanese anime movie still, Makoto Shinkai and CoMix Wave Films inspired atmospheric lighting, rich painterly brushstrokes, volumetric warm tungsten glow contrasting with cool midnight blue, authentic contemporary Chinese everyday textures, shallow depth of field, subtle 35mm film grain, full-bleed 9:16 vertical composition, zero text, zero signage characters, zero numbers, zero UI overlays, no watermark
```

### 风格 B：写实温润手绘电影风（适合年代回忆、小镇故事、亲情羁绊）
```text
Style suffix:
hand-painted theatrical anime film still, soft nostalgic film halation, expressive character eyes and natural hand gestures, warm sunlit dust motes and authentic Chinese neighborhood details, painterly gouache shadows, full-bleed 9:16 vertical composition, zero text, zero numbers, zero UI overlays, no watermark
```

### 风格 C：冷峻悬疑现实主义电影分镜风（适合深夜独行、硬核冷门职业、命运反转）
```text
Style suffix:
emotional anime thriller film still, dramatic chiaroscuro rim lighting, deep indigo shadows with sharp tungsten highlights, rain-slicked reflections and authentic urban grit, expressive character silhouette, shallow depth of field, full-bleed 9:16 vertical composition, zero text, zero numbers, zero UI overlays, no watermark
```
