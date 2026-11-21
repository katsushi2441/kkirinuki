#!/usr/bin/env python3
"""OGP 画像 1200×630（ライトテーマ・検索の言葉を一番大きく・マスコット入り・数字は焼き込まない）。
  /usr/bin/python3 scripts/make_ogp.py"""
import os
from PIL import Image, ImageDraw, ImageFont
W, H = 1200, 630
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "public", "kkirinuki-ogp.png")
MASCOT = "/home/kojima/work/kurage_web/images/kurage-mascot-cutout.png"
FB = "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc"; FM = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"; FR = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
img = Image.new("RGB", (W, H), "#ffffff"); dr = ImageDraw.Draw(img, "RGBA")
dr.ellipse([-180, -240, 480, 380], fill=(230, 244, 242, 255)); dr.ellipse([W - 460, H - 330, W + 220, H + 240], fill=(255, 244, 226, 255))
# 横の動画と縦の動画の絵
dr.rounded_rectangle([780, 120, 1100, 300], radius=14, fill=(30, 40, 52, 255)); dr.rectangle([780, 262, 1100, 300], fill=(0, 0, 0, 255))
dr.rounded_rectangle([796, 132, 930, 162], radius=6, fill=(255, 215, 0, 255))
f_s = ImageFont.truetype(FM, 18); dr.text((863, 147), "見出し", font=f_s, fill="#141414", anchor="mm"); dr.text((940, 281), "テロップ", font=f_s, fill="#ffffff", anchor="mm")
dr.rounded_rectangle([1000, 320, 1110, 520], radius=14, fill=(30, 40, 52, 255)); dr.rectangle([1000, 470, 1110, 500], fill=(0, 0, 0, 255))
dr.text((1055, 340), "タイトル", font=ImageFont.truetype(FM, 14), fill="#ffd700", anchor="mm")
cx = 410
f_badge = ImageFont.truetype(FM, 26); badge = "動画の面白いところを AI が選んで"
bw = dr.textlength(badge, font=f_badge) + 40
dr.rounded_rectangle([cx - bw / 2, 88, cx + bw / 2, 136], radius=24, fill="#e6f4f2", outline="#bfe3de"); dr.text((cx, 112), badge, font=f_badge, fill="#0a726b", anchor="mm")
dr.text((cx, 228), "切り抜き動画", font=ImageFont.truetype(FB, 92), fill="#12202f", anchor="mm")
dr.text((cx, 322), "をAIで自動作成", font=ImageFont.truetype(FB, 56), fill="#0a9a8f", anchor="mm")
f = ImageFont.truetype(FR, 27)
dr.text((cx, 392), "テロップ付きのダイジェスト（横）と", font=f, fill="#5d6b7a", anchor="mm")
dr.text((cx, 432), "ショート動画（縦）を作ります", font=f, fill="#5d6b7a", anchor="mm")
dr.rounded_rectangle([cx - 190, 478, cx + 190, 540], radius=16, fill="#0a9a8f"); dr.text((cx, 509), "Kurage 切り抜き", font=ImageFont.truetype(FM, 32), fill="#ffffff", anchor="mm")
if os.path.exists(MASCOT):
    m = Image.open(MASCOT).convert("RGBA"); mh = 190; m = m.resize((int(m.width * mh / m.height), mh)); img.paste(m, (790, H - mh - 30), m)
dr.text((40, H - 36), "proto.exbridge.jp/kkirinuki/", font=ImageFont.truetype(FR, 22), fill="#5d6b7a", anchor="lm")
img.save(OUT, optimize=True); print(OUT, img.size)
