# -*- coding: utf-8 -*-
"""一組空場景（標註全空）的誤判框數／張：v6 和 v7b 各跑一次，依鏡頭（檔名 <slot>_<板>_）分開，conf 0.4 和 0.5。
快照 640×480 先整張縮成 576×320（和 build_v7.py 一樣）。

    python eval_empty_set.py <images 資料夾> <輸出 json>
"""
import sys, os, json, subprocess, shutil, glob, collections
from PIL import Image
SRC, OUT = sys.argv[1], sys.argv[2]
WORK = os.path.join(os.path.expanduser("~"), "fire_retrain7")
W = {"v6": os.path.join(WORK, "weights", "small7_v6_best.pt"), "v7b": os.path.join(WORK, "runs", "v7b_last", "weights", "best.pt")}
EN = ["cabinet", "boxes", "furniture", "rubble", "gate", "smoke", "person"]
tmp = os.path.join(WORK, "tmp_empty_eval"); shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
for f in sorted(glob.glob(os.path.join(SRC, "*.jpg"))):   # 複製到英文路徑並縮放
    Image.open(f).convert("RGB").resize((576, 320), Image.BILINEAR).save(os.path.join(tmp, os.path.basename(f)), quality=95)
rep = {}
for tag, w in W.items():
    pj = os.path.join(WORK, f"pred_empty_{tag}.json")
    subprocess.run([sys.executable, "infer_v7.py", w, pj, tmp], cwd=os.path.join(WORK, "yolov7"), check=True,
                   env=dict(os.environ, TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD="1"), capture_output=True)
    P = json.load(open(pj))
    for th in (0.4, 0.5):
        by = collections.defaultdict(lambda: [0, 0, 0]); cls = collections.Counter()
        for ip, dets in P.items():
            cam = "_".join(os.path.basename(ip).split("_")[:2]); d = [x for x in dets if x[5] >= th]
            by[cam][0] += 1; by[cam][1] += len(d); by[cam][2] += bool(d); cls.update(EN[x[0]] for x in d)
        n = sum(v[0] for v in by.values()); b = sum(v[1] for v in by.values()); fr = sum(v[2] for v in by.values())
        rep[f"{tag}@{th}"] = dict(n=n, boxes_per_img=round(b / n, 3), frames_with_fp=round(fr / n, 3), by_class=dict(cls),
                                  by_camera={k: round(v[1] / v[0], 3) for k, v in sorted(by.items())})
json.dump(rep, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for k, v in rep.items(): print(k, v["boxes_per_img"], v["frames_with_fp"], v["by_camera"], v["by_class"])
