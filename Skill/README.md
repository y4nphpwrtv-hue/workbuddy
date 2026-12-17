# Skill

WorkBuddy 自定义技能集合，用于抓取视频平台的视频、字幕信息与抽帧。

## 包含技能

| 技能 | 用途 | 平台限制 |
|---|---|---|
| `bilibili-video-fetch` | 抓取哔哩哔哩视频：短链 / BV / av / 分 P 解析，批量下载全部或指定分 P，生成联系表 | 无 |
| `douyin-video-fetch` | 抓取抖音视频：短链 / aweme_id 解析，去水印最高码率下载，关键帧抽取 | 需交互式桌面会话（有头浏览器） |

## 安装

把对应技能目录复制到 WorkBuddy 的技能目录：

```bash
# Linux / macOS
cp -r bilibili-video-fetch ~/.codebuddy/skills/
cp -r douyin-video-fetch ~/.codebuddy/skills/

# Windows PowerShell
Copy-Item -Recurse bilibili-video-fetch $env:USERPROFILE\.codebuddy\skills\
Copy-Item -Recurse douyin-video-fetch $env:USERPROFILE\.codebuddy\skills\
```

然后安装依赖：

```bash
# Linux / macOS
bash ~/.codebuddy/skills/bilibili-video-fetch/scripts/setup.sh
bash ~/.codebuddy/skills/douyin-video-fetch/scripts/setup.sh

# Windows PowerShell
powershell -ExecutionPolicy Bypass -File $env:USERPROFILE\.codebuddy\skills\bilibili-video-fetch\scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File $env:USERPROFILE\.codebuddy\skills\douyin-video-fetch\scripts\setup.ps1
```

依赖项：Python 3.8+、ffmpeg（需在 PATH 中）、`requests`；抖音技能另需 `playwright` 与 Chromium。

## 用法

### 哔哩哔哩

```bash
python scripts/fetch_bili.py "https://b23.tv/xxxxx"              # 单个视频
python scripts/fetch_bili.py "BV1xxxxxxxxx" --list               # 只列出分 P
python scripts/fetch_bili.py "BV1xxxxxxxxx" --all-pages           # 下载全部分 P
python scripts/fetch_bili.py "BV1xxxxxxxxx" --pages 1,3,5-8       # 下载指定分 P
python scripts/fetch_bili.py "BV1xxxxxxxxx" --page 2              # 只下第 2 P
python scripts/fetch_bili.py "BV1xxxxxxxxx" --index               # 生成联系表
python scripts/fetch_bili.py "BV1xxxxxxxxx" --stream durl         # 强制 durl 流
python scripts/fetch_bili.py "BV1xxxxxxxxx" --cookies cookies.txt # 带登录态
```

未登录时 durl 最高 720P、DASH 最高 480P，`--stream auto` 自动取更高分辨率。

### 抖音

```bash
python scripts/fetch_douyin.py "https://v.douyin.com/xxxxx/"
python scripts/fetch_douyin.py "https://v.douyin.com/xxxxx/" --no-video   # 只要元数据
```

抖音站点会校验有头浏览器，脚本必须运行在交互式桌面会话中（Windows 上不能是后台服务或无桌面会话）。

### 抽帧

```bash
python scripts/extract_frames.py <视频路径> --out <输出目录> --count 12
```

## 退出码

| 码 | 含义 |
|---|---|
| 2 | 输入无法解析 |
| 3 | 依赖缺失 |
| 4 | 触发站点风控 |
| 5 | 下载失败 |
| 6 | 内容不可用 |

## 目录结构

```
Skill/
├── bilibili-video-fetch/
│   ├── SKILL.md
│   └── scripts/
│       ├── fetch_bili.py
│       ├── extract_frames.py
│       ├── setup.sh
│       └── setup.ps1
└── douyin-video-fetch/
    ├── SKILL.md
    └── scripts/
        ├── fetch_douyin.py
        ├── extract_frames.py
        ├── setup.sh
        └── setup.ps1
```
