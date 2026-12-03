# -*- coding: utf-8 -*-
"""抽樣縮圖拼貼（含 YOLO 框）：python contact_sheet.py <images 資料夾> <檔名前綴，如 1N_> <張數> <輸出.jpg> [cols]
時間均勻取樣，框畫在圖上，左上角寫序號。只用 Pillow。"""
import sys, os
from PIL import Image, ImageDraw
src, pre, n, out = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
cols = int(sys.argv[5]) if len(sys.argv) > 5 else 4
fs = sorted(f for f in os.listdir(src) if f.startswith(pre) and f.endswith(".jpg"))
pick = [fs[round(i * (len(fs) - 1) / max(1, n - 1))] for i in range(min(n, len(fs)))]
W, H = 288, 160
sheet = Image.new("RGB", (W * cols, H * ((len(pick) + cols - 1) // cols)))
COL = ["orange", "brown", "lime", "magenta", "cyan", "white", "red"]
for k, f in enumerate(pick):
    im = Image.open(os.path.join(src, f)).convert("RGB").resize((W, H))
    d = ImageDraw.Draw(im)
    lab = os.path.join(os.path.dirname(src.rstrip("/\\")), "labels", f[:-4] + ".txt")
    if os.path.exists(lab):
        for l in open(lab):
            p = l.split()
            if len(p) < 5: continue
            c, x, y, w, h = int(p[0]), *map(float, p[1:5])
            d.rectangle([(x - w / 2) * W, (y - h / 2) * H, (x + w / 2) * W, (y + h / 2) * H], outline=COL[c], width=2)
    d.text((3, 2), f"{k} {fs.index(f)}", fill="yellow")
    sheet.paste(im, ((k % cols) * W, (k // cols) * H))
sheet.save(out, quality=85)
print(out, len(fs), "files")
