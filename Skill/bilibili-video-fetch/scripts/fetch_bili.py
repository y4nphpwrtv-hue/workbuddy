#!/usr/bin/env python3
"""抓取哔哩哔哩视频：元信息 + 无水印 MP4（自动选最高可用清晰度）+ 字幕。

为什么不用 yt-dlp：B 站对「浏览器 UA 且无 cookie」的请求返回 412，
yt-dlp 默认带浏览器 UA，所以直接跑必然 412。本脚本改用两条经验：

  1. API 接口（view / playurl）用 **非浏览器 UA**（curl/8.x 或空 UA）直连即可 200；
  2. CDN 下载（bilivideo.com）必须 **浏览器 UA + Referer**，否则 403。

清晰度策略：同时请求 durl（fnval=1，整段 MP4）与 DASH（fnval=4048，音视频分轨），
取分辨率更高的那个。实测未登录时 durl 最高 720P、DASH 最高仅 480P，
所以默认会落到 durl；带上登录 cookie 后 DASH 可到 1080P。

用法：
    python3 fetch_bili.py "<链接 / 分享文案 / BV号 / av号>" --out ./bili
    python3 fetch_bili.py BV1Funt6YEZd --out ./bili --all-pages
    python3 fetch_bili.py BV1Funt6YEZd --list
    python3 fetch_bili.py BV1Funt6YEZd --pages 1-5 --quality 80
    python3 fetch_bili.py BV1Funt6YEZd --cookies cookies.txt --all-pages

退出码：
    0 成功   2 输入无法解析   3 依赖缺失   4 接口被风控(412)
    5 下载失败   6 内容不可用（不存在 / 付费 / 地区限制）
"""

import argparse
import http.cookiejar
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
# API 用：浏览器 UA / python-urllib 默认 UA 都会 412，非浏览器 UA 直连 200
API_UAS = ["curl/8.5.0", "curl/7.88.1", "", BROWSER_UA]
REFERER = "https://www.bilibili.com/"
API_BASE = "https://api.bilibili.com"

# qn 清晰度码 -> 像素高度
QN_HEIGHT = {120: 2160, 116: 1080, 112: 1080, 80: 1080, 74: 720, 64: 720,
             32: 480, 16: 360, 6: 240}
QN_LABEL = {120: "4K", 116: "1080P60", 112: "1080P+", 80: "1080P", 74: "720P60",
            64: "720P", 32: "480P", 16: "360P", 6: "240P"}

BAD_CHARS = r'/\:*?"<>|'


class BiliError(Exception):
    def __init__(self, msg, code=1):
        super().__init__(msg)
        self.code = code


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

def build_opener(cookie_file=None):
    jar = http.cookiejar.MozillaCookieJar()
    if cookie_file:
        jar.load(cookie_file, ignore_discard=True, ignore_expires=True)
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar)), jar


def warm_cookies(opener):
    """用浏览器 UA 访问首页拿 buvid3 —— 只有浏览器 UA 才会收到 Set-Cookie，
    拿到后浏览器 UA 调 API 才不会 412。"""
    try:
        http_get(REFERER, ua=BROWSER_UA, opener=opener, timeout=20)
    except BiliError:
        pass


def http_get(url, ua=None, headers=None, opener=None, timeout=30):
    req = urllib.request.Request(url)
    if ua is not None:
        # 空字符串表示显式发空 UA（不能省略，否则 urllib 会补 python-urllib）
        req.add_header("User-Agent", ua)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    op = opener or urllib.request
    try:
        with op.open(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise BiliError("HTTP %s: %s" % (e.code, url[:90]), 4 if e.code == 412 else 5)


def api_get(path, params, opener, ua_index=None):
    """调用 B 站 API。自动在多个 UA 之间回退，绕开 412 风控。"""
    url = API_BASE + path + "?" + urllib.parse.urlencode(params)
    idxs = list(range(len(API_UAS))) if ua_index is None else [ua_index]
    last = None
    for i in idxs:
        ua = API_UAS[i]
        if ua == BROWSER_UA and ua_index is None:
            warm_cookies(opener)   # 浏览器 UA 必须先有 cookie
        try:
            raw = http_get(url, ua=ua, opener=opener)
        except BiliError as e:
            last = e
            if e.code == 4:      # 412，换下一个 UA
                continue
            raise
        try:
            data = json.loads(raw.decode("utf-8", "replace"))
        except json.JSONDecodeError:
            last = BiliError("接口返回非 JSON（可能被风控拦截）", 4)
            continue
        if data.get("code") == -412:
            last = BiliError("接口风控 -412", 4)
            continue
        if data.get("code") != 0:
            msg = data.get("message", "unknown")
            code = data.get("code")
            # -404 啥都木有 / 62002 不可见 / -10403 地区限制 / 62012 付费 / -400 参数错误(通常是BV不存在)
            if code in (-404, 62002, 62003, -10403, 62012, -400):
                raise BiliError("内容不可用：%s (code=%s)" % (msg, code), 6)
            raise BiliError("接口报错：%s (code=%s)" % (msg, code), 4)
        return data
    raise last or BiliError("接口不可用", 4)


# --------------------------------------------------------------------------
# 输入解析
# --------------------------------------------------------------------------

def resolve_input(text):
    """从分享文案 / 短链 / BV / av 中解析出 bvid 或 aid。"""
    text = (text or "").strip()
    m = re.search(r"(BV[0-9A-Za-z]{10})", text)
    if m:
        return {"bvid": m.group(1)}
    m = re.search(r"av(\d+)", text, re.I)
    if m:
        return {"aid": m.group(1)}

    # 短链：跟随重定向取最终 URL
    m = re.search(r"https?://(?:b23\.tv|bilibili\.com)/\S+", text)
    if not m:
        raise BiliError("无法从输入中解析出 BV 号或 av 号：%s" % text[:80], 2)
    url = m.group(0).rstrip("，,。;；)）\"'")
    req = urllib.request.Request(url, method="HEAD",
                                 headers={"User-Agent": BROWSER_UA})
    final = url
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            final = r.geturl()
    except urllib.error.HTTPError as e:
        final = e.geturl() or url
    except Exception:
        # HEAD 不被支持时退回 GET
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    url, headers={"User-Agent": BROWSER_UA}), timeout=20) as r:
                final = r.geturl()
        except Exception as e:
            raise BiliError("短链解析失败：%s" % e, 2)
    m = re.search(r"(BV[0-9A-Za-z]{10})", final)
    if m:
        return {"bvid": m.group(1)}
    m = re.search(r"av(\d+)", final, re.I)
    if m:
        return {"aid": m.group(1)}
    m = re.search(r"/video/(\d+)", final)
    if m:
        return {"aid": m.group(1)}
    raise BiliError("短链未解析出视频 ID：%s" % final[:120], 2)


def parse_pages(spec, total):
    """'1,3,5' / '1-5' / '2-' -> 页码列表"""
    out = []
    for part in (spec or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, _, b = part.partition("-")
            start = int(a) if a else 1
            end = int(b) if b else total
            out.extend(range(start, min(end, total) + 1))
        else:
            out.append(int(part))
    seen, res = set(), []
    for p in out:
        if 1 <= p <= total and p not in seen:
            seen.add(p)
            res.append(p)
    return res


# Windows 保留设备名：做文件名前缀会直接报「找不到文件」
WIN_RESERVED = {"CON", "PRN", "AUX", "NUL",
                "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8",
                "COM9", "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7",
                "LPT8", "LPT9"}
# 单段文件名上限：Windows MAX_PATH 260，留足目录余量
NAME_MAX = 80


def safe_name(name):
    for c in BAD_CHARS:
        name = name.replace(c, "_")
    name = name.strip().rstrip(".")
    if len(name) > NAME_MAX:
        name = name[:NAME_MAX].rstrip()
    if name.upper() in WIN_RESERVED or name.upper().split(".")[0] in WIN_RESERVED:
        name = "_" + name
    return name or "untitled"


# --------------------------------------------------------------------------
# 流选择与下载
# --------------------------------------------------------------------------

def get_streams(bvid, cid, qn, opener):
    """返回候选流列表：durl 整段 MP4 与 DASH 音视频分轨，取清晰度更高者。"""
    base = {"bvid": bvid, "cid": cid, "qn": qn}
    cands = []

    # 1) durl：整段 MP4，含音轨
    try:
        d = api_get("/x/player/playurl",
                    dict(base, fnval=1, platform="html5", high_quality=1), opener)
        dd = d.get("data") or {}
        durl = dd.get("durl") or []
        if durl:
            q = dd.get("quality", 0)
            height = QN_HEIGHT.get(q, 0)
            if not height:
                fm = re.search(r"(\d{3,4})", dd.get("format", "") or "")
                height = int(fm.group(1)) if fm else 0
            cands.append({
                "kind": "durl", "height": height, "qn": q,
                "label": QN_LABEL.get(q, str(q)),
                "urls": [seg["url"] for seg in durl],
                "sizes": [seg.get("size", 0) for seg in durl],
                "accept": dd.get("accept_description") or [],
            })
    except BiliError as e:
        if e.code not in (4,):
            raise

    # 2) DASH：视频 / 音频分轨，需 ffmpeg 合并
    try:
        d = api_get("/x/player/playurl", dict(base, fnval=4048, fourk=1), opener)
        dd = d.get("data") or {}
        dash = dd.get("dash") or {}
        vids = dash.get("video") or []
        auds = dash.get("audio") or []
        if vids and auds:
            def h(v):
                return v.get("height") or QN_HEIGHT.get(v.get("id"), 0)
            # 优先 AVC（兼容性最好），其次按高度、码率
            vids_sorted = sorted(vids, key=lambda v: (h(v),
                                                      v.get("bandwidth", 0)), reverse=True)
            best = vids_sorted[0]
            for v in vids_sorted:
                if h(v) == h(best) and str(v.get("codecs", "")).startswith("avc"):
                    best = v
                    break
            aud = sorted(auds, key=lambda a: a.get("bandwidth", 0), reverse=True)[0]
            q = best.get("id", dd.get("quality", 0))
            cands.append({
                "kind": "dash", "height": h(best), "qn": q,
                "label": QN_LABEL.get(q, str(q)),
                "video_url": best.get("baseUrl") or best.get("base_url"),
                "audio_url": aud.get("baseUrl") or aud.get("base_url"),
                "video_codec": best.get("codecs"),
                "accept": dd.get("accept_description") or [],
            })
    except BiliError as e:
        if e.code not in (4,):
            raise

    if not cands:
        raise BiliError("未取到可用流（可能需要登录或该视频受限）", 6)
    cands.sort(key=lambda c: c["height"], reverse=True)
    return cands


def pick_stream(cands, prefer="auto"):
    if prefer == "auto":
        return cands[0]
    for c in cands:
        if c["kind"] == prefer:
            return c
    return cands[0]


def download(url, dest, opener, referer=REFERER, retries=3):
    """CDN 下载：必须浏览器 UA + Referer，否则 403。"""
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": BROWSER_UA, "Referer": referer})
            with opener.open(req, timeout=60) as r, open(dest, "wb") as f:
                shutil.copyfileobj(r, f, length=1 << 20)
            if os.path.getsize(dest) > 1024:
                return True
        except Exception as e:
            err = e
        time.sleep(2 * attempt)
    raise BiliError("下载失败：%s" % err, 5)


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                        "-show_entries",
                        "stream=codec_name,width,height,r_frame_rate:format=duration",
                        "-of", "json", path], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        return None
    info = json.loads(r.stdout)
    st = (info.get("streams") or [{}])[0]
    return {"codec": st.get("codec_name"), "width": st.get("width"),
            "height": st.get("height"), "fps": st.get("r_frame_rate"),
            "duration": float(info.get("format", {}).get("duration", 0) or 0)}


def verify_decode(path):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "null", "-"],
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.returncode == 0 and not r.stderr.strip()


def fetch_subtitles(bvid, cid, opener, outdir):
    """字幕需要登录态；未登录时接口返回空列表。"""
    try:
        d = api_get("/x/player/wbi/v2", {"bvid": bvid, "cid": cid}, opener)
    except BiliError:
        return []
    subs = ((d.get("data") or {}).get("subtitle") or {}).get("subtitles") or []
    saved = []
    for s in subs:
        url = s.get("subtitle_url")
        if not url:
            continue
        if url.startswith("//"):
            url = "https:" + url
        try:
            raw = http_get(url, ua=BROWSER_UA,
                           headers={"Referer": REFERER}, opener=opener)
            body = json.loads(raw.decode("utf-8", "replace")).get("body") or []
        except Exception:
            continue
        lan = s.get("lan") or "zh"
        path = os.path.join(outdir, "sub_%s.srt" % lan)

        def ts(x):
            ms = int(float(x) * 1000)
            return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60,
                                            ms // 1000 % 60, ms % 1000)
        with open(path, "w", encoding="utf-8") as f:
            for i, b in enumerate(body, 1):
                f.write("%d\n%s --> %s\n%s\n\n"
                        % (i, ts(b.get("from", 0)), ts(b.get("to", 0)),
                           (b.get("content") or "").strip()))
        saved.append(path)
    return saved


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="哔哩哔哩视频抓取")
    ap.add_argument("input", help="链接 / 分享文案 / BV号 / av号")
    ap.add_argument("--out", default="./bili", help="输出目录")
    ap.add_argument("--page", type=int, help="只抓指定分 P")
    ap.add_argument("--pages", help="分 P 范围，如 1,3,5 或 1-5")
    ap.add_argument("--all-pages", action="store_true", help="抓取全部分 P")
    ap.add_argument("--list", action="store_true", help="只列出分 P，不下载")
    ap.add_argument("--quality", type=int, default=112,
                    help="期望清晰度 qn：120=4K 116=1080P60 112=1080P+ 80=1080P "
                         "64=720P 32=480P 16=360P（默认 112，实际以接口返回为准）")
    ap.add_argument("--cookies", help="Netscape 格式 cookie 文件（登录后可取 1080P 与字幕）")
    ap.add_argument("--no-video", action="store_true", help="只取元信息")
    ap.add_argument("--stream", default="auto", choices=["auto", "durl", "dash"],
                    help="流类型：auto=取分辨率更高者（默认）；durl=整段MP4；"
                         "dash=音视频分轨（码率更高，需 ffmpeg 合并）")
    ap.add_argument("--no-subtitle", action="store_true", help="不取字幕")
    ap.add_argument("--verify", action="store_true", help="下载后做完整解码校验")
    ap.add_argument("--index", action="store_true", help="多 P 时生成 00-目录.md")
    args = ap.parse_args()

    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        print("[bili] 缺少 ffmpeg / ffprobe。Linux/macOS 跑 setup.sh，"
              "Windows 跑 setup.ps1", file=sys.stderr)
        return 3

    opener, _jar = build_opener(args.cookies)
    ids = resolve_input(args.input)
    params = dict(ids)
    view = api_get("/x/web-interface/view", params, opener)["data"]
    bvid = view["bvid"]
    pages = view.get("pages") or []
    total = len(pages)

    outdir = args.out
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "view.json"), "w", encoding="utf-8") as f:
        json.dump(view, f, ensure_ascii=False, indent=2)

    stat = view.get("stat") or {}
    summary = {
        "bvid": bvid, "aid": view.get("aid"),
        "title": view.get("title"), "desc": view.get("desc"),
        "owner": (view.get("owner") or {}).get("name"),
        "owner_mid": (view.get("owner") or {}).get("mid"),
        "duration": view.get("duration"), "pages": total,
        "pubdate": view.get("pubdate"),
        "stat": {k: stat.get(k) for k in
                 ("view", "like", "favorite", "danmaku", "reply", "share", "coin")},
        "page_list": [{"page": p["page"], "title": p["part"],
                       "duration": p["duration"], "cid": p["cid"]} for p in pages],
        "videos": [],
    }
    with open(os.path.join(outdir, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print("[bili] %s" % view.get("title"))
    print("[bili] UP：%s | 分P：%d | 总时长：%d 秒 | 播放 %s"
          % ((view.get("owner") or {}).get("name"), total,
             view.get("duration", 0), stat.get("view")))
    if args.list or args.no_video:
        for p in pages:
            m, s = divmod(p["duration"], 60)
            print("  %02d | %d:%02d | %s" % (p["page"], m, s, p["part"]))
        if args.list:
            return 0

    if args.page:
        sel = [p for p in pages if p["page"] == args.page]
        if not sel:
            print("[bili] 没有第 %d P" % args.page, file=sys.stderr)
            return 2
    elif args.pages:
        want = parse_pages(args.pages, total)
        sel = [p for p in pages if p["page"] in want]
    elif args.all_pages or total == 1:
        sel = pages
    else:
        sel = pages[:1]
        if total > 1:
            print("[bili] 该视频有 %d 个分P，默认只抓第 1 P；"
                  "要全部请加 --all-pages" % total)

    vdir = os.path.join(outdir, "videos")
    os.makedirs(vdir, exist_ok=True)
    rows = []
    for p in sel:
        n = p["page"]
        name = "%02d-%s.mp4" % (n, safe_name(p["part"]))
        dest = os.path.join(vdir, name)
        rec = {"page": n, "title": p["part"], "duration": p["duration"],
               "cid": p["cid"], "file": None}
        try:
            if os.path.exists(dest) and os.path.getsize(dest) > 10240:
                print("[bili] %02d 已存在，跳过" % n)
            else:
                cands = get_streams(bvid, p["cid"], args.quality, opener)
                best = pick_stream(cands, args.stream)
                print("[bili] %02d 选用 %s（%s，候选 %s）"
                      % (n, best["label"], best["kind"],
                         "/".join("%s-%s" % (c["label"], c["kind"]) for c in cands)))
                if best["kind"] == "durl":
                    if len(best["urls"]) == 1:
                        download(best["urls"][0], dest, opener)
                    else:  # 多段需拼接
                        parts = []
                        for i, u in enumerate(best["urls"]):
                            tmp = dest + ".part%d" % i
                            download(u, tmp, opener)
                            parts.append(tmp)
                        lst = dest + ".txt"
                        with open(lst, "w", encoding="utf-8") as f:
                            for t in parts:
                                f.write("file '%s'\n"
                                        % os.path.abspath(t).replace("\\", "/"))
                        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat",
                                        "-safe", "0", "-i", lst, "-c", "copy", dest],
                                       check=True, capture_output=True,
                                       encoding="utf-8", errors="replace")
                        for t in parts + [lst]:
                            os.remove(t)
                else:
                    vt = dest + ".v.m4s"
                    at = dest + ".a.m4s"
                    download(best["video_url"], vt, opener)
                    download(best["audio_url"], at, opener)
                    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", vt, "-i", at,
                                    "-c", "copy", dest], check=True,
                                   capture_output=True,
                                   encoding="utf-8", errors="replace")
                    os.remove(vt)
                    os.remove(at)
                rec["picked"] = {"kind": best["kind"], "qn": best["qn"],
                                 "label": best["label"], "accept": best["accept"]}

            info = probe(dest)
            if not info:
                raise BiliError("下载文件无法解析", 5)
            rec.update({"file": dest, "size": os.path.getsize(dest),
                        "probe": info})
            if args.verify:
                ok = verify_decode(dest)
                rec["decode_ok"] = ok
                if not ok:
                    raise BiliError("完整解码校验失败", 5)
            if not args.no_subtitle:
                rec["subtitles"] = fetch_subtitles(bvid, p["cid"], opener, vdir)
            m, s = divmod(int(info["duration"]), 60)
            print("[bili] %02d 完成 %dx%d %d:%02d %.1f MB"
                  % (n, info["width"], info["height"], m, s,
                     rec["size"] / 1e6))
        except BiliError as e:
            print("[bili] %02d 失败：%s" % (n, e), file=sys.stderr)
            rec["error"] = str(e)
        rows.append(rec)
        summary["videos"] = rows
        with open(os.path.join(outdir, "summary.json"), "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)

    if args.index and rows:
        lines = ["# %s" % view.get("title"), "",
                 "- 来源：哔哩哔哩 %s（UP主：%s）"
                 % (bvid, (view.get("owner") or {}).get("name")),
                 "- 分P：%d | 总时长：%d 秒"
                 % (total, view.get("duration", 0)),
                 "- 播放 %s · 点赞 %s · 收藏 %s · 评论 %s"
                 % (stat.get("view"), stat.get("like"),
                    stat.get("favorite"), stat.get("reply")),
                 "", "| 集 | 标题 | 时长 | 清晰度 | 大小(MB) |", "|---|---|---|---|---|"]
        for r in rows:
            if r.get("file"):
                m, s = divmod(int(r["probe"]["duration"]), 60)
                lines.append("| %02d | %s | %d:%02d | %s | %.1f |"
                             % (r["page"], r["title"], m, s,
                                r.get("picked", {}).get("label", "-"),
                                r["size"] / 1e6))
            else:
                lines.append("| %02d | %s | - | 失败 | - |" % (r["page"], r["title"]))
        idx = os.path.join(outdir, "00-目录.md")
        with open(idx, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        print("[bili] 目录：%s" % idx)

    failed = [r for r in rows if not r.get("file")]
    print("[bili] 完成 %d/%d -> %s" % (len(rows) - len(failed), len(rows), outdir))
    return 5 if failed and len(failed) == len(rows) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BiliError as e:
        print("[bili] 错误：%s" % e, file=sys.stderr)
        sys.exit(e.code)
    except KeyboardInterrupt:
        sys.exit(130)
