#!/usr/bin/env python3
"""抓取抖音视频：短链/ID -> detail.json + 无水印 MP4 + 元信息摘要。

流程：解析短链得到 aweme_id -> 有头浏览器 + stealth 打开详情页 ->
拦截 aweme/v1/web/aweme/detail 响应体 -> 从 bit_rate 选最高码率直链 ->
带 Referer 下载。

用法：
    python3 fetch_douyin.py <链接或ID> [--out DIR] [--quality 1080|720|any] [--no-video]

退出码：0 成功；2 参数错误；3 依赖缺失；4 页面未返回 detail；5 下载失败。
"""

import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

# Windows 控制台默认 cp936，遇到 ffmpeg/浏览器输出里的非 GBK 字符会抛
# UnicodeEncodeError；统一改成 UTF-8 且不因个别字符失败
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
REFERER = "https://www.douyin.com/"
DETAIL_KEY = "aweme/v1/web/aweme/detail"


def log(msg):
    print("[douyin] " + msg, file=sys.stderr, flush=True)


def resolve_id(text):
    """从分享文案、短链或纯 ID 中取出 aweme_id。"""
    text = text.strip()
    m = re.search(r"/video/(\d{15,22})", text)
    if m:
        return m.group(1)
    m = re.search(r"^(\d{15,22})$", text)
    if m:
        return m.group(1)

    # 短链：跟随重定向，从 Location 里取 ID
    m = re.search(r"https?://v\.douyin\.com/[A-Za-z0-9_-]+/?", text)
    if not m:
        return None
    short = m.group(0)
    try:
        req = urllib.request.Request(short, headers={"User-Agent": UA})
        # 不自动跟随，自己看 Location
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **kw):
                return None
        opener = urllib.request.build_opener(NoRedirect)
        try:
            opener.open(req, timeout=20)
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location", "")
            m2 = re.search(r"/video/(\d{15,22})", loc)
            if m2:
                return m2.group(1)
    except Exception as e:
        log("短链解析失败：%s" % e)
    return None


async def capture_detail(aweme_id, timeout_s=90):
    """有头浏览器打开详情页，拦截 detail 接口响应体。"""
    from playwright.async_api import async_playwright
    from playwright_stealth import Stealth

    got = {"j": None}

    async with Stealth().use_async(async_playwright()) as p:
        browser = await p.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
        )
        ctx = await browser.new_context(
            user_agent=UA,
            viewport={"width": 1500, "height": 900},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
        )
        page = await ctx.new_page()

        async def on_response(resp):
            if DETAIL_KEY in resp.url and not got["j"]:
                try:
                    body = await resp.body()
                    j = json.loads(body)
                    if j.get("aweme_detail"):
                        got["j"] = j
                except Exception as e:
                    log("读取 detail 响应失败：%s" % e)

        page.on("response", on_response)

        url = "https://www.douyin.com/video/%s" % aweme_id
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=timeout_s * 1000)
        except Exception as e:
            log("页面加载异常（继续等待接口）：%s" % e)

        # 轮询等待 detail 接口返回
        rounds = max(1, timeout_s // 3)
        for _ in range(rounds):
            await page.wait_for_timeout(3000)
            if got["j"]:
                break

        cookies = await ctx.cookies()
        await browser.close()

    return got["j"], cookies


def pick_video_url(aweme, quality="1080"):
    """从 bit_rate 列表里挑最合适的直链。"""
    video = aweme.get("video") or {}
    bit_rates = video.get("bit_rate") or []

    def height_of(item):
        play = item.get("play_addr") or {}
        return int(play.get("height") or item.get("play_addr", {}).get("data_size") or 0)

    candidates = []
    for item in bit_rates:
        play = item.get("play_addr") or {}
        urls = play.get("url_list") or []
        if urls:
            candidates.append({
                "height": int(play.get("height") or 0),
                "width": int(play.get("width") or 0),
                "bit_rate": int(item.get("bit_rate") or 0),
                "data_size": int(play.get("data_size") or 0),
                "urls": urls,
            })

    if not candidates:
        play = video.get("play_addr") or {}
        urls = play.get("url_list") or []
        if urls:
            candidates.append({
                "height": int(play.get("height") or 0),
                "width": int(play.get("width") or 0),
                "bit_rate": 0,
                "data_size": int(play.get("data_size") or 0),
                "urls": urls,
            })

    if not candidates:
        return None

    want = {"1080": 1080, "720": 720}.get(quality)
    if want:
        exact = [c for c in candidates if c["height"] == want]
        if exact:
            return max(exact, key=lambda c: c["bit_rate"])
    return max(candidates, key=lambda c: (c["height"], c["bit_rate"]))


def download(urls, dest, timeout=600):
    """带 Referer 下载，逐个 URL 尝试。"""
    last_err = None
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Referer": REFERER,
                "Accept": "*/*",
            })
            with urllib.request.urlopen(req, timeout=timeout) as resp, \
                    open(dest, "wb") as f:
                total = 0
                while True:
                    chunk = resp.read(1024 * 256)
                    if not chunk:
                        break
                    f.write(chunk)
                    total += len(chunk)
            if total > 10000:
                return total
            log("文件过小（%d 字节），换下一个地址" % total)
        except Exception as e:
            last_err = e
            log("下载失败，换下一个地址：%s" % e)
    raise RuntimeError("所有地址均下载失败：%s" % last_err)


def summarize(aweme):
    video = aweme.get("video") or {}
    author = aweme.get("author") or {}
    music = aweme.get("music") or {}
    stats = aweme.get("statistics") or {}
    return {
        "aweme_id": aweme.get("aweme_id"),
        "desc": aweme.get("desc"),
        "create_time": aweme.get("create_time"),
        "duration_ms": aweme.get("duration"),
        "author": {
            "nickname": author.get("nickname"),
            "uid": author.get("uid"),
            "sec_uid": author.get("sec_uid"),
            "signature": author.get("signature"),
        },
        "video": {
            "ratio": video.get("ratio"),
            "width": video.get("width"),
            "height": video.get("height"),
            "duration": video.get("duration"),
            "cover": ((video.get("cover") or {}).get("url_list") or [None])[0],
        },
        "music": {
            "title": music.get("title"),
            "author": music.get("author"),
        },
        "statistics": {
            "digg_count": stats.get("digg_count"),
            "comment_count": stats.get("comment_count"),
            "share_count": stats.get("share_count"),
            "collect_count": stats.get("collect_count"),
        },
        "is_image_post": bool(aweme.get("images")),
        "image_count": len(aweme.get("images") or []),
        "has_subtitle": bool(aweme.get("video", {}).get("subtitle_infos")),
    }


def x_display_alive():
    """DISPLAY 变量存在不代表 X server 真的在跑（容器里常见 DISPLAY=:0 但无 server）。"""
    if sys.platform == "win32":
        # Windows 没有 X11，有头浏览器直接用原生桌面会话即可
        return True
    disp = os.environ.get("DISPLAY")
    if not disp:
        return False
    # :0 / :0.0 -> /tmp/.X11-unix/X0
    num = disp.split(":")[-1].split(".")[0]
    if not num.isdigit():
        return True  # 形如 host:0，走 TCP，交给浏览器自己判断
    return os.path.exists("/tmp/.X11-unix/X%s" % num)


def ensure_display():
    """有头浏览器必须有可用的 X 显示环境。缺失时自动套 xvfb-run 重跑自己。"""
    if sys.platform == "win32":
        # Windows：不需要 X server / xvfb。前提是当前进程跑在交互式桌面会话里
        # （WorkBuddy 桌面端正常启动即满足；纯 SSH / 服务会话里跑会启动失败）
        return
    if x_display_alive():
        return
    if os.environ.get("DOUYIN_XVFB_WRAPPED"):
        log("xvfb 已包裹但仍无可用显示环境，放弃。")
        sys.exit(3)
    import shutil
    xvfb = shutil.which("xvfb-run")
    if not xvfb:
        log("无可用显示环境且未找到 xvfb-run；有头模式无法启动。"
            "请先跑 setup.sh，或在有图形环境的机器上运行。")
        sys.exit(3)
    log("无可用显示环境，自动使用 xvfb-run 重启")
    env = dict(os.environ)
    env["DOUYIN_XVFB_WRAPPED"] = "1"
    env.pop("DISPLAY", None)
    os.execve(xvfb, [xvfb, "-a", sys.executable, os.path.abspath(__file__)] + sys.argv[1:], env)


def main():
    ensure_display()

    ap = argparse.ArgumentParser(description="抓取抖音视频元信息与无水印文件")
    ap.add_argument("target", help="分享文案、短链或 aweme_id")
    ap.add_argument("--out", default=".", help="输出目录（默认当前目录）")
    ap.add_argument("--quality", default="1080", choices=["1080", "720", "any"],
                    help="优先分辨率，缺失时自动回退到最高可用")
    ap.add_argument("--no-video", action="store_true", help="只取元信息，不下载视频")
    ap.add_argument("--timeout", type=int, default=90, help="等待接口的秒数")
    args = ap.parse_args()

    aweme_id = resolve_id(args.target)
    if not aweme_id:
        log("无法从输入解析出视频 ID：%s" % args.target)
        return 2
    log("视频 ID：%s" % aweme_id)

    try:
        import playwright  # noqa: F401
        import playwright_stealth  # noqa: F401
    except ImportError as e:
        log("缺少依赖：%s（Linux/macOS 跑 scripts/setup.sh，"
            "Windows 跑 scripts/setup.ps1）" % e)
        return 3

    os.makedirs(args.out, exist_ok=True)

    detail, cookies = asyncio.run(capture_detail(aweme_id, args.timeout))
    if not detail:
        log("页面未返回 detail 接口数据。可能被风控拦截，稍后重试。")
        return 4

    aweme = detail["aweme_detail"]
    detail_path = os.path.join(args.out, "detail.json")
    with open(detail_path, "w", encoding="utf-8") as f:
        json.dump(detail, f, ensure_ascii=False, indent=1)

    with open(os.path.join(args.out, "cookies.json"), "w", encoding="utf-8") as f:
        json.dump(cookies, f, ensure_ascii=False)

    summary = summarize(aweme)
    picked = pick_video_url(aweme, args.quality)
    if picked:
        summary["picked"] = {
            "height": picked["height"],
            "width": picked["width"],
            "bit_rate": picked["bit_rate"],
            "data_size": picked["data_size"],
        }
    summary_path = os.path.join(args.out, "summary.json")
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    log("元信息已写入 %s" % summary_path)
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    if args.no_video:
        return 0
    if not picked:
        log("未找到可下载的视频地址（可能是图文作品）")
        return 0

    ext = ".mp4"
    dest = os.path.join(args.out, "video%s" % ext)
    try:
        size = download(picked["urls"], dest)
    except Exception as e:
        log("下载失败：%s" % e)
        return 5

    log("视频已保存 %s（%.1f MB，%dx%d）"
        % (dest, size / 1048576, picked["width"], picked["height"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
