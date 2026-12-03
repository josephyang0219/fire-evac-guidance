# -*- coding: utf-8 -*-
"""依 smoke_screen.py 的 csv，每個鏡頭一列、時間均勻取 N 張，左上角寫 序號/haze/lift。
    python screen_sheet.py <子組資料夾> <csv> <輸出.jpg> <鏡頭,逗號分隔> [N] [起,迄 序號範圍]"""
import sys, os, csv
from PIL import Image, ImageDraw
G, C, OUT, slots = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4].split(",")
N = int(sys.argv[5]) if len(sys.argv) > 5 else 8
rng = tuple(map(int, sys.argv[6].split(","))) if len(sys.argv) > 6 else None
rows = list(csv.DictReader(open(C, encoding="utf-8")))
W, H = 192, 144
sheet = Image.new("RGB", (W * N, H * len(slots)))
for r, s in enumerate(slots):
    rs = [x for x in rows if x["slot"] == s]
    if rng: rs = [x for x in rs if rng[0] <= int(x["i"]) <= rng[1]]
    pick = [rs[round(k * (len(rs) - 1) / max(1, N - 1))] for k in range(N)]
    for k, x in enumerate(pick):
        im = Image.open(os.path.join(G, "images", x["file"])).convert("RGB").resize((W, H))
        ImageDraw.Draw(im).text((2, 1), f"{s} {x['i']} h{float(x['haze']):.2f} l{float(x['lift']):.0f}", fill="yellow")
        sheet.paste(im, (k * W, r * H))
sheet.save(OUT, quality=88)
