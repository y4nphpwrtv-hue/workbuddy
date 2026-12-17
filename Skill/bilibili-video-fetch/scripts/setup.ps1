# Windows 环境准备：检查 Python 与 ffmpeg/ffprobe。
# 用法（PowerShell）：
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1
# 本 Skill 零 pip 依赖，只用 Python 标准库 + ffmpeg/ffprobe。
$ErrorActionPreference = "Continue"

Write-Host "[setup] 检查 Python"
$py = $null
foreach ($c in @("python", "python3", "py")) {
    $found = Get-Command $c -ErrorAction SilentlyContinue
    if ($found) { $py = $c; break }
}
if (-not $py) {
    Write-Host "[setup] 未找到 Python。请先安装 Python 3.8+："
    Write-Host "        winget install Python.Python.3.12"
    exit 3
}
& $py --version
& $py -c "import json,urllib.request,http.cookiejar,shutil,subprocess; print('[setup] Python 标准库就绪')"

Write-Host "[setup] 检查 ffmpeg / ffprobe"
$missing = @()
foreach ($bin in @("ffmpeg", "ffprobe")) {
    if (-not (Get-Command $bin -ErrorAction SilentlyContinue)) { $missing += $bin }
}

if ($missing.Count -gt 0) {
    Write-Host ("[setup] 缺少：" + ($missing -join ", "))
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Host "[setup] 尝试用 winget 安装 ffmpeg（需要联网，可能弹 UAC）"
        winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
    } else {
        Write-Host "[setup] 未检测到 winget，请手动安装 ffmpeg："
        Write-Host "        1) 下载 https://www.gyan.dev/ffmpeg/builds/ 的 essentials 包"
        Write-Host "        2) 解压到 C:\ffmpeg"
        Write-Host "        3) 把 C:\ffmpeg\bin 加入系统 PATH"
        exit 3
    }
}

foreach ($bin in @("ffmpeg", "ffprobe")) {
    if (-not (Get-Command $bin -ErrorAction SilentlyContinue)) {
        Write-Host "[setup] $bin 仍缺失。装好后重开一个 PowerShell 窗口再试（PATH 需重新加载）。"
        exit 3
    }
}

Write-Host "[setup] 完成"
