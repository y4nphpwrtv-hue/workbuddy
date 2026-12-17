# Windows 环境准备：装 playwright / playwright_stealth / Chromium，检查 ffmpeg。
# 用法（PowerShell）：
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1
# 与 Linux 版 setup.sh 的差别：Windows 有原生桌面，**不需要** xvfb。
$ErrorActionPreference = "Continue"

Write-Host "[setup] 检查 Python"
$py = $null
foreach ($c in @("python", "python3", "py")) {
    if (Get-Command $c -ErrorAction SilentlyContinue) { $py = $c; break }
}
if (-not $py) {
    Write-Host "[setup] 未找到 Python。请先安装 Python 3.8+："
    Write-Host "        winget install Python.Python.3.12"
    exit 3
}
& $py --version

# ---------- playwright / playwright_stealth ----------
$need = $false
foreach ($mod in @("playwright", "playwright_stealth")) {
    & $py -c "import $mod" 2>$null
    if ($LASTEXITCODE -ne 0) { $need = $true; Write-Host "[setup] 缺少 $mod" }
}

if ($need) {
    Write-Host "[setup] 安装 playwright / playwright_stealth"
    & $py -m pip install --quiet playwright playwright_stealth
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[setup] pip 安装失败。若报 PEP 668 / externally-managed，"
        Write-Host "        建议建虚拟环境后重试："
        Write-Host "          $py -m venv .venv"
        Write-Host "          .\.venv\Scripts\Activate.ps1"
        Write-Host "          pip install playwright playwright_stealth"
        exit 3
    }
} else {
    Write-Host "[setup] playwright 已就绪"
}

# ---------- Chromium ----------
Write-Host "[setup] 安装 Chromium（有头模式需要，约 150MB）"
& $py -m playwright install chromium
if ($LASTEXITCODE -ne 0) {
    Write-Host "[setup] Chromium 安装失败，检查网络后重试。"
    exit 3
}

# ---------- ffmpeg ----------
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
    }
}

Write-Host ""
Write-Host "[setup] 完成"
Write-Host "[setup] 提醒：Windows 版走原生桌面，**不需要 xvfb**。"
Write-Host "[setup]       但有头浏览器要求进程跑在交互式桌面会话里——"
Write-Host "[setup]       从 WorkBuddy 桌面端启动没问题；纯 SSH / 服务会话会启动失败。"
