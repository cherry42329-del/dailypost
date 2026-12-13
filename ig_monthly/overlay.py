"""把 IG 文案疊到 Higgsfield 產生的背景影片上。

用法:
  python -m ig_monthly.overlay --plan ig_monthly/plans/2027-01.yaml --out out/2027-01
  python -m ig_monthly.overlay --video bg.mp4 --text "第一行\n第二行" --out out.mp4

plan 檔中每則貼文需有 video_url(Higgsfield 產出的網址)或 video(本機檔案)以及 overlay_text。
"""
import argparse
import os
import subprocess
import tempfile
import unicodedata
import urllib.request

import yaml

DEFAULT_FONTS = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/wqy-zenhei/wqy-zenhei.ttc",
]


def find_font(explicit=None):
    for f in ([explicit] if explicit else []) + DEFAULT_FONTS:
        if f and os.path.exists(f):
            return f
    raise SystemExit("找不到中文字型,請用 --font 指定 .ttf/.ttc 路徑")


def display_width(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def wrap(text, max_width):
    """依顯示寬度斷行(中文字算 2),保留使用者自己的換行。"""
    lines = []
    for para in text.replace("\\n", "\n").split("\n"):
        # 平均分配每行寬度,避免最後一行只剩一兩個字
        n = max(1, -(-display_width(para) // max_width))
        limit = min(max_width, -(-display_width(para) // n) + 1)
        cur = ""
        for ch in para:
            if display_width(cur + ch) > limit:
                lines.append(cur)
                cur = "" if ch == " " else ch
            else:
                cur += ch
        lines.append(cur)
    return "\n".join(lines)


def probe_size(path):
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height", "-of", "csv=p=0", path,
    ]).decode().strip().split(",")
    return int(out[0]), int(out[1])


def render(video, text, out, font=None, position="center"):
    font = find_font(font)
    w, h = probe_size(video)
    fontsize = max(24, w // 15)
    # 每行約 12 個中文字
    max_width = int((w * 0.84) / (fontsize / 2))
    wrapped = wrap(text, max_width)
    y = {"top": "h*0.15", "center": "(h-text_h)/2", "bottom": "h*0.72-text_h/2"}[position]
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
        tf.write(wrapped)
        textfile = tf.name
    vf = (
        f"drawtext=fontfile='{font}':textfile='{textfile}':fontsize={fontsize}"
        f":fontcolor=white:line_spacing={fontsize // 3}"
        f":box=1:boxcolor=black@0.45:boxborderw={fontsize // 2}"
        f":shadowcolor=black@0.6:shadowx=2:shadowy=2"
        f":x=(w-text_w)/2:y={y}"
    )
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-i", video, "-vf", vf,
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-movflags", "+faststart", out,
    ], check=True)
    os.unlink(textfile)
    return out


def fetch(url, dest):
    urllib.request.urlretrieve(url, dest)
    return dest


def run_plan(plan_path, out_dir, font=None):
    with open(plan_path, encoding="utf-8") as f:
        plan = yaml.safe_load(f)
    os.makedirs(out_dir, exist_ok=True)
    for i, post in enumerate(plan.get("posts", []), 1):
        if not post.get("overlay_text"):
            continue
        src = post.get("video")
        if not src and post.get("video_url"):
            src = fetch(post["video_url"], os.path.join(out_dir, f"bg_{i:02d}.mp4"))
        if not src:
            print(f"[略過] 第 {i} 則尚未有背景影片")
            continue
        out = os.path.join(out_dir, f"{post.get('date', i)}_{i:02d}.mp4")
        render(src, post["overlay_text"], out, font, post.get("text_position", "center"))
        print(f"[完成] {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan")
    ap.add_argument("--video")
    ap.add_argument("--text")
    ap.add_argument("--out", required=True)
    ap.add_argument("--font")
    ap.add_argument("--position", default="center", choices=["top", "center", "bottom"])
    a = ap.parse_args()
    if a.plan:
        run_plan(a.plan, a.out, a.font)
    elif a.video and a.text:
        render(a.video, a.text, a.out, a.font, a.position)
    else:
        ap.error("請給 --plan,或同時給 --video 與 --text")


if __name__ == "__main__":
    main()
