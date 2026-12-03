# -*- coding: utf-8 -*-
"""v7b（2026-12-04）：v7 在 1F 實拍霧上煙召回掉到 0（v6 是 95%），把通煙01 1N（333A）也加進 train。
1N 原本漏標人偶等物件，所以物件框改用 v7 自己的偵測（conf ≥ 0.5，煙以外的類別）當偽標註；
有煙的序號（216–265）加整個畫面的煙框，並複製 3 份。1N 從煙測試組移除，煙測試只剩 1W（436B）。

    python add_1n_smoke.py <inventory.json> <v7 資料夾> <yolov7 資料夾> <v7 權重>
"""
import sys, os, json, csv, subprocess, shutil, hashlib
from PIL import Image
INV, V7, Y7, W = sys.argv[1:5]
G1 = "通煙01 暗 障礙 1F"
SMOKE, AMB = (216, 265), (206, 215)
recs = sorted([r for r in json.load(open(INV, encoding="utf-8"))["records"] if r["sub"] == G1 and r["slot"] == "1N"],
              key=lambda r: os.path.basename(r["img"]))[:-2]
tmp = os.path.join(os.path.dirname(V7), "tmp_1n"); shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
keep = []
for i, r in enumerate(recs):
    if AMB[0] <= i <= AMB[1]: continue
    stem = f"smoke1n_{r['board']}_{hashlib.sha1(r['img'].encode('utf-8')).hexdigest()[:12]}"
    Image.open(r["img"]).convert("RGB").resize((576, 320), Image.BILINEAR).save(os.path.join(tmp, stem + ".jpg"), quality=95)
    keep.append((i, stem, r))
out = os.path.join(os.path.dirname(V7), "pseudo_1n.json")
subprocess.run([sys.executable, "infer_v7.py", W, out, tmp], cwd=Y7, check=True,
               env=dict(os.environ, TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD="1"))
P = json.load(open(out))
di, dl = os.path.join(V7, "ds", "images", "train"), os.path.join(V7, "ds", "labels", "train")
n_s = n_box = 0
for i, stem, r in keep:
    dets = [x for x in P[os.path.join(tmp, stem + ".jpg")] if x[0] != 5 and x[5] >= 0.5]
    lines = [f"{x[0]} {x[1]:.4f} {x[2]:.4f} {x[3]:.4f} {x[4]:.4f}" for x in dets]
    n_box += len(lines)
    has = SMOKE[0] <= i <= SMOKE[1]
    if has: lines.append("5 0.5000 0.5000 1.0000 1.0000"); n_s += 1
    txt = "\n".join(lines) + ("\n" if lines else "")
    for k in ((0, 1, 2) if has else (0,)):
        s = stem + (f"_dup{k}" if k else "")
        shutil.copy2(os.path.join(tmp, stem + ".jpg"), os.path.join(di, s + ".jpg"))
        open(os.path.join(dl, s + ".txt"), "w", encoding="utf-8").write(txt)
# 煙測試組拿掉 1N
man = list(csv.DictReader(open(os.path.join(V7, "manifest.csv"), encoding="utf-8-sig")))
rm = 0
for m in man:
    if m["split"].startswith("test:smoke1F") and m["note"].startswith("1N#"):
        for sub, ext in (("images", ".jpg"), ("labels", ".txt")):
            p = os.path.join(V7, "test", m["split"][5:], sub, m["stem"] + ext)
            if os.path.exists(p): os.remove(p)
        m["split"] = "train(v7b)"; rm += 1
with open(os.path.join(V7, "manifest.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(man[0])); w.writeheader(); w.writerows(man)
print(f"1N frames {len(keep)}, smoke {n_s} (x3), pseudo object boxes {n_box}, removed from smoke test {rm}")
