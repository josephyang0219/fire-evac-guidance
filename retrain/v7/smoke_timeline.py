# -*- coding: utf-8 -*-
"""通煙組每個鏡頭的時間軸：亮度、對比（灰階標準差）、和開頭 5 張中位背景的平均差。
用來找「煙出現的時段」再人工抽圖確認。只用 Pillow。

    python smoke_timeline.py <通煙子組資料夾> <輸出 csv>
"""
import sys, os, csv
from PIL import Image, ImageChops, ImageStat, ImageFilter
G, OUT = sys.argv[1], sys.argv[2]
imgs = os.path.join(G, "images")
rows = []
for slot in sorted({f[:2] for f in os.listdir(imgs)}):
    fs = sorted(f for f in os.listdir(imgs) if f.startswith(slot + "_"))
    small = [Image.open(os.path.join(imgs, f)).convert("L").resize((144, 80)).filter(ImageFilter.BoxBlur(1)) for f in fs]
    bg = small[:5]
    for i, (f, im) in enumerate(zip(fs, small)):
        st = ImageStat.Stat(im)
        d = min(ImageStat.Stat(ImageChops.difference(im, b)).mean[0] for b in bg)
        prev = ImageStat.Stat(ImageChops.difference(im, small[i - 1])).mean[0] if i else 0
        rows.append(dict(slot=slot, i=i, file=f, lum=round(st.mean[0], 1), std=round(st.stddev[0], 1), diff_bg=round(d, 1), diff_prev=round(prev, 1)))
with open(OUT, "w", newline="", encoding="utf-8") as fo:
    w = csv.DictWriter(fo, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
# 摘要：每個鏡頭每 10% 時間一格的 diff_bg 平均
for slot in sorted({r["slot"] for r in rows}):
    rs = [r for r in rows if r["slot"] == slot]; n = len(rs)
    seg = [rs[int(k * n / 10):int((k + 1) * n / 10)] for k in range(10)]
    print(slot, n, "diff_bg", [round(sum(r["diff_bg"] for r in s) / len(s), 1) for s in seg],
          "std", [round(sum(r["std"] for r in s) / len(s)) for s in seg])
