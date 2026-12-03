# -*- coding: utf-8 -*-
"""離線（GitHub Pages）可操作的中控台：用實拍畫面＋模型辨識結果組成幾個情境步驟，嵌進最新的 static/index.html。
    python build_web_console.py scenario.json det_real1.json out.html
scenario.json: {"steps":[{"t":"00:00","note":"…","cams":{"1E":{"img":"path.jpg","det":"<det key>"}, …}}, …]}
det json: {"<det key>": [[cls, conf, x0, y0, x1, y1], …]}（smoke_eval 的格式，座標 0～1）
頁面上的點地圖工具（放障礙物、加煙霧、閘門、新增人員、人員移動模擬…）都在瀏覽器裡計算，不需要伺服器。"""
import base64, io, json, math, os, sys
APP = os.path.join(os.path.dirname(__file__), "..", "app")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "sim")); sys.path.insert(0, APP)
import evac as E, states as ST
from PIL import Image

scn, detf, out = sys.argv[1:4]
SC = json.load(open(scn, encoding="utf-8")); D = json.load(open(detf, encoding="utf-8"))
CONF = 0.4

def boxes(key):
    return [[c, round((x0 + x1) / 2, 4), round((y0 + y1) / 2, 4), round(x1 - x0, 4), round(y1 - y0, 4), cf] for c, cf, x0, y0, x1, y1 in D.get(key, []) if cf >= CONF]

def cam_people(dets):
    pts = []
    for (fl, c), ds in dets.items():
        for cl, cx, cy, w, h, cf in ds:
            if cl != 6: continue
            q = E.unproject(fl, c, cx * E.IMG_W, min(cy + h / 2, 0.99) * E.IMG_H, E.FLOOR_TOP)
            if q and E.locate(fl, *q): pts.append((cf, fl, q[0], q[1], f"{fl}{c}"))
    outp = []
    for cf, fl, x, y, slot in sorted(pts, reverse=True):
        if any(o["floor"] == fl and math.hypot(o["x"] - x, o["y"] - y) < 25 for o in outp): continue
        outp.append(dict(name=f"鏡頭偵測 {fl}F-{sum(o['floor'] == fl for o in outp) + 1}", role="evacuee", floor=fl, x=round(x, 1), y=round(y, 1), cam=slot, conf=round(cf, 2)))
    return outp

seq, images = [], {}
online = {(fl, c) for fl in E.FLOORS for c in E.CAMS}
for k, stp in enumerate(SC["steps"]):
    dets = {}
    for slot, v in stp["cams"].items():
        dets[(int(slot[0]), slot[1])] = boxes(v.get("det", "")) if v.get("det") else []
        im = Image.open(v["img"]).convert("RGB").resize((640, 480)); b = io.BytesIO(); im.save(b, "JPEG", quality=78)
        images[f"{k}:{slot}"] = "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()
    st = E.fuse(dets)
    ppl = cam_people(dets)
    E.crowd_count(st, [(p["floor"], p["x"], p["y"]) for p in ppl])
    fire = ST.fire_estimate(st)
    leds, dist = E.plan(st, fire=fire)
    for n, p in enumerate(ppl, 1):
        fl = p["floor"]; c = E.FLOORS[fl]["ringc"]
        i, j = min(((i, j) for i in (-1, 0, 1) for j in (-1, 0, 1)), key=lambda ij: (ij[0] * c - p["x"]) ** 2 + (ij[1] * c - p["y"]) ** 2)
        p.update(id=f"cam{n}", dir=leds[(fl, i, j)][0], trapped=leds[(fl, i, j)][0] == "X")
    js = ST.to_json(dict(t=stp["t"], note=stp["note"]), st, leds, online, people=ppl)
    js["dets"] = {f"{fl}{c}": v for (fl, c), v in dets.items()}
    seq.append(js)
    print(k, stp["note"], "people", len(ppl), "blocked", sum(1 for s in st.values() if s["gate"] or s["rate"] >= E.BLOCK_RATE), "smoke", sum(1 for s in st.values() if s["smoke"] > 0.05))

html = open(os.path.join(APP, "static", "index.html"), encoding="utf-8").read()
inject = "<script>window.__EMBED__=" + json.dumps({"seq": seq, "images": images, "label": SC.get("label", "回放模式"), "openDev": True}, ensure_ascii=False) + ";</script>\n"
i = html.index("<script>")
open(out, "w", encoding="utf-8").write(html[:i] + inject + html[i:])
print("wrote", out, os.path.getsize(out) // 1024, "KB")
