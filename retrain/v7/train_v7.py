# -*- coding: utf-8 -*-
"""v7 實拍重訓（2026-12-03），本機 RTX 5060 Laptop。工作資料夾 %USERPROFILE%\\fire_retrain7（英文路徑），長 log 都寫檔。

  python train_v7.py setup         下載 yolov7、修相容性、複製 cfg／hyp／v6 權重
  python train_v7.py train [EP]    從 v6（small7_v6_best.pt）微調，預設 40 輪
  python train_v7.py eval          v6 對 v7：holdout 空場景誤判（依光線、鏡頭）、障礙物召回／mAP、1F 實拍煙、合成 val
  python train_v7.py aspect        確認快照 640×480 要「整張縮放」還是「上下裁成 16:9」才和板上偵測一致（用 v6 對 ondev.jsonl）

資料集由 build_v7.py 產生在 fire_retrain7\\v7\\。
"""
import sys, os, subprocess, urllib.request, zipfile, shutil, re, glob, json, time, csv
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
WORK = os.path.join(os.path.expanduser("~"), "fire_retrain7")
PY = sys.executable
Y7 = os.path.join(WORK, "yolov7")
V7 = os.path.join(WORK, "v7")
ENV = dict(os.environ, TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD="1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
EN = ["cabinet", "boxes", "furniture", "rubble", "gate", "smoke", "person"]
W6 = os.path.join(WORK, "weights", "small7_v6_best.pt")
RUN = os.environ.get("RT_NAME", "v7")              # v7b：RT_NAME=v7b RT_INIT=<v7 best.pt>
W7 = os.path.join(WORK, "runs", RUN, "weights", "best.pt")
INIT = os.environ.get("RT_INIT", W6)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def sh(cmd, cwd=None, logf=None):
    log("RUN", " ".join(map(str, cmd))[:300])
    with open(logf, "a", encoding="utf-8", errors="replace") as lf:
        p = subprocess.run(cmd, cwd=cwd, env=ENV, stdout=lf, stderr=subprocess.STDOUT)
    if p.returncode: raise SystemExit(f"失敗（{p.returncode}），看 {logf}")


def setup():
    os.makedirs(os.path.join(WORK, "logs"), exist_ok=True)
    if not os.path.isdir(Y7):
        z = os.path.join(WORK, "yolov7.zip")
        urllib.request.urlretrieve("https://codeload.github.com/WongKinYiu/yolov7/zip/refs/heads/main", z)
        zipfile.ZipFile(z).extractall(WORK); os.rename(os.path.join(WORK, "yolov7-main"), Y7)

    def patch(pattern, repl, files):
        n = 0
        for p in files:
            s = open(p, encoding="utf-8").read(); s2, k = re.subn(pattern, repl, s)
            if k: open(p, "w", encoding="utf-8").write(s2); n += k
        return n
    py = glob.glob(os.path.join(Y7, "*.py")) + glob.glob(os.path.join(Y7, "utils", "*.py")) + glob.glob(os.path.join(Y7, "models", "*.py"))
    loss = os.path.join(Y7, "utils", "loss.py")
    log("patch", patch(r"np\.int\b", "int", py), patch(r"np\.float\b", "float", py), patch(r"np\.trapz\(", "np.trapezoid(", py),
        patch(r'torch\.zeros_like\(cost, device="cpu"\)', "torch.zeros_like(cost)", [loss]),
        patch(r"gj\.clamp_\(0, gain\[3\] - 1\), gi\.clamp_\(0, gain\[2\] - 1\)", "gj.clamp_(0, gain[3].long() - 1), gi.clamp_(0, gain[2].long() - 1)", [loss]),
        # torch 2.6+：torch.load 預設 weights_only=True，yolov7 的 .pt 是整個模型物件
        patch(r"torch\.load\(([^()]*?)map_location=([\w.]+(?:\('cpu'\))?)\)", r"torch.load(\1map_location=\2, weights_only=False)", py))
    for src, dst in (("retrain/config/yolov7-tiny-fire7.yaml", "cfg/yolov7-tiny-fire7.yaml"), ("retrain/config/hyp.ft7.yaml", "cfg/hyp.ft7.yaml"),
                     ("retrain/experiments/small7_results/weights/small7_v6_best.pt", "weights/small7_v6_best.pt")):
        d = os.path.join(WORK, dst); os.makedirs(os.path.dirname(d), exist_ok=True); shutil.copy2(os.path.join(REPO, src), d)
    log("setup done")


def train(ep=40):
    # 從 v6 接續（同樣 7 類，偵測頭不用重學）；lr 比 v6 低一點，避免把合成學到的閘門／人偶洗掉
    hyp = os.path.join(WORK, "cfg", "hyp.v7.yaml")
    s = open(os.path.join(WORK, "cfg", "hyp.ft7.yaml"), encoding="utf-8").read()
    s = re.sub(r"^lr0: .*$", "lr0: 0.004", s, flags=re.M); s = re.sub(r"^warmup_epochs: .*$", "warmup_epochs: 1.0", s, flags=re.M)
    open(hyp, "w", encoding="utf-8").write(s)
    sh([PY, "train.py", "--device", "0", "--workers", "2", "--batch-size", "16", "--data", os.path.join(V7, "ds", "data.yaml"),
        "--img", "576", "576", "--cfg", os.path.join(WORK, "cfg", "yolov7-tiny-fire7.yaml"), "--hyp", hyp, "--weights", INIT,
        "--epochs", str(ep), "--project", os.path.join(WORK, "runs"), "--name", RUN, "--exist-ok", "--cache-images"],
       cwd=Y7, logf=os.path.join(WORK, "logs", f"train_{RUN}.log"))
    log("train done")


INFER = r'''
import sys, os, glob, json, torch, cv2, numpy as np, warnings; warnings.filterwarnings("ignore")
sys.path.insert(0, os.getcwd())
from models.experimental import attempt_load
from utils.general import non_max_suppression
from utils.datasets import letterbox
W, OUT, dirs = sys.argv[1], sys.argv[2], sys.argv[3:]
m = attempt_load(W, map_location="cuda").eval()
res = {}
for d in dirs:
    for ip in sorted(glob.glob(os.path.join(d, "*.jpg"))):
        im0 = cv2.imdecode(np.fromfile(ip, dtype=np.uint8), cv2.IMREAD_COLOR)  # cv2.imread 讀不了中文路徑
        if os.environ.get("CROP169") and im0.shape[:2] == (480, 640): im0 = im0[60:420]
        h0, w0 = im0.shape[:2]
        if os.environ.get("RESIZE576") : im0 = cv2.resize(im0, (576, 320)); h0, w0 = 320, 576
        im = letterbox(im0, 576, stride=32, auto=False)[0][:, :, ::-1].transpose(2, 0, 1).copy()
        t = torch.from_numpy(im).float().cuda()[None] / 255
        with torch.no_grad(): det = non_max_suppression(m(t)[0], 0.1, 0.5)[0].cpu().numpy()
        r = min(576 / h0, 576 / w0); pw, ph = (576 - w0 * r) / 2, (576 - h0 * r) / 2
        out = []
        for x0, y0, x1, y1, c, k in det:
            x0, x1 = (x0 - pw) / r / w0, (x1 - pw) / r / w0; y0, y1 = (y0 - ph) / r / h0, (y1 - ph) / r / h0
            out.append([int(k), round(float((x0 + x1) / 2), 4), round(float((y0 + y1) / 2), 4), round(float(x1 - x0), 4), round(float(y1 - y0), 4), round(float(c), 3)])
        res[ip] = out
json.dump(res, open(OUT, "w"))
'''


def infer(w, out, dirs, **env):
    open(os.path.join(Y7, "infer_v7.py"), "w", encoding="utf-8").write(INFER)
    e = dict(ENV, **env)
    with open(os.path.join(WORK, "logs", "infer.log"), "a", encoding="utf-8", errors="replace") as lf:
        p = subprocess.run([PY, "infer_v7.py", w, out] + dirs, cwd=Y7, env=e, stdout=lf, stderr=subprocess.STDOUT)
    if p.returncode: raise SystemExit("infer 失敗，看 logs/infer.log")
    return json.load(open(out))


def iou(a, b):
    ax0, ay0, ax1, ay1 = a[0] - a[2] / 2, a[1] - a[3] / 2, a[0] + a[2] / 2, a[1] + a[3] / 2
    bx0, by0, bx1, by1 = b[0] - b[2] / 2, b[1] - b[3] / 2, b[0] + b[2] / 2, b[1] + b[3] / 2
    iw, ih = max(0, min(ax1, bx1) - max(ax0, bx0)), max(0, min(ay1, by1) - max(ay0, by0))
    u = a[2] * a[3] + b[2] * b[3] - iw * ih
    return iw * ih / u if u > 0 else 0


def aspect():
    """v6 在 L2 快照上，用兩種前處理推論，和板上 ondev.jsonl 的框比對（同類別 IoU）。"""
    d = glob.glob(os.path.join(REPO, "retrain", "real", "empty", "L2*"))[0]
    on = [json.loads(l) for l in open(os.path.join(d, "ondev.jsonl"), encoding="utf-8")]
    on = [o for o in on if o["dets"]][:300]
    tmp = os.path.join(WORK, "aspect_tmp"); shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
    for k, o in enumerate(on): shutil.copy2(os.path.join(d, o["file"]), os.path.join(tmp, f"{k:04d}.jpg"))
    confs = sorted(x[5] for o in on for x in o["dets"])
    rep = {"n_frames_with_board_dets": len(on), "board_min_conf": confs[0] if confs else None}
    for name, env in (("squash", dict(RESIZE576="1")), ("crop16x9", dict(CROP169="1", RESIZE576="1"))):
        pr = infer(W6, os.path.join(WORK, f"aspect_{name}.json"), [tmp], **env)
        ious = []
        for k, o in enumerate(on):
            p = [x for x in pr[os.path.join(tmp, f"{k:04d}.jpg")] if x[5] >= 0.3]
            for b in o["dets"]:
                best = max([iou(b[1:5], x[1:5]) for x in p if x[0] == b[0]] or [0])
                ious.append(best)
        rep[name] = dict(mean_iou=round(sum(ious) / len(ious), 3), match50=round(sum(i >= 0.5 for i in ious) / len(ious), 3), n=len(ious))
    json.dump(rep, open(os.path.join(WORK, "aspect.json"), "w"), indent=1); log(rep)


def evaluate():
    man = list(csv.DictReader(open(os.path.join(V7, "manifest.csv"), encoding="utf-8-sig")))
    meta = {m["stem"]: m for m in man}
    tests = sorted(glob.glob(os.path.join(V7, "test", "*")))
    rep = {}
    preds = {tag: infer(w, os.path.join(WORK, f"pred_{tag}.json"), [os.path.join(t, "images") for t in tests])
             for tag, w in (("v6", W6), ("v7", W7))}
    for tag, P in preds.items():
        R = rep.setdefault(tag, {})
        for t in tests:
            name = os.path.basename(t)
            ims = sorted(glob.glob(os.path.join(t, "images", "*.jpg")))
            for th in (0.4, 0.5):
                if name.startswith("empty_"):
                    by = {}
                    for ip in ims:
                        b = meta[os.path.basename(ip)[:-4]]["board"]; n = sum(1 for x in P[ip] if x[5] >= th)
                        v = by.setdefault(b, [0, 0, 0]); v[0] += 1; v[1] += n; v[2] += n > 0
                    tot = [sum(v[i] for v in by.values()) for i in range(3)]
                    R[f"{name}@{th}"] = dict(n=tot[0], boxes_per_img=round(tot[1] / tot[0], 3), frames_with_fp=round(tot[2] / tot[0], 3),
                                             by_board={b: round(v[1] / v[0], 3) for b, v in by.items()})
                elif name.startswith("smoke1F"):
                    hit = sum(1 for ip in ims if any(x[0] == 5 and x[5] >= th for x in P[ip]))
                    other = sum(1 for ip in ims for x in P[ip] if x[0] != 5 and x[5] >= th)
                    R[f"{name}@{th}"] = dict(n=len(ims), frames_with_smoke_det=round(hit / len(ims), 3), nonsmoke_boxes_per_img=round(other / len(ims), 3))
                else:  # 有標註的物件測試組：各類召回（IoU 0.5）
                    tp = [0] * 7; ng = [0] * 7; fp = [0] * 7
                    for ip in ims:
                        lp = os.path.join(t, "labels", os.path.basename(ip)[:-4] + ".txt")
                        g = [[int(float(v)) if i == 0 else float(v) for i, v in enumerate(l.split())] for l in open(lp) if l.strip()]
                        p = [x for x in P[ip] if x[5] >= th]; used = set()
                        for gg in g:
                            ng[gg[0]] += 1
                            c = [(iou(gg[1:5], x[1:5]), j) for j, x in enumerate(p) if x[0] == gg[0] and j not in used]
                            c = [z for z in c if z[0] >= 0.5]
                            if c: used.add(max(c)[1]); tp[gg[0]] += 1
                        fp = [fp[k] + sum(1 for j, x in enumerate(p) if j not in used and x[0] == k) for k in range(7)]
                    R[f"{name}@{th}"] = {EN[k]: dict(n=ng[k], recall=round(tp[k] / ng[k], 3) if ng[k] else None, fp=fp[k]) for k in range(7)}
    # mAP@0.5：用 yolov7 test.py（有標註的組）
    for t in tests:
        name = os.path.basename(t)
        if name.startswith(("empty_", "smoke1F")): continue
        y = os.path.join(WORK, f"data_test_{name}.yaml")
        open(y, "w", encoding="utf-8").write(f"train: {t}/images\nval: {t}/images\nnc: 7\nnames: {EN}\n".replace("\\", "/"))
        for tag, w in (("v6", W6), ("v7", W7)):
            lf = os.path.join(WORK, "logs", f"test_{tag}_{name}.log")
            if os.path.exists(lf): os.remove(lf)
            sh([PY, "test.py", "--data", y, "--img", "576", "--batch", "16", "--conf", "0.001", "--iou", "0.65", "--weights", w, "--task", "val",
                "--verbose", "--project", os.path.join(WORK, "runs"), "--name", f"test_{tag}_{name}", "--exist-ok"], cwd=Y7, logf=lf)
            txt = open(lf, encoding="utf-8", errors="replace").read()
            mm = re.search(r"^\s+all\s+\d+\s+\d+\s+[\d.]+\s+[\d.]+\s+([\d.]+)", txt, re.M)
            per = {c: float(v) for c, v in re.findall(r"^\s+(\w+)\s+\d+\s+\d+\s+[\d.]+\s+[\d.]+\s+([\d.]+)", txt, re.M) if c in EN}
            rep[tag][f"{name}_mAP50"] = dict(all=float(mm.group(1)) if mm else None, per_class=per)
    json.dump(rep, open(os.path.join(WORK, f"eval_{RUN}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    log("eval done ->", os.path.join(WORK, "eval_v7.json"))


if __name__ == "__main__":
    st = sys.argv[1]; a = [int(x) for x in sys.argv[2:]]
    {"setup": setup, "train": train, "eval": evaluate, "aspect": aspect}[st](*a)
