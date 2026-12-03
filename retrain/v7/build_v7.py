# -*- coding: utf-8 -*-
"""v7 資料集（2026-12-03）：實拍（中控台 /label 匯出＋retrain/real/empty）＋部分合成 fire7，依「光線 × 鏡頭」留 holdout。

    python build_v7.py <repo 根目錄> <inventory.json> <fire7 資料夾> <輸出資料夾>

輸出：
  ds/images|labels/train|val      訓練用（YOLO 格式，data.yaml）
  test/<名稱>/images|labels       沒參與訓練的測試組（見 TESTS）
  manifest.csv                    每張圖：來源、鏡頭、光線、切分、煙標來源
  smoke_labels.csv                Claude 標的煙框（待使用者抽查）

實拍圖都從 640×480 快照直接縮放成 576×320：板子的 NN 通道（576×320）和快照通道（VGA）都是整個鏡頭畫面
縮放而來，標註是相對座標，縮放後不變。

煙框：通煙組原本沒有煙框。以下 SMOKE 表是人工抽圖（smoke_screen.py＋screen_sheet.py 初篩後看圖）決定的時段；
框 = 整個畫面（整片霧）。試過「和點煙前背景的差異區域」，會被曝光、手電筒變化帶走，框不到煙柱，所以不用。
訓練組的煙圖複製 3 份（煙只有 74 張）。
"""
import sys, os, csv, json, glob, random, hashlib, collections
import numpy as np
from PIL import Image, ImageFilter

REPO, INV, FIRE7, OUT = sys.argv[1:5]
random.seed(7)
EXPORT = os.path.join(REPO, "fire_evac_v2", "app", "captures", "_export")
EMPTY = os.path.join(REPO, "retrain", "real", "empty")
HOLD_BOARD = "436C"                                   # 沒看過的鏡頭：整台不進訓練
G1, G2, G3 = "通煙01 暗 障礙 1F", "通煙02 暗 空 2F 打光", "通煙03 暗 空 2F 打光"

# 通煙組每個鏡頭：use = train / val / test_smoke / skip；smoke = 有煙的序號範圍；amb = 不確定（丟掉）
# 每個鏡頭最後 2 張是錄完掀蓋，一律丟掉。
SMOKE = {
    (G1, "1N"): dict(use="test_smoke", smoke=(216, 265), amb=(206, 215)),   # 有框但漏標人偶 → 只算煙召回
    (G1, "1W"): dict(use="test_smoke", smoke=(130, 267), amb=(100, 129)),   # 同上；100–129 手電筒閃，看不出
    (G1, "1E"): dict(use="skip"), (G1, "1S"): dict(use="skip"),             # 沒標物件、看不出煙
    (G2, "2E"): dict(use="val", smoke=(60, 74), amb=(51, 59)),              # 細煙柱 60–74
    (G2, "2S"): dict(use="val", smoke=None),                                # 有框、看不到煙
    (G2, "2N"): dict(use="skip"), (G2, "2W"): dict(use="skip"),
    (G3, "2S"): dict(use="train", smoke=(28, 101), amb=(8, 27)),            # 霧逐漸變濃
    (G3, "2W"): dict(use="train", smoke=None),                              # 有框、看不到煙
    (G3, "2E"): dict(use="skip"), (G3, "2N"): dict(use="skip"),             # 沒標物件；2E 霧很淡不確定
}
VAL_OBS = {"障礙物-11", "障礙物-12"}
INDOOR_SUBS = {"一般室內光線空模型": "L_一般室內",     # 20261204_021256 匯出（8 台各 16 張）
               "無光線空模型": "L_無光線"}          # 20261204_033200 匯出（8 台各 206 張；2E 暗光誤判「家具」的情境）
INDOOR_TRAIN = os.environ.get("INDOOR_TRAIN", "0") == "1"  # v7c 訓練時設 1
indoor = {}

recs = json.load(open(INV, encoding="utf-8"))["records"]
items = []   # dict(src, lines, split, board, light, kind, note)


def add(src, lines, split, board, light, kind, note=""):
    items.append(dict(src=src, lines=lines, split=split, board=board, light=light, kind=kind, note=note))


def light_of(sub):
    if sub.startswith("空場景-01"): return "L1_OLED"
    if sub.startswith("空場景"): return "L5_手電筒"
    if sub.startswith("障礙物"): return "L1_燈全開"
    if sub.startswith("通煙01"): return "暗"
    return "2F_暗_打光"


def smoke_box(img, bg):
    a = np.asarray(img.convert("L").resize((160, 90)).filter(ImageFilter.GaussianBlur(2)), dtype=np.float32)
    d = np.abs(a - bg)
    m = d > max(6.0, 3 * float(np.median(d)))
    frac = m.mean()
    if frac < 0.01 or frac > 0.6:
        return (0.5, 0.5, 1.0, 1.0), round(float(frac), 3)
    ys, xs = np.nonzero(m)
    x0, x1 = np.percentile(xs, [2, 98]) / 160; y0, y1 = np.percentile(ys, [2, 98]) / 90
    x1 += 1 / 160; y1 += 1 / 90
    if (x1 - x0) * (y1 - y0) > 0.6:
        return (0.5, 0.5, 1.0, 1.0), round(float(frac), 3)
    return ((x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0), round(float(frac), 3)


smoke_rows = []
by_slot = collections.defaultdict(list)
for r in recs:
    if r["sub"].startswith("通煙"):
        by_slot[(r["sub"], r["slot"])].append(r)
        continue
    light = light_of(r["sub"]); b = r["board"]
    lines = [" ".join(l) for l in r["lines"]]
    if r["sub"] in INDOOR_SUBS:   # 12-04 一般室內光線空模型：困難負樣本，切分在迴圈後依時間做
        indoor.setdefault((r["sub"], r["slot"]), []).append(r)
        continue
    if r["sub"].startswith("空場景"):
        lines = []
        split = "test:empty_" + light if (light.startswith("L5") or b == HOLD_BOARD) else "train"
        if light == "L1_OLED" and b != HOLD_BOARD: split = "train"
        add(r["img"], lines, split, b, light, "empty")
    else:  # 障礙物
        split = "test:obj_" + HOLD_BOARD if b == HOLD_BOARD else ("val" if r["sub"] in VAL_OBS else "train")
        add(r["img"], lines, split, b, light, "obstacle", r["sub"])

# 一般室內光線空模型（12-04，8 台各 16 張，標註全空）。v6／v7b 在這組的誤判見 README「一般室內光線」一節。
# v7c 才用：436C 整台＋其他每台時間最後 25% 當 holdout（不隨機）；INDOOR_TRAIN=0（預設）時整組都當 holdout，不進訓練。
for (sub, slot), rs in sorted(indoor.items()):
    lt = INDOOR_SUBS[sub]
    rs.sort(key=lambda x: os.path.basename(x["img"]))
    for k, r in enumerate(rs):
        hold = (not INDOOR_TRAIN) or r["board"] == HOLD_BOARD or k >= int(len(rs) * 0.75)
        add(r["img"], [], "test:empty_" + lt if hold else "train", r["board"], lt, "empty", f"{slot}#{k}")

for (sub, slot), rs in sorted(by_slot.items()):
    rule = SMOKE[(sub, slot)]
    if rule["use"] == "skip": continue
    rs = sorted(rs, key=lambda x: os.path.basename(x["img"]))[:-2]
    bg = np.median(np.stack([np.asarray(Image.open(x["img"]).convert("L").resize((160, 90)).filter(ImageFilter.GaussianBlur(2)), dtype=np.float32)
                             for x in rs[:5]]), axis=0)
    for i, r in enumerate(rs):
        sm = rule.get("smoke"); amb = rule.get("amb")
        if amb and amb[0] <= i <= amb[1]: continue
        has = bool(sm and sm[0] <= i <= sm[1])
        lines = [" ".join(l) for l in r["lines"]]
        if has:
            (x, y, w, h), frac = (0.5, 0.5, 1.0, 1.0), None
            lines.append(f"5 {x:.4f} {y:.4f} {w:.4f} {h:.4f}")
            smoke_rows.append(dict(group=sub, slot=slot, board=r["board"], i=i, file=os.path.basename(r["img"]),
                                   box=f"{x:.3f} {y:.3f} {w:.3f} {h:.3f}", diff_frac=frac, use=rule["use"], by="Claude（待使用者抽查）"))
        if rule["use"] == "test_smoke":
            add(r["img"], [l for l in lines if l.startswith("5 ")], "test:smoke1F_" + ("on" if has else "off"), r["board"], light_of(sub), "smoke", f"{slot}#{i}")
        else:
            add(r["img"], lines, rule["use"], r["board"], light_of(sub), "smoke" if has else "smoke_group_nosmoke", f"{slot}#{i}")

# retrain/real/empty：L2 傍晚、L3 夜間（12-01，空場景）
for d in sorted(glob.glob(os.path.join(EMPTY, "*"))):
    name = os.path.basename(d); light = "L2_傍晚" if name.startswith("L2") else "L3_夜間OLED"
    hold = {"L2_傍晚": "333A", "L3_夜間OLED": "43C8"}[light]
    for mac in sorted(os.listdir(d)):
        fs = sorted(glob.glob(os.path.join(d, mac, "*.jpg")))
        if not fs: continue
        b = mac[-4:]
        for k, f in enumerate(fs):
            if b in (HOLD_BOARD, hold): split = "test:empty_" + light
            else: split = "val" if k >= int(len(fs) * 0.85) else "train"   # 時間最後 15% 當 val，不隨機
            add(f, [], split, b, light, "empty")

# 合成 fire7：只取沒有煙框的圖（舊渲染的煙框大多看不到煙）。train 抽 1200 張、val 取 150 張、其餘 val 當合成測試組
for sp, n_take in (("train", 1200), ("val", None)):
    fs = sorted(glob.glob(os.path.join(FIRE7, "images", sp, "*")))
    ok = []
    for f in fs:
        lp = os.path.join(FIRE7, "labels", sp, os.path.splitext(os.path.basename(f))[0] + ".txt")
        lines = [l.strip() for l in open(lp, encoding="utf-8") if l.strip()] if os.path.exists(lp) else []
        if any(l.startswith("5 ") for l in lines): continue
        ok.append((f, lines))
    random.shuffle(ok)
    if sp == "train":
        for f, lines in ok[:n_take]: add(f, lines, "train", "synth", "synth", "synth")
    else:
        for k, (f, lines) in enumerate(ok): add(f, lines, "val" if k < 150 else "test:synth_val", "synth", "synth", "synth")

# 寫檔
man = []
for it in items:
    h = hashlib.sha1(it["src"].encode("utf-8")).hexdigest()[:12]
    stem = f"{it['kind'][:5]}_{it['board']}_{h}"
    if it["split"].startswith("test:"):
        base = os.path.join(OUT, "test", it["split"][5:]); sub = ""
    else:
        base = os.path.join(OUT, "ds"); sub = it["split"]
    di = os.path.join(base, "images", sub); dl = os.path.join(base, "labels", sub)
    os.makedirs(di, exist_ok=True); os.makedirs(dl, exist_ok=True)
    dst = os.path.join(di, stem + ".jpg")
    if not os.path.exists(dst):
        im = Image.open(it["src"]).convert("RGB")
        if im.size != (576, 320): im = im.resize((576, 320), Image.BILINEAR)
        im.save(dst, quality=95)
    txt = "\n".join(it["lines"]) + ("\n" if it["lines"] else "")
    open(os.path.join(dl, stem + ".txt"), "w", encoding="utf-8").write(txt)
    if it["split"] == "train" and it["kind"] == "smoke":
        for k in (1, 2):
            Image.open(dst).save(os.path.join(di, f"{stem}_dup{k}.jpg"), quality=95)
            open(os.path.join(dl, f"{stem}_dup{k}.txt"), "w", encoding="utf-8").write(txt)
    man.append(dict(stem=stem, split=it["split"], kind=it["kind"], board=it["board"], light=it["light"], note=it["note"],
                    n_boxes=len(it["lines"]), smoke=int(any(l.startswith("5 ") for l in it["lines"])), src=it["src"]))
with open(os.path.join(OUT, "manifest.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(man[0])); w.writeheader(); w.writerows(man)
with open(os.path.join(OUT, "smoke_labels.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(smoke_rows[0])); w.writeheader(); w.writerows(smoke_rows)
ds = os.path.join(OUT, "ds").replace("\\", "/")
open(os.path.join(OUT, "ds", "data.yaml"), "w", encoding="utf-8").write(
    f"train: {ds}/images/train\nval: {ds}/images/val\nnc: 7\nnames: ['cabinet', 'boxes', 'furniture', 'rubble', 'gate', 'smoke', 'person']\n")
c = collections.Counter((m["split"], m["kind"]) for m in man)
for k in sorted(c): print(k[0], k[1], c[k])
print("smoke boxes", collections.Counter(r["use"] for r in smoke_rows), "full-frame",
      sum(1 for r in smoke_rows if r["box"].startswith("0.500 0.500 1.000 1.000")))
