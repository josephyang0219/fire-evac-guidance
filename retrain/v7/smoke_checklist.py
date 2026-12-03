# -*- coding: utf-8 -*-
"""煙框抽查清單：每個鏡頭每段煙均勻挑 5 張，畫上 Claude 標的煙框（白），存拼圖＋清單 md。
    python smoke_checklist.py <v7 輸出資料夾> <_export/20261202_180526> <輸出資料夾>"""
import sys, os, csv, collections
from PIL import Image, ImageDraw
V7, EXP, OUT = sys.argv[1:4]
os.makedirs(OUT, exist_ok=True)
rows = list(csv.DictReader(open(os.path.join(V7, "smoke_labels.csv"), encoding="utf-8-sig")))
seg = collections.defaultdict(list)
for r in rows: seg[(r["group"], r["slot"])].append(r)
md = ["# 煙框抽查清單（Claude 標，待使用者確認）", "",
      "白框＝Claude 標的煙。請看每張：①畫面裡真的看得到煙嗎 ②框的範圍大致對嗎。有錯的檔名回報即可。", ""]
W, H = 384, 288
for (g, s), rs in sorted(seg.items()):
    rs.sort(key=lambda r: int(r["i"]))
    pick = [rs[round(k * (len(rs) - 1) / 4)] for k in range(5)]
    sheet = Image.new("RGB", (W * 5, H))
    for k, r in enumerate(pick):
        im = Image.open(os.path.join(EXP, g, "images", r["file"])).convert("RGB").resize((W, H))
        x, y, w, h = map(float, r["box"].split())
        d = ImageDraw.Draw(im)
        d.rectangle([(x - w / 2) * W + 1, (y - h / 2) * H + 1, (x + w / 2) * W - 2, (y + h / 2) * H - 2], outline="white", width=3)
        d.text((6, 4), f"#{r['i']}", fill="yellow")
        sheet.paste(im, (k * W, 0))
    name = f"smokecheck_{g[:4]}_{s}.jpg"
    sheet.save(os.path.join(OUT, name), quality=85)
    md += [f"## {g} / {s}（板 {rs[0]['board']}，煙 {len(rs)} 張，序號 {rs[0]['i']}–{rs[-1]['i']}，用途 {rs[0]['use']}）", "",
           f"拼圖：`{name}`（左到右）", ""] + [f"- #{r['i']} `{r['file']}` 框 {r['box']}" for r in pick] + [""]
open(os.path.join(OUT, "v7_煙框抽查清單.md"), "w", encoding="utf-8").write("\n".join(md))
print(len(seg), "segments")
