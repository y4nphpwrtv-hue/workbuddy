---
name: douyin-video-fetch
description: Fetch Douyin (抖音) videos from a share link, short link, or aweme_id — get the raw metadata JSON, a watermark-free MP4 at the best available resolution, and extracted keyframes for reading on-screen slides or subtitles. Use when the user shares a v.douyin.com link or Douyin share text and wants to download, analyze, transcribe, or replicate the video's content. Not for uploading or posting.
description_zh: 从抖音分享链接、短链或视频 ID 抓取内容——拿到原始元信息 JSON、无水印 MP4（可选最高清晰度）和关键帧，用于读取视频里的课件、字幕或画面内容。用户提供 v.douyin.com 链接或抖音分享文案时使用。不支持上传或发布。
description_en: Fetch Douyin videos from a share link, short link, or aweme_id — raw metadata JSON, watermark-free MP4 at best available resolution, and extracted keyframes for reading slides or subtitles. Not for uploading or posting.
version: "1.0.0"
---

# 抖音视频抓取

把一条抖音链接变成可用的本地素材：原始元信息、无水印视频、关键帧。

## 能力边界

只做**读取**：抓元信息、下载视频、抽帧。不做上传、发布、点赞、评论等任何写操作，也不绕过付费或私享内容的访问限制。遇到「帮我把视频发到抖音」这类请求，直接说明本 Skill 不支持。

## 为什么不能直接用 yt-dlp

抖音对详情接口有风控。实测结论：

| 做法 | 结果 |
|---|---|
| `yt-dlp` 直接下 | 403 `Fresh cookies needed` |
| headless Playwright 拦截接口 | 响应体长度为 0，接口直接返回空 |
| **有头浏览器 + stealth 插件** | **能拿到完整 detail JSON** |

所以本 Skill 的核心是**有头浏览器 + `playwright_stealth`**，在真实渲染环境里拦截 `aweme/v1/web/aweme/detail` 的响应体。这条路走通的前提是本机有显示环境（真桌面或 `xvfb`）。

## 准备

首次使用先装依赖：

```bash
# Linux / macOS
bash "<skill_dir>/scripts/setup.sh"
```

```powershell
# Windows（PowerShell）
powershell -ExecutionPolicy Bypass -File "<skill_dir>\scripts\setup.ps1"
```

`<skill_dir>` 是本文件所在目录。脚本会装 `playwright`、`playwright_stealth`、Chromium，并在缺少时补 `xvfb` 和 `ffmpeg`。Windows 版 `setup.ps1` **不装 xvfb**——Windows 有原生桌面，不需要 X server。

### 跨平台差异

| 项 | Linux / macOS | Windows |
|---|---|---|
| 显示环境 | 需要真桌面或 `xvfb`；脚本自动探测并套 `xvfb-run` | **原生桌面，不需要 xvfb** |
| Python 命令 | `python3` | `python`（`py` 也行） |
| 路径分隔符 | `/` | `\` |
| Chromium 下载 | `~/.cache/ms-playwright` | `%USERPROFILE%\AppData\Local\ms-playwright` |
| ffmpeg 来源 | apt / brew | winget（`Gyan.FFmpeg`）或手动解压加 PATH |

**Windows 上的关键约束**：有头浏览器（`headless=False`）要求进程跑在**交互式桌面会话**里。从 WorkBuddy 桌面端启动没问题；如果在纯 SSH、服务账户或无桌面的会话里跑，Chromium 会启动失败——这种情况下和 Linux 一样需要虚拟显示，Windows 上没有等价 xvfb 的方案，只能改用有桌面会话的机器。

脚本已做跨平台处理：启动时按 `sys.platform` 分流显示环境检查（Windows 直接跳过 X11 探测）、stdout/stderr 强制 UTF-8（Windows 控制台默认 cp936 会因非 GBK 字符抛 `UnicodeEncodeError`）、显式导入 `urllib.error`、抽帧脚本用 image2 序号序列而非 glob（Windows 版 ffmpeg 不支持 `-pattern_type glob`）。

## 抓取

```bash
python3 "<skill_dir>/scripts/fetch_douyin.py" "<链接或分享文案>" --out ./dy
```

输入可以是任意形式：分享文案整段（`0.23 【抖音精选】... https://v.douyin.com/xxx/`）、短链、或 19 位纯数字 ID。脚本会自己解析出 `aweme_id`。

显示环境**不用手动处理**：Linux/macOS 上脚本启动时会探测 X server 是否真实可用（容器里常见 `DISPLAY=:0` 但根本没有 server），不可用时自动套 `xvfb-run` 重启自己。Windows 上直接跳过这一步。

常用参数：

| 参数 | 作用 |
|---|---|
| `--quality 1080` | 优先 1080P，缺失时自动回退到最高可用（默认） |
| `--quality 720` | 只要 720P |
| `--no-video` | 只取元信息，不下载视频（快，几秒出结果） |
| `--timeout 90` | 等待接口的秒数 |

### 产物

| 文件 | 内容 |
|---|---|
| `summary.json` | 结构化摘要：标题、作者、时长、分辨率、封面、点赞评论数、是否图文 |
| `detail.json` | 接口原始响应，字段最全，需要冷门信息时查它 |
| `video.mp4` | 无水印视频，按 `bit_rate` 列表选的最高码率 |
| `cookies.json` | 本次会话 cookie，仅供排查问题 |

`summary.json` 是首选入口——先读它，只有需要原始字段时才翻 `detail.json`。

## 抽帧

拿到视频后，用抽帧脚本把画面变成可读的图片：

```bash
# 课件类视频：按场景切换抽帧，一页课件一帧
python3 "<skill_dir>/scripts/extract_frames.py" ./dy/video.mp4 --out ./dy/frames --mode scene

# 录屏类视频：固定间隔抽帧
python3 "<skill_dir>/scripts/extract_frames.py" ./dy/video.mp4 --out ./dy/frames --mode uniform --interval 2

# 先看全篇结构：生成联系表（缩略图拼图）
python3 "<skill_dir>/scripts/extract_frames.py" ./dy/video.mp4 --out ./dy/sheet --mode contact --cols 5
```

模式怎么选：

| 视频类型 | 模式 | 理由 |
|---|---|---|
| 课件讲解、PPT 演示 | `scene` | 翻页会触发场景切换，一页一帧不重复 |
| 滚动录屏、实操演示 | `uniform` | 画面连续不切换，场景检测抽不到 |
| 不确定 / 先摸底 | `contact` | 一张拼图看完全篇，再决定细抽哪里 |

`scene` 模式的 `--threshold` 默认 0.35，值越小越敏感。抽帧太少就调小到 0.2，太多就调大到 0.5。`--offset` 默认向后偏移 0.4 秒，用来避开转场瞬间的模糊帧。

产物是 `frames/` 目录下的 JPG 和一份 `frames.json`（记录每帧的时间点）。**读图用 `Read` 工具逐张看**，不要只靠文件名推断内容。

## 典型流程

1. 跑 `fetch_douyin.py --no-video`，先确认链接有效、看清标题和时长
2. 确认需要画面内容后再下载视频
3. 先出 `contact` 联系表摸清全篇结构
4. 按结构选 `scene` 或 `uniform` 细抽
5. 逐帧读图，把画面文字整理出来

## 排错

| 现象 | 原因 | 处理 |
|---|---|---|
| 退出码 3 | 依赖没装，或无可用显示环境且没有 `xvfb-run` | Linux/macOS 跑 `setup.sh`；Windows 跑 `setup.ps1`。Windows 上若报浏览器起不来，多半是当前会话没有交互式桌面 |
| 退出码 4 | 页面没返回 detail 接口 | 被风控。隔几分钟重试；仍失败就换一条链接验证是普遍问题还是单条被限 |
| 退出码 5 | 下载失败 | 直链有时效，重新跑一次抓取即可 |
| 短链解析失败 | 短链已失效 | 让用户重新复制一次分享链接 |
| 拿到的是图文作品 | 作品本身是图片 | `summary.json` 的 `is_image_post` 为 true，视频地址为空；改从 `detail.json` 的 `images` 字段取图 |

**不要**在失败后自行改用 `yt-dlp`、第三方解析站或抓包工具——这些路都验证过走不通，只会把问题复杂化。

## 使用提醒

- 视频内容版权归原作者所有。抓取结果用于个人学习、存档或分析，不要二次分发或商用。
- 直链带时效参数，拿到后尽快下载，不要把 URL 存下来隔天再用。
- 长视频抽帧后图片很多，先用联系表定位，只细看需要的部分，避免把大量图片塞进上下文。
