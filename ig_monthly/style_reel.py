"""沉香研究所 Reels 風格:明體白字(無底框、加字距、柔和陰影)、標題頁 → 6 則條列(每則拆兩段)、
右下角 @magictang2020 + ✦ 浮水印;背景可用多支 Higgsfield 短片,來回播放並交叉淡化接成完整長度。

python -m ig_monthly.style_reel --plan ig_monthly/plans/2026-12.yaml --out out/2026-12
python -m ig_monthly.style_reel --bg a.mp4 b.mp4 --title "..." --cards "..." "..." --out x.mp4
"""
import argparse
import os
import subprocess
import tempfile

import yaml
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(HERE, "fonts", "NotoSerifTC-Bold.ttf")
W, H, FPS = 720, 1280, 30
HANDLE = "@magictang2020"
SPLIT_AT = "，,"
SUB_COLOR = (255, 214, 74, 255)   # 開頭小字黃色
CARD_SIZE = 35
WM_Y = 1095                        # 浮水印文字 y;✦ 在下方 55px


# ---------- 文字圖層 ----------
def _draw_line(draw, xy, text, font, spacing, fill):
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill)
        x += draw.textlength(ch, font=font) + spacing


def text_layer(lines, x, y, size=30, spacing=4, line_gap=1.9, align="left", halo=0,
               color=(255, 255, 255, 255)):
    font = ImageFont.truetype(FONT, size)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d, ds = ImageDraw.Draw(img), ImageDraw.Draw(shadow)
    for i, line in enumerate(lines):
        lw = sum(d.textlength(c, font=font) + spacing for c in line) - spacing
        lx = x if align == "left" else (W - lw) / 2 if align == "center" else x - lw
        ly = y + i * size * line_gap
        _draw_line(ds, (lx + 2, ly + 2), line, font, spacing, (0, 0, 0, 230))
        _draw_line(d, (lx, ly), line, font, spacing, color)
    if halo:  # 字後方柔和暗色光暈(不是方框),亮背景也看得清楚
        box = img.getbbox()
        if box:
            band = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            pad = size * 1.6
            ImageDraw.Draw(band).rounded_rectangle(
                (box[0] - pad, box[1] - pad * 0.7, box[2] + pad, box[3] + pad * 0.7),
                radius=int(pad), fill=(0, 0, 0, int(255 * halo)))
            shadow = Image.alpha_composite(band.filter(ImageFilter.GaussianBlur(size * 1.2)), shadow)
    glow = shadow.filter(ImageFilter.GaussianBlur(10))
    shadow = shadow.filter(ImageFilter.GaussianBlur(4))
    return Image.alpha_composite(Image.alpha_composite(glow, shadow), img)


def title_layer(main, sub=None, halo=0):
    """開頭頁:大標題 + 小副標,水平與垂直置中。"""
    big, small = 54, 34
    lines_main = wrap_cn(main, 12)
    h_main = len(lines_main) * big * 1.5
    h_total = h_main + (small * 2.4 if sub else 0)
    y0 = (H - h_total) / 2 - 40
    img = text_layer(lines_main, 0, y0, size=big, spacing=6, line_gap=1.5, align="center", halo=halo)
    if sub:
        img = Image.alpha_composite(img, text_layer(
            wrap_cn(sub, 16), 0, y0 + h_main + small * 0.9, size=small, spacing=4, align="center",
            halo=halo, color=SUB_COLOR))
    return img


def watermark_layer():
    """@magictang2020 水平置中固定在下方,下面一顆 ✦。"""
    img = text_layer([HANDLE], 0, WM_Y, size=26, spacing=1, align="center")
    d = ImageDraw.Draw(img)
    cx, cy, r = W // 2, WM_Y + 57, 15  # ✦ 四角星
    pts = [(cx, cy - r), (cx + r * .22, cy - r * .22), (cx + r, cy), (cx + r * .22, cy + r * .22),
           (cx, cy + r), (cx - r * .22, cy + r * .22), (cx - r, cy), (cx - r * .22, cy - r * .22)]
    d.polygon(pts, fill=(200, 200, 200, 150))
    return img


def split_card(card):
    """把一則字卡拆成兩段(在第一個逗號後),跟範例影片一樣分兩個畫面出現。"""
    if isinstance(card, list):
        return card
    for i, ch in enumerate(card):
        if ch in SPLIT_AT and i < len(card) - 1:
            return [card[: i + 1], card[i + 1:]]
    return [card]


def wrap_cn(text, max_chars=16):
    out, cur = [], ""
    for ch in text:
        if len(cur) >= max_chars and ch not in "，。、！？」":
            out.append(cur)
            cur = ""
        cur += ch
    return out + [cur] if cur else out


# ---------- 背景 ----------
def _ff(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def _dur(path):
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]).strip())


def build_stretched(clip, total, tmp):
    """單支有「過程」的影片(例如發芽→開花):放慢到剛好填滿總長度,用補幀保持順暢,不倒放。"""
    factor = total / _dur(clip)
    out = os.path.join(tmp, "stretch.mp4")
    _ff("-i", clip, "-vf",
        f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,"
        f"setpts={factor:.4f}*PTS,minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:vsbmc=1",
        "-an", "-t", f"{total}", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", out)
    return out


def build_background(clips, total, tmp, xfade=0.6, mode="pingpong"):
    if mode == "stretch":
        return build_stretched(clips[0], total, tmp)
    norm = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},setsar=1"
    pps = []
    for i, c in enumerate(clips):
        out = os.path.join(tmp, f"pp{i}.mp4")
        _ff("-i", c, "-filter_complex",
            f"[0:v]{norm},split[a][b];[b]reverse[r];[a][r]concat=n=2:v=1[v]",
            "-map", "[v]", "-an", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", out)
        pps.append((out, _dur(out)))
    seq, acc, i = [], 0.0, 0
    while acc < total + 1:
        seq.append(pps[i % len(pps)])
        acc += seq[-1][1] - (xfade if len(seq) > 1 else 0)
        i += 1
    if len(seq) == 1:
        return seq[0][0]
    inputs, chain, offset, last = [], "", 0.0, "[0:v]"
    for j, (p, d) in enumerate(seq):
        inputs += ["-i", p]
    for j in range(1, len(seq)):
        offset += seq[j - 1][1] - xfade
        out = f"[x{j}]"
        chain += f"{last}[{j}:v]xfade=transition=fade:duration={xfade}:offset={offset:.3f}{out};"
        last = out
    bg = os.path.join(tmp, "bg.mp4")
    _ff(*inputs, "-filter_complex", chain.rstrip(";"), "-map", last, "-t", f"{total}",
        "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", bg)
    return bg


# ---------- 合成 ----------
def render(bg_clips, title, cards, out, title_secs=3.0, seg_secs=1.6, fade=0.3,
           bg_mode="pingpong", darken=0.0, card_y=0.5, halo=0.0,
           outro_move=1.8, outro_hold=1.2, outro_fade=1.2):
    """bg_mode: pingpong(來回播放,適合煙霧等無方向畫面)/ stretch(放慢單支影片,適合有生長過程的畫面)
    darken: 0~1,背景偏亮時壓暗並加暗角,讓白字清楚。
    所有文字水平置中;字卡垂直中心在 card_y。結尾 @magictang2020 緩慢移到畫面中央,整支影片淡出。"""
    tmp = tempfile.mkdtemp()
    layers = []  # (png, start, end)

    def add(img, a, b):
        p = os.path.join(tmp, f"l{len(layers)}.png")
        img.save(p)
        layers.append((p, a, b))

    if isinstance(title, dict):  # {main: 大字, sub: 小字} → 置中開頭頁
        add(title_layer(title["main"], title.get("sub"), halo), 0.2, title_secs)
    else:
        title_lines = [l for part in title.replace("\\n", "\n").split("\n") for l in wrap_cn(part, 12)]
        add(text_layer(title_lines, 0, H * 0.4, size=42, spacing=5, line_gap=1.5,
                       align="center", halo=halo), 0.2, title_secs)
    t = title_secs
    gap = 1.5
    for n, card in enumerate(cards, 1):
        for k, seg in enumerate(split_card(card)):
            lines = wrap_cn(seg, 15)
            if k == 0:
                lines = [f"{n}."] + lines
            y = H * card_y - len(lines) * CARD_SIZE * gap / 2
            add(text_layer(lines, 0, y, size=CARD_SIZE, spacing=4, line_gap=gap,
                           align="center", halo=halo), t, t + seg_secs)
            t += seg_secs
    move_start = t + 0.2
    total = move_start + outro_move + outro_hold + outro_fade

    wm = os.path.join(tmp, "wm.png")
    watermark_layer().save(wm)
    dy = (WM_Y + 28) - H / 2   # 浮水印區塊中心 → 畫面中央

    bg = build_background(bg_clips, total, tmp, mode=bg_mode)
    inputs = ["-i", bg]
    chain, last = "", "[0:v]"
    if darken:
        chain = (f"[0:v]eq=brightness={-0.18 * darken:.3f}:saturation={1 - 0.2 * darken:.3f},"
                 f"vignette=a=PI/{4 - 1.6 * darken:.2f}[d0];")
        last = "[d0]"
    for i, (p, a, b) in enumerate(layers, 1):
        inputs += ["-loop", "1", "-t", f"{total}", "-i", p]
        chain += (f"[{i}:v]format=rgba,fade=t=in:st={a}:d={fade}:alpha=1,"
                  f"fade=t=out:st={b - fade}:d={fade}:alpha=1[t{i}];"
                  f"{last}[t{i}]overlay=0:0:enable='between(t,{a},{b})'[v{i}];")
        last = f"[v{i}]"
    j = len(layers) + 1
    inputs += ["-loop", "1", "-t", f"{total}", "-i", wm]
    ease = (f"if(lt(t,{move_start}),0,if(lt(t,{move_start + outro_move}),"
            f"-{dy:.1f}*(1-cos(PI*(t-{move_start})/{outro_move}))/2,-{dy:.1f}))")
    chain += (f"[{j}:v]format=rgba,fade=t=in:st=0.8:d=0.4:alpha=1[wm];"
              f"{last}[wm]overlay=x=0:y='{ease}':eval=frame[vw];"
              f"[vw]fade=t=out:st={total - outro_fade:.2f}:d={outro_fade}[vout]")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    _ff(*inputs, "-filter_complex", chain, "-map", "[vout]", "-t", f"{total}",
        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
        "-r", str(FPS), "-an", "-movflags", "+faststart", out)
    return out


def run_plan(plan_path, out_dir):
    import urllib.request
    plan = yaml.safe_load(open(plan_path, encoding="utf-8"))
    os.makedirs(out_dir, exist_ok=True)
    for i, post in enumerate(plan.get("posts", []), 1):
        if post.get("type", "reel") != "reel":
            continue
        urls = post.get("video_urls") or ([post["video_url"]] if post.get("video_url") else [])
        clips = []
        for j, u in enumerate(urls):
            if u.startswith("http"):
                dest = os.path.join(out_dir, f"bg_{i:02d}_{j}.mp4")
                urllib.request.urlretrieve(u, dest)
                clips.append(dest)
            else:
                clips.append(u)
        if not clips:
            print(f"[略過] 第 {i} 則尚未有背景影片")
            continue
        out = os.path.join(out_dir, f"{post.get('date', i)}_no{post.get('post_no', i)}.mp4")
        render(clips, post["title"], post["cards"], out,
               bg_mode=post.get("bg_mode", "pingpong"), darken=post.get("bg_darken", 0.0),
               card_y=post.get("card_y", 0.5), halo=post.get("text_halo", 0.0))
        print(f"[完成] {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan")
    ap.add_argument("--bg", nargs="+")
    ap.add_argument("--title")
    ap.add_argument("--cards", nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.plan:
        run_plan(a.plan, a.out)
    else:
        render(a.bg, a.title, a.cards, a.out)


if __name__ == "__main__":
    main()
