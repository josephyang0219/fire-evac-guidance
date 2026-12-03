# -*- coding: utf-8 -*-
"""v7 實拍資料盤點（2026-12-02）：掃 captures/_export 每個匯出組，依影像內容 SHA-1 去重，
列出每個子組（組名）張數、標註非空比例、各類框數，以及 sources.csv 的鏡頭／光線欄位。

    python inventory.py <_export 資料夾> <輸出 json>

匯出是累積的（後面的匯出包含前面的組），所以以內容雜湊去重，記下每張圖第一次出現的位置。
"""
import sys, os, csv, json, hashlib, glob, collections
EXP, OUT = sys.argv[1], sys.argv[2]
EN = ["cabinet", "boxes", "furniture", "rubble", "gate", "smoke", "person"]


def sha1(p):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


uniq = {}          # sha1 -> record
appear = collections.Counter()
exports = sorted(d for d in os.listdir(EXP) if os.path.isdir(os.path.join(EXP, d)))
for ex in exports:
    root = os.path.join(EXP, ex)
    meta = {}
    sc = os.path.join(root, "sources.csv")
    if os.path.exists(sc):
        with open(sc, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                meta[r["stem"].replace("\\", "/")] = r
    for img in glob.glob(os.path.join(root, "**", "images", "*.jpg"), recursive=True):
        rel = os.path.relpath(img, root).replace("\\", "/")
        sub = rel.split("/images/")[0] if "/images/" in rel else ""
        stem = os.path.splitext(os.path.basename(img))[0]
        lab = os.path.join(os.path.dirname(os.path.dirname(img)), "labels", stem + ".txt")
        lines = []
        if os.path.exists(lab):
            lines = [l.split() for l in open(lab, encoding="utf-8") if l.strip()]
        h = sha1(img)
        appear[h] += 1
        if h in uniq:
            # 同一張圖若在後面的匯出換了標註，留最後一次（使用者可能改過標）
            if lines != uniq[h]["lines"]:
                uniq[h]["label_changed"] = True
                uniq[h]["lines"] = lines
                uniq[h]["label_path"] = lab
            continue
        m = meta.get((sub + "/" + stem) if sub else stem, {})
        uniq[h] = dict(sha1=h, export=ex, sub=sub or m.get("name", ""), img=img, label_path=lab, lines=lines,
                       slot=m.get("slot", stem.split("_")[0]), board=stem.split("_")[1] if "_" in stem else "",
                       light=m.get("light", ""), kind=m.get("kind", ""), set=m.get("set", ""))

groups = collections.OrderedDict()
for r in uniq.values():
    k = (r["export"], r["sub"])
    g = groups.setdefault(k, dict(export=r["export"], sub=r["sub"], n=0, nonempty=0, boxes=collections.Counter(),
                                  slots=collections.Counter(), lights=collections.Counter(), kinds=collections.Counter()))
    g["n"] += 1
    g["nonempty"] += bool(r["lines"])
    for l in r["lines"]:
        g["boxes"][EN[int(l[0])]] += 1
    g["slots"][r["slot"]] += 1
    g["lights"][r["light"]] += 1
    g["kinds"][r["kind"]] += 1

print(f"exports={len(exports)} unique_images={len(uniq)} total_appearances={sum(appear.values())} "
      f"label_changed={sum(1 for r in uniq.values() if r.get('label_changed'))}")
for g in groups.values():
    print(f"{g['export']} | {g['sub'][:28]:28s} | n={g['n']:4d} lab={g['nonempty']:4d} | "
          f"{dict(g['boxes'])} | kind={dict(g['kinds'])} | light={dict(g['lights'])} | slots={len(g['slots'])}")
json.dump(dict(records=list(uniq.values()),
               groups=[dict(g, boxes=dict(g["boxes"]), slots=dict(g["slots"]), lights=dict(g["lights"]), kinds=dict(g["kinds"]))
                       for g in groups.values()]),
          open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
