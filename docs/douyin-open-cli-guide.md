# 抖音官方 CLI（`douyin-open-cli`）实操手册

本手册整理自抖音开放平台官方客户端 `douyin-open-cli`（已实测 v1.0.4）与日常选题、分析、投稿的真实踩坑经验，方便后续随时查阅或在新机器上快速复现。

---

## 1. 安装与更新

### macOS / Linux

```sh
tmp_dir="$(mktemp -d)"
curl --fail --location --proto '=https' --proto-redir '=https' \
  'https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/install.sh' \
  --output "$tmp_dir/install.sh" &&
sh "$tmp_dir/install.sh"

export PATH="$HOME/.local/bin:$PATH"
douyin-open-cli --version
```

- 默认安装路径：`~/.local/bin/douyin-open-cli`
- 配套官方 Skill：`~/.agents/skills/douyin-open-cli/`
- 检查并升级：

```sh
douyin-open-cli self update --check
douyin-open-cli self update
```

### Windows（PowerShell）

参考官方安装指南：  
https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/douyin-open-cli-installation-guide.md

---

## 2. 扫码登录与状态核验

```sh
# 交互终端直接登录
douyin-open-cli auth login

# 自动化 / Agent 非阻塞登录
douyin-open-cli auth login --begin      # 生成二维码 PNG，约 10 分钟有效
douyin-open-cli auth login --complete   # 手机确认授权后核对

# 查看登录状态与授权账号
douyin-open-cli auth status
douyin-open-cli user profile
```

> **安全提醒**：访问令牌有效期约 6 小时，业务命令过期前会自动尝试续期；如提示需重新授权再重新扫码。切勿打印、截图或提交本地认证文件与 token 到 Git 仓库。

---

## 3. 选题与复盘高频命令

### 搜索近 7 天高赞视频（V3 搜索）

```sh
# sort-type: 0=综合, 1=最多点赞, 2=最新发布
# publish-time: 0=不限, 1=一天内, 7=七天内, 180=半年内
douyin-open-cli search video --keyword "AI" --publish-time 7 --sort-type 1 --count 10
douyin-open-cli search all --keyword "科技" --publish-time 7 --sort-type 1 --count 10
douyin-open-cli search image-text --keyword "提示词" --sort-type 1 --count 10
```

### 提取视频正文文本与详情

```sh
douyin-open-cli video get --video-id <作品ID>
douyin-open-cli video text --video-id <作品ID>
```

### 查评论区痛点（用于方案五选题或作品复盘）

```sh
douyin-open-cli comment list --video-id <作品ID> --page-size 20
douyin-open-cli comment reply-list --video-id <作品ID> --comment-id <父评论ID> --page-size 20
```

### 查本人已发布作品与个人记录

```sh
douyin-open-cli video list --count 20
douyin-open-cli user favorites --count 20
douyin-open-cli user likes --count 20
douyin-open-cli user follower-count
```

---

## 4. 安全投稿流程（带自定义封面 + 仅自己可见）

推荐使用本仓库封装好的 `scripts/publish_video.py`，若需手动调用官方命令，按以下 3 步执行：

```sh
# 1) 上传本地视频（返回加密 video_id）
douyin-open-cli video upload --file /abs/path/video.mp4 --yes

# 2) 上传本地封面图（返回 image_id）
douyin-open-cli video upload-image --file /abs/path/cover.png --yes

# 3) 写入无 BOM UTF-8 的 publish.json 后投稿
#    private_status: 0=所有人可见, 1=仅自己可见, 2=好友可见
douyin-open-cli video publish --data @publish.json --yes
```

> **重要避坑**：
> 1. `custom_cover_image_url` 必须填 `video upload-image` 返回的 `image_id`，不能填普通网址或本地文件路径。
> 2. 上传返回的加密 `video_id`（形如 `@9Vx...`）与发布后返回的纯数字作品 ID（形如 `771535...`）不是同一个字段，不要混用。
> 3. 投稿刚受理时，`video list` / `video get` 可能暂未出现（平台正在转码审核，且私密作品可能延迟返回），以手机抖音 App「我 → 私密」实测为准。
> 4. 任何写入超时或结果不确定时，先核对作品列表，不要盲目重试导致重复投稿。

---

## 5. 官方 CLI 已知能力边界

- **支持**：扫码授权、V3 搜索（综合/视频/图文/用户/图搜）、本人作品与详情/文本提取、收藏/喜欢/观看与搜索历史、评论查询与回复、上传视频与封面并投稿、AI 分身管理。
- **不支持**：他人视频 MP4 原片下载、音乐搜索自动配乐、直播开播/推流。因此本仓库所有制作方案均基于「官方公开元数据 + 原创重组剪辑 + 原创无版权背景音」合规路线设计。
