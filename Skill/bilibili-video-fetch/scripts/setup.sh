#!/usr/bin/env bash
# 安装 bilibili-video-fetch 所需依赖。仅首次需要。
# 本 Skill 只用 Python 标准库 + ffmpeg/ffprobe，没有 pip 依赖。
set -euo pipefail

echo "[setup] 检查 Python"
python3 --version
python3 -c "import json,urllib.request,http.cookiejar,shutil,subprocess" \
  && echo "[setup] Python 标准库就绪"

echo "[setup] 检查 ffmpeg / ffprobe"
missing=0
for bin in ffmpeg ffprobe; do
  if ! command -v "$bin" >/dev/null 2>&1; then
    echo "[setup] 缺少 $bin"
    missing=1
  fi
done

if [ "$missing" = "1" ]; then
  echo "[setup] 尝试安装 ffmpeg"
  (apt-get install -y -qq ffmpeg >/dev/null 2>&1 \
    || sudo apt-get install -y -qq ffmpeg >/dev/null 2>&1) || true
fi

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "[setup] ffmpeg 仍缺失。DASH 音视频合并与抽帧需要它，请手动安装。"
  exit 3
fi

echo "[setup] 完成"
