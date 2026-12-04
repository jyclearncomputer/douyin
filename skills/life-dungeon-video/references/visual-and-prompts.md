# 「人生副本」视觉、画风与 AI 提示词规范

## 一、为什么头部「人生副本」账号几乎全用「16:9 横屏主画框」？

1. **叙事空间大**：人物、环境和关键道具（如十台旧手机与账本、凌晨雾气中的早餐车、雨夜玻璃倒影）可以同框讲故事。
2. **AI 生图构图稳**：16:9 横屏比例下，人物半身/中景不易出现畸形肢体或头顶被切。
3. **适配三段式 9:16 竖屏框架**：本方案剪辑脚本自动把 16:9 画面居中放置，上下用同画面高斯模糊铺满，天然留出顶部栏目名、下方同步字幕与醒目主题标题区，**绝不压住画面主体**。

---

## 二、角色一致性铁律（Character Bible）

生成整集 8～28 张图之前，**先写死一段不可变更的 `character_bible`**（建议中英双语，生图优先英文主提示词），每一镜都原样拼接：

```text
[角色定妆示例]
a 26-year-old Chinese young man with slightly messy short black hair, tired yet determined eyes, wearing a faded charcoal hoodie under a dark blue canvas apron, natural realistic facial proportions
```

- **锁定 4 要素**：年龄性别 + 发型脸型 + 固定外套/标志性配色 + 体型气质。
- **跨阶段变化**：仅在时间线跨越多年时做微调（如「加一件旧羽绒服」「头发更短」「换成干净白短袖」），保持脸部特征描述完全一致。
- **支持参考图的生图工具（即梦 / 可灵 / Nano Banana / MJ `--cref`）**：先生成 1 张角色正侧面定妆照作为 `Character Reference`，后续所有分镜绑定该参考图 + 统一种子/画风词。

---

## 三、3 套实测高赞画风词库（一个账号锁死 1 套！）

### 风格 A：日系写实厚涂动漫电影风（最通用：现实逆袭 / 副业赚钱 / 治愈成长）
> 对标样本：《靠代下单月入三万》（8.5W 赞）、《丑而自知的人》（17.4W 赞）

```text
Style suffix:
cinematic Japanese anime illustration, semi-realistic painterly shading, rich atmospheric lighting, detailed everyday Chinese urban environment, subtle film grain, moody warm-and-cool color contrast, clean composition, no text, no watermark, 16:9 aspect ratio
```

### 风格 B：暗黑粗线条讽刺漫风（最吸睛：猎奇荒诞 / 宿舍职场吐槽）
> 对标样本：《大学四年从不洗澡之人》（16.3W 赞，转赞比 204%）

```text
Style suffix:
gritty comic book illustration, bold dark ink outlines, muted desaturated palette with dramatic chiaroscuro shadows, expressive exaggerated realism, dense claustrophobic interior details, graphic novel texture, no text, no watermark, 16:9 aspect ratio
```

### 风格 C：高情绪写实电影分镜风（情感反转 / 家庭悬疑 / 真实年代感）
> 对标样本：《今天体验我的人生副本》（62.5W 赞）

```text
Style suffix:
emotional anime film still, Makoto Shinkai inspired dramatic lighting, melancholic cool blue shadows with warm tungsten highlights, expressive eyes and hands, authentic 2010s Chinese county town details, shallow depth of field, no text, no watermark, 16:9 aspect ratio
```

---

## 四、逐镜提示词组装公式

每一镜的 `image_prompt` 统一按以下 5 段拼装（导出脚本 `export_production_pack.py` 会自动合并 `character_bible` + 单镜画面 + `style_prompt`）：

```text
[景别 Shot Type] + [character_bible 角色定妆] + [具体动作与微表情] + [核心道具与环境细节] + [光线氛围] + [style_prompt 画风后缀]
```

### 景别交替节奏（防止画面单调）
- **第 1 镜（钩子镜）**：强烈视觉信息密度的**中景或近景特写**（一眼看清人物处境与核心道具）。
- **中段交替**：`中景环境 → 手部/道具特写（钱、账本、手机、蒸笼） → 人物面部情绪特写 → 双人对话正反打` 循环切换，不要连续 3 镜都是同一个正面中景！
- **结尾镜**：微拉远的**中远景背影或侧面日常定格**，留出余韵感。

---

## 五、80/20 静态图 + 图生视频（I2V）降本增效配比

无需每一镜都烧钱生成视频！实测头部爆款最划算的配比是：
- **第 1 镜（前 3 秒黄金钩子）**：强烈建议用图生视频生成 5 秒微动态（如蒸笼白雾升腾、手指在手机间快速切换、雨滴顺着玻璃滑落），瞬间拉高 3 秒完播。
- **高潮/转折 2～3 镜**：在冲突最高点或情绪低谷镜使用图生视频（5 秒慢推/人物抬头/翻页动作）。
- **其余 80% 镜头**：直接使用 16:9 静态插画，由 `build_life_dungeon_video.py` 自动施加柔和的 Ken Burns 慢推/慢拉/左右微摇运镜，成本直降 80%，成片质感依然稳如电影。

> **重要合规提醒**：所有由 AI 生成的插画或图生视频，严禁在提示词里夹带真人明星姓名或带水印文字；成片发布到抖音时，请按平台规范勾选/声明「内容由 AI 生成」与「虚构故事」。
