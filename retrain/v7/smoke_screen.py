# -*- coding: utf-8 -*-
"""通煙組的煙時段初篩（2026-12-03）：煙在俯視鏡頭裡是整片霧，特徵是「邊緣能量下降、暗部抬升（黑位變灰）」。
每張算：
  edge  = 灰階梯度平均（160×120）
  black = 最暗 5% 像素的平均亮度（霧會把黑位抬高）
  lum   = 平均亮度
和該鏡頭開頭 5 張（點煙前）的中位數比：haze = 1 - edge/edge0，lift = black - black0。
輸出 csv 給人工抽圖確認；手電筒打光也會改變這些值，所以只當初篩。

    python smoke_screen.py <子組資料夾> <輸出 csv>
"""
import sys, os, csv
import numpy as np
from PIL import Image
G, OUT = sys.argv[1], sys.argv[2]
d = os.path.join(G, "images")
rows = []
for slot in sorted({f[:2] for f in os.listdir(d)}):
    fs = sorted(f for f in os.listdir(d) if f.startswith(slot + "_"))
    feats = []
    for f in fs:
        a = np.asarray(Image.open(os.path.join(d, f)).convert("L").resize((160, 120)), dtype=np.float32)
        e = (np.abs(np.diff(a, axis=0)).mean() + np.abs(np.diff(a, axis=1)).mean()) / 2
        feats.append((e, np.percentile(a, 5), a.mean()))
    e0, b0, l0 = np.median(np.array(feats[:5]), axis=0)
    for i, (f, (e, b, l)) in enumerate(zip(fs, feats)):
        rows.append(dict(slot=slot, i=i, file=f, edge=round(float(e), 2), haze=round(float(1 - e / e0), 3),
                         black=round(float(b), 1), lift=round(float(b - b0), 1), lum=round(float(l), 1), dlum=round(float(l - l0), 1)))
with open(OUT, "w", newline="", encoding="utf-8") as fo:
    w = csv.DictWriter(fo, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
for slot in sorted({r["slot"] for r in rows}):
    rs = [r for r in rows if r["slot"] == slot]; n = len(rs)
    seg = [rs[int(k * n / 10):int((k + 1) * n / 10)] for k in range(10)]
    f = lambda key: [round(sum(r[key] for r in s) / len(s), 2) for s in seg]
    print(slot, n, "haze", f("haze"), "lift", f("lift"), "dlum", f("dlum"))
