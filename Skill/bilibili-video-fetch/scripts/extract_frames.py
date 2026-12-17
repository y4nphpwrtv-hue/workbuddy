#!/usr/bin/env python3
"""从视频中抽取关键帧，供后续识别课件/字幕使用。

三种模式：
  scene   —— 场景切换检测，每页课件一帧（默认，最适合课件类视频）
  uniform —— 固定间隔抽帧
  contact —— 生成联系表（缩略图拼图），便于一眼看全篇结构

用法：
    python3 extract_frames.py video.mp4 --out frames --mode scene
    python3 extract_frames.py video.mp4 --out frames --mode uniform --interval 2
    python3 extract_frames.py video.mp4 --out sheet --mode contact --cols 5
"""

import argparse
import json
import os
import re
import subprocess
import sys


def run(cmd):
    # encoding 显式指定：Windows 默认 cp936，会把 ffmpeg 的 UTF-8 输出解崩
    return subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def probe(path):
    r = run(["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height,r_frame_rate:format=duration",
             "-of", "json", path])
    if r.returncode != 0:
        raise RuntimeError("ffprobe 失败：%s" % r.stderr.strip())
    info = json.loads(r.stdout)
    stream = info["streams"][0]
    num, den = stream["r_frame_rate"].split("/")
    return {
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "fps": float(num) / float(den) if float(den) else 25.0,
        "duration": float(info["format"]["duration"]),
    }


def detect_scenes(path, threshold=0.35):
    """用 ffmpeg select 滤镜做场景切换检测，返回时间点列表（秒）。"""
    r = run(["ffmpeg", "-hide_banner", "-i", path,
             "-vf", "select='gt(scene,%s)',showinfo" % threshold,
             "-f", "null", "-"])
    times = []
    for m in re.finditer(r"pts_time:([0-9.]+)", r.stderr):
        times.append(float(m.group(1)))
    return times


def extract_at(path, times, outdir, width=1280, prefix="f"):
    os.makedirs(outdir, exist_ok=True)
    saved = []
    for i, t in enumerate(times):
        dest = os.path.join(outdir, "%s_%03d.jpg" % (prefix, i))
        r = run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                 "-ss", "%.3f" % t, "-i", path, "-frames:v", "1",
                 "-vf", "scale=%d:-2" % width, "-q:v", "3", dest])
        if r.returncode == 0 and os.path.exists(dest):
            saved.append({"index": i, "time": round(t, 3), "file": dest})
    return saved


def main():
    ap = argparse.ArgumentParser(description="视频抽帧")
    ap.add_argument("video")
    ap.add_argument("--out", default="frames")
    ap.add_argument("--mode", default="scene", choices=["scene", "uniform", "contact"])
    ap.add_argument("--threshold", type=float, default=0.35,
                    help="场景检测灵敏度，越小越敏感（默认 0.35）")
    ap.add_argument("--interval", type=float, default=2.0, help="uniform 模式间隔秒数")
    ap.add_argument("--cols", type=int, default=5, help="contact 模式列数")
    ap.add_argument("--width", type=int, default=1280, help="输出帧宽度")
    ap.add_argument("--offset", type=float, default=0.4,
                    help="场景帧向后偏移秒数，避开转场瞬间的模糊帧")
    args = ap.parse_args()

    info = probe(args.video)
    print("[frames] 视频 %dx%d，%.1f 秒，%.1f fps"
          % (info["width"], info["height"], info["duration"], info["fps"]))

    if args.mode == "scene":
        times = detect_scenes(args.video, args.threshold)
        # 起始帧补上，并按 offset 后移避开转场
        times = [0.0] + [min(t + args.offset, info["duration"] - 0.1) for t in times]
        times = sorted(set(round(t, 2) for t in times))
        frames = extract_at(args.video, times, args.out, args.width)
    elif args.mode == "uniform":
        times = []
        t = 0.0
        while t < info["duration"]:
            times.append(t)
            t += args.interval
        frames = extract_at(args.video, times, args.out, args.width)
    else:  # contact
        os.makedirs(args.out, exist_ok=True)
        times = []
        t = 0.0
        while t < info["duration"]:
            times.append(t)
            t += max(1.0, info["duration"] / 60.0)
        frames = extract_at(args.video, times, args.out, args.width)
        cols = args.cols
        rows = (len(frames) + cols - 1) // cols
        sheet = os.path.join(args.out, "contact.jpg")
        # 用 image2 序号序列而非 glob：Windows 版 ffmpeg 不支持 -pattern_type glob
        r = run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                 "-start_number", "0",
                 "-i", os.path.join(args.out, "f_%03d.jpg"),
                 "-vf", "scale=320:-2,tile=%dx%d" % (cols, rows),
                 "-frames:v", "1", "-q:v", "4", sheet])
        if r.returncode == 0:
            print("[frames] 联系表：%s" % sheet)
        else:
            print("[frames] 联系表生成失败：%s" % r.stderr.strip())

    manifest = os.path.join(args.out, "frames.json")
    with open(manifest, "w", encoding="utf-8") as f:
        json.dump({"video": args.video, "info": info, "mode": args.mode,
                   "frames": frames}, f, ensure_ascii=False, indent=2)
    print("[frames] 共 %d 帧 -> %s" % (len(frames), manifest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
