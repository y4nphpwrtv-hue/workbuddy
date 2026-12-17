---
name: bilibili-video-fetch
description: Fetch Bilibili (哔哩哔哩 / B站) videos from a share link, b23.tv short link, BV/av id, or share text — get raw metadata JSON, watermark-free MP4 at the best available resolution (multi-part videos supported), subtitles when available, and extracted keyframes for reading on-screen slides or subtitles. Use when the user shares a bilibili.com or b23.tv link and wants to download, archive, analyze, transcribe, or replicate the video's content. Not for uploading, posting, or bypassing paid/member-only content.
description_zh: 从 B 站分享链接、b23.tv 短链、BV/av 号或分享文案抓取内容——拿到原始元信息 JSON、无水印 MP4（自动选最高可用清晰度，支持多 P 批量）、字幕（需登录）和关键帧，用于读取视频里的课件、字幕或画面内容。用户给 bilibili.com / b23.tv 链接时使用。不支持上传发布，也不绕过付费或大会员内容。
description_en: Fetch Bilibili videos from a share link, b23.tv short link, or BV/av id — raw metadata JSON, watermark-free MP4 at best available resolution (multi-part supported), subtitles when available, and extracted keyframes. Not for uploading or bypassing paid content.
version: "1.0.0"
---

# 哔哩哔哩视频抓取

把一条 B 站链接变成可用的本地素材：原始元信息、无水印视频、字幕、关键帧。

## 能力边界

只做**读取**：抓元信息、下载视频、取字幕、抽帧。不做上传、发布、投币、点赞、评论等任何写操作，也**不绕过付费、充电专属、大会员或地区限制**的内容。遇到「帮我把视频发到 B 站」「帮我下载付费课程」这类请求，直接说明本 Skill 不支持。

## 为什么不能直接用 yt-dlp

B 站对**浏览器 UA 且没有 cookie** 的 API 请求一律返回 `412 Precondition Failed`，而 yt-dlp 默认就带浏览器 UA，所以直接跑必然失败：

```
ERROR: [BiliBili] 1Funt6YEZd: Unable to download webpage: HTTP Error 412
```

实测的 UA 规律（同一接口、同一时刻）：

| User-Agent | 结果 |
|---|---|
| `Mozilla/5.0 ... Chrome/126 ...`（浏览器） | **412** |
| `python-requests/2.31.0` / `Python-urllib/3.x` | **412** |
| `curl/8.5.0` / `curl/7.88.1` | 200 |
| 空 UA（显式发送空字符串） | 200 |
| 浏览器 UA **+ 先用浏览器 UA 访问首页拿到 buvid3** | 200 |

所以本 Skill 的核心是：**API 用非浏览器 UA 直连，CDN 下载用浏览器 UA + Referer**，并在浏览器 UA 路径上先预热 cookie。

## 准备

零 pip 依赖，只用 Python 标准库 + ffmpeg/ffprobe。首次使用检查一下：

```bash
# Linux / macOS
bash "<skill_dir>/scripts/setup.sh"
```

```powershell
# Windows（PowerShell）
powershell -ExecutionPolicy Bypass -File "<skill_dir>\scripts\setup.ps1"
```

脚本会自动找 `python` / `python3` / `py`，缺 ffmpeg 时优先用 winget 装，装完要**重开一个终端**让 PATH 生效。

### 跨平台注意事项

| 项 | Linux / macOS | Windows |
|---|---|---|
| Python 命令 | `python3` | `python`（`py` 也行） |
| 路径分隔符 | `/` | `\` |
| 输出目录 | `--out ./bili` | `--out .\bili` |
| ffmpeg 来源 | apt / brew | winget（`Gyan.FFmpeg`）或手动解压后加 PATH |

脚本本身已做跨平台处理：ffmpeg/ffprobe 输出强制按 UTF-8 解码（Windows 默认 cp936 会解崩）、concat 列表里的路径转正斜杠、联系表用 image2 序号序列而非 glob（Windows 版 ffmpeg 不支持 `-pattern_type glob`）、文件名避开 Windows 保留设备名（CON/PRN/AUX/NUL/COM1-9/LPT1-9）并截断到 80 字符以防 MAX_PATH 超限。

## 抓取

```bash
python3 "<skill_dir>/scripts/fetch_bili.py" "<链接 / 分享文案 / BV号 / av号>" --out ./bili
```

输入可以是任意形式：整段分享文案、`https://b23.tv/xxx` 短链、`https://www.bilibili.com/video/BVxxx/?p=3`、纯 `BV1Funt6YEZd` 或 `av123456`。脚本自己解析。

### 分 P 控制

B 站一个视频常有多个分 P。**默认只抓第 1 P**（单 P 视频自动抓全部）。

| 参数 | 作用 |
|---|---|
| `--list` | 只列出分 P（序号 / 时长 / 标题），不下载 |
| `--page 3` | 只抓第 3 P |
| `--pages 1,3,5` 或 `--pages 1-5` | 抓指定分 P |
| `--all-pages` | 抓全部分 P |
| `--index` | 生成 `00-目录.md`（含每集时长 / 清晰度 / 大小对照表） |

### 其他参数

| 参数 | 作用 |
|---|---|
| `--quality 112` | 期望清晰度 qn：`120`=4K `116`=1080P60 `112`=1080P+ `80`=1080P `64`=720P `32`=480P `16`=360P。默认 112，实际以接口返回为准 |
| `--stream auto\|durl\|dash` | `auto`=取分辨率更高者（默认）；`durl`=整段 MP4；`dash`=音视频分轨，码率更高但需 ffmpeg 合并 |
| `--cookies cookies.txt` | Netscape 格式 cookie（登录态）。**未登录最高只能到 720P**，带 `SESSDATA` 才能取 1080P 与 AI 字幕 |
| `--no-video` | 只取元信息（几秒出结果） |
| `--no-subtitle` | 不取字幕 |
| `--verify` | 下载后做完整解码校验（`ffmpeg -f null`），慢但能确认文件没坏 |

### 清晰度：durl vs DASH

实测（未登录）同一视频：

| 流类型 | 拿到的最高清晰度 | 说明 |
|---|---|---|
| `durl`（fnval=1） | **720P** | 整段 MP4，已含音轨 |
| `DASH`（fnval=4048） | 480P | 音视频分轨，需合并 |

所以默认 `auto` 会落到 durl 的 720P。登录后 DASH 可到 1080P，此时 `auto` 会自动改选 DASH。

### 产物

| 文件 | 内容 |
|---|---|
| `summary.json` | 结构化摘要：标题、UP 主、时长、分 P 列表、播放/点赞/收藏/评论数、每个文件实际落地的清晰度与探测结果 |
| `view.json` | `/x/web-interface/view` 原始响应，字段最全，需要冷门信息时查它 |
| `videos/NN-标题.mp4` | 无水印视频，文件名带分 P 序号 |
| `sub_<lan>.srt` | 字幕（**仅登录态可得**，未登录时为空） |
| `00-目录.md` | 加 `--index` 时生成 |

`summary.json` 是首选入口——先读它，只有需要原始字段时才翻 `view.json`。

## 抽帧

拿到视频后，用抽帧脚本把画面变成可读的图片：

```bash
# 先看全篇结构：生成联系表（缩略图拼图）
python3 "<skill_dir>/scripts/extract_frames.py" ./bili/videos/01-xxx.mp4 --out ./bili/sheet --mode contact --cols 5

# 课件类视频：按场景切换抽帧，一页课件一帧
python3 "<skill_dir>/scripts/extract_frames.py" ./bili/videos/01-xxx.mp4 --out ./bili/frames --mode scene

# 录屏类视频：固定间隔抽帧
python3 "<skill_dir>/scripts/extract_frames.py" ./bili/videos/01-xxx.mp4 --out ./bili/frames --mode uniform --interval 2
```

模式怎么选：

| 视频类型 | 模式 | 理由 |
|---|---|---|
| 课件讲解、PPT 演示 | `scene` | 翻页会触发场景切换，一页一帧不重复 |
| 滚动录屏、实操演示 | `uniform` | 画面连续不切换，场景检测抽不到 |
| 不确定 / 先摸底 | `contact` | 一张拼图看完全篇，再决定细抽哪里 |

`scene` 的 `--threshold` 默认 0.35，越小越敏感（抽太少调到 0.2，太多调到 0.5）；`--offset` 默认后移 0.4 秒避开转场模糊帧。

产物是 `frames/` 下的 JPG 和一份 `frames.json`（记录每帧时间点）。**读图用 `Read` 工具逐张看**，不要只靠文件名推断内容。

## 典型流程

1. 跑 `fetch_bili.py --list`，确认链接有效、看清标题和分 P 列表
2. 确认要哪些分 P（单集 `--page N` / 全集 `--all-pages --index`）
3. 下载视频（多 P 建议加 `--verify`）
4. 先出 `contact` 联系表摸清结构，再按需 `scene` / `uniform` 细抽
5. 逐帧读图，把画面文字整理出来

## 排错

| 现象 | 原因 | 处理 |
|---|---|---|
| 退出码 2 | 输入里没有 BV/av 号，短链也解析不出 | 让用户重新复制一次分享链接 |
| 退出码 3 | 缺 ffmpeg / ffprobe | Linux/macOS 跑 `setup.sh`；Windows 跑 `setup.ps1`，装完重开终端 |
| 退出码 4 | 全部 UA 都被 412 拦了 | 隔几分钟重试；仍失败就换一条链接判断是普遍风控还是单条被限 |
| 退出码 5 | 下载失败 | 直链带时效，重新跑一次即可；脚本已内置 3 次重试 |
| 退出码 6 | 内容不可用（`-404` 不存在 / `62002` 不可见 / `-10403` 地区限制 / `62012` 付费 / `-400` BV 号写错） | 确认链接；付费或地区限制内容本 Skill 不处理 |
| 只能拿到 720P | 未登录 | 这是 B 站对未登录 web 的上限；要 1080P 得自己提供登录 cookie |
| `subtitles` 为空 | 未登录 | AI 字幕需要登录态（接口 `need_login_subtitle`） |
| 下载到 150 字节的垃圾文件 | CDN 缺 Referer 或 UA 不对 | 正常流程不会发生；脚本已强制浏览器 UA + Referer |
| 标题写「全 N 集」但分 P 只有几十个 | 系列课程散在 UP 主页多个视频里 | 用 `--list` 看单个 BV 的真实分 P 数；其余集数需另找 BV |

**不要**在失败后自行改用 yt-dlp、第三方解析站或抓包工具——412 的成因就是 UA，绕开 UA 才是正解，其他路只会把问题复杂化。

## 使用提醒

- 视频内容版权归原作者所有。抓取结果用于个人学习、存档或分析，不要二次分发或商用。
- 付费课程、充电专属、大会员内容不要抓；UP 主声明「免费分享」的内容也仅限个人学习。
- 直链带时效参数，拿到后尽快下载，不要把 URL 存下来隔天再用。
- 多 P 长视频体积大，先用 `--list` 看清总时长再决定是否 `--all-pages`。
- 抽帧后图片很多，先用联系表定位，只细看需要的部分，避免把大量图片塞进上下文。
