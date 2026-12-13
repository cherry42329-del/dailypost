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


PUNCT = "，。、！？；：,.!?;:」』）)"


def _char_wrap(para, limit):
    lines, cur = [], ""
    for ch in para:
        if display_width(cur + ch) > limit and cur and ch not in PUNCT:
            lines.append(cur)
            cur = "" if ch == " " else ch
        else:
            cur += ch
    return lines + [cur]


def wrap(text, max_width):
    """斷行:優先在標點後換行、標點不放行首;保留使用者自己的換行(\\n)。"""
    lines = []
    for para in text.replace("\\n", "\n").split("\n"):
        if display_width(para) <= max_width:
            lines.append(para)
            continue
        # 先依標點切成小句
        chunks, cur = [], ""
        for ch in para:
            cur += ch
            if ch in PUNCT:
                chunks.append(cur)
                cur = ""
        if cur:
            chunks.append(cur)
        # 小句盡量塞滿一行,塞不下才換行
        line = ""
        for c in chunks:
            if display_width(line + c) <= max_width:
                line += c
            else:
                if line:
                    lines.append(line)
                if display_width(c) <= max_width:
                    line = c
                else:
                    n = -(-display_width(c) // max_width)
                    parts = _char_wrap(c, -(-display_width(c) // n) + 1)
                    lines.extend(parts[:-1])
                    line = parts[-1]
        if line:
            lines.append(line)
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


def _drawtext(font, textfile, size, y, enable=None, fade=None, box_alpha=0.45):
    alpha = ""
    if fade:
        a, b = fade
        # 0.4 秒淡入、0.4 秒淡出
        alpha = (f":alpha='if(lt(t,{a}),0,if(lt(t,{a}+0.4),(t-{a})/0.4,"
                 f"if(lt(t,{b}-0.4),1,if(lt(t,{b}),({b}-t)/0.4,0))))'")
    en = f":enable='between(t,{enable[0]},{enable[1]})'" if enable else ""
    return (
        f"drawtext=fontfile='{font}':textfile='{textfile}':fontsize={size}"
        f":fontcolor=white:line_spacing={size // 3}"
        f":box=1:boxcolor=black@{box_alpha}:boxborderw={size // 2}"
        f":shadowcolor=black@0.6:shadowx=2:shadowy=2"
        f":x=(w-text_w)/2:y={y}{alpha}{en}"
    )


def render_reel(video, title, cards, out, font=None, intro=2.0, per_card=3.0, outro=0.0):
    """IG Reels 條列格式:大標題固定在上方,字卡依序淡入淡出;背景來回播放補足長度、去掉原音。"""
    font = find_font(font)
    w, h = probe_size(video)
    total = intro + per_card * len(cards) + outro
    tmp = tempfile.mkdtemp()

    # 來回播放(正放+倒放),煙霧類背景可無縫循環
    loop = os.path.join(tmp, "loop.mp4")
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-i", video,
        "-filter_complex", "[0:v]split[a][b];[b]reverse[r];[a][r]concat=n=2:v=1[v]",
        "-map", "[v]", "-an", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", loop,
    ], check=True)

    def tf(text, name, width_chars):
        path = os.path.join(tmp, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(wrap(text, width_chars))
        return path

    title_size = max(24, w // 15)
    card_size = max(22, w // 16)
    filters = [_drawtext(font, tf(title, "title.txt", int(w * 0.84 / (title_size / 2))),
                         title_size, "h*0.14", box_alpha=0.55)]
    for i, card in enumerate(cards):
        a = intro + i * per_card
        b = a + per_card
        filters.append(_drawtext(
            font, tf(card, f"c{i}.txt", int(w * 0.80 / (card_size / 2))),
            card_size, "(h-text_h)/2+h*0.08", enable=(a, b), fade=(a, b), box_alpha=0.35))

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-stream_loop", "-1", "-i", loop,
        "-t", f"{total}", "-vf", ",".join(filters),
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-an", "-movflags", "+faststart", out,
    ], check=True)
    return out


def fetch(url, dest):
    urllib.request.urlretrieve(url, dest)
    return dest


def run_plan(plan_path, out_dir, font=None):
    with open(plan_path, encoding="utf-8") as f:
        plan = yaml.safe_load(f)
    os.makedirs(out_dir, exist_ok=True)
    for i, post in enumerate(plan.get("posts", []), 1):
        if post.get("type", "reel") != "reel":
            continue
        if not (post.get("overlay_text") or post.get("cards")):
            continue
        src = post.get("video")
        if not src and post.get("video_url"):
            src = fetch(post["video_url"], os.path.join(out_dir, f"bg_{i:02d}.mp4"))
        if not src:
            print(f"[略過] 第 {i} 則尚未有背景影片")
            continue
        out = os.path.join(out_dir, f"{post.get('date', i)}_{i:02d}.mp4")
        if post.get("cards"):
            render_reel(src, post["title"], post["cards"], out, font,
                        per_card=post.get("seconds_per_card", 3.0))
        else:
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
