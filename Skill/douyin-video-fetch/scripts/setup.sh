#!/usr/bin/env bash
# 安装 douyin-video-fetch 所需依赖。仅首次需要。
set -euo pipefail

echo "[setup] 检查 Python"
python3 --version

need_install=0
python3 -c "import playwright" 2>/dev/null || need_install=1
python3 -c "import playwright_stealth" 2>/dev/null || need_install=1

if [ "$need_install" = "1" ]; then
  echo "[setup] 安装 playwright / playwright_stealth"
  # PEP 668 环境需要 --break-system-packages
  python3 -m pip install --quiet playwright playwright_stealth \
    || python3 -m pip install --quiet --break-system-packages playwright playwright_stealth \
    || sudo python3 -m pip install --quiet --break-system-packages playwright playwright_stealth
else
  echo "[setup] playwright 已就绪"
fi

echo "[setup] 安装 Chromium"
python3 -m playwright install chromium || sudo python3 -m playwright install chromium

# 有头模式需要显示环境
if ! command -v xvfb-run >/dev/null 2>&1; then
  echo "[setup] 未找到 xvfb-run，尝试安装（无显示环境时必需）"
  (apt-get install -y -qq xvfb >/dev/null 2>&1 \
    || sudo apt-get install -y -qq xvfb >/dev/null 2>&1) || \
    echo "[setup] xvfb 安装失败；若本机已有图形环境可忽略"
fi

echo "[setup] 检查 ffmpeg"
if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "[setup] 未找到 ffmpeg，抽帧脚本需要它"
  (apt-get install -y -qq ffmpeg >/dev/null 2>&1 \
    || sudo apt-get install -y -qq ffmpeg >/dev/null 2>&1) || true
fi

echo "[setup] 完成"
