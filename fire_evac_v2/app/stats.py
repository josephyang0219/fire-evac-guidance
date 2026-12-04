"""條件辨識統計（2026-12-02）：光線模擬與物件實測用。

中控台鏡頭牆上方選光線代號 L1–L8、填情境，按「開始統計」；之後伺服器收到的每筆板子回報（/api/dev/<MAC>/detections）
都會累計，每台各一份：
  回報筆數、有框筆數與比例、各類別框數與平均信心（類別名 evac.CLASSES）、同一類別連續 ≥3 筆出現的次數、
  平均畫面亮度 lum（伺服器上最近一張快照的亮度，要開鏡頭牆即時更新才有）、離線秒數（回報間隔超過 OFF_GAP_S 的部分，
  加上開始後還沒回報、結束前已停的時間）、重開次數（boots 的增加量）。
按「結束統計」存成 captures/stats/<時間>_<L代號>_<情境>.json 與 .csv（每台一列；captures/ 不進 git），
GET /api/stats 列出歷次結果。同一時間只有一段統計。沒在統計時，server.py 每筆回報只多一個 `if RUN`。
"""
import csv, json, os, re, time

import evac as E

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "captures", "stats")
LIGHTS = {"L1": "模型燈全開", "L2": "白天", "L3": "晚上室內燈", "L4": "很暗", "L5": "手電筒", "L6": "移動陰影", "L7": "開關燈", "L8": "OLED 箭頭"}
OFF_GAP_S = 3.0          # 兩筆回報間隔超過這麼久，超出 1 秒的部分算離線（板子每秒回報 1 次）
RUN_MIN = 3              # 同一類別連續出現這麼多筆算 1 次「連續」
RUN = None               # 統計中：dict(light, scene, t0, boards={mac: acc})；沒在統計 = None


def _acc(d, t0):
    return dict(name=d.get("name", ""), slot=d.get("slot"), n=0, n_box=0, cls={}, streak={}, runs=0,
                lum_sum=0.0, lum_n=0, off_s=0.0, last=None, t_first=None, boots0=d.get("boots", 0), boots=d.get("boots", 0))


def start(light, scene, dev):
    """開始一段統計；已有一段在跑就回錯誤字串"""
    global RUN
    if RUN:
        return "已經有一段統計在跑，先按「結束統計」"
    light = (light or "").upper()
    if light not in LIGHTS:
        return "光線代號要是 L1–L8"
    t0 = time.time()
    RUN = dict(light=light, scene=(scene or "").strip()[:40], t0=t0, boards={m: _acc(d, t0) for m, d in dev.items()})
    return None


def on_report(mac, d, b, now):
    """每筆板子回報呼叫一次（只在 RUN 時）"""
    a = RUN["boards"].get(mac)
    if a is None:
        a = RUN["boards"][mac] = _acc(d, RUN["t0"])
    prev = a["last"] if a["last"] is not None else RUN["t0"]
    if now - prev > OFF_GAP_S:
        a["off_s"] += now - prev - 1.0
    a["last"] = now
    if a["t_first"] is None:
        a["t_first"] = now
    a.update(name=d.get("name", a["name"]), slot=d.get("slot"), boots=d.get("boots", 0))
    a["n"] += 1
    dets = b.get("dets") or []
    if dets:
        a["n_box"] += 1
    seen = set()
    for x in dets:
        try:
            c, conf = int(x[0]), float(x[5])
        except (TypeError, ValueError, IndexError):
            continue
        name = E.CLASSES[c] if 0 <= c < len(E.CLASSES) else f"cls{c}"
        k = a["cls"].setdefault(name, [0, 0.0]); k[0] += 1; k[1] += conf
        seen.add(name)
    for name in set(a["streak"]) | seen:          # 連續：同一類別在連續幾筆回報都有
        s = a["streak"].get(name, 0) + 1 if name in seen else 0
        a["streak"][name] = s
        if s == RUN_MIN:
            a["runs"] += 1
    if d.get("lum") is not None:
        a["lum_sum"] += d["lum"]; a["lum_n"] += 1


def _row(mac, a, t_end):
    tail = t_end - (a["last"] if a["last"] is not None else RUN["t0"])
    off = a["off_s"] + (max(0.0, tail - 1.0) if tail > OFF_GAP_S else 0.0)
    return dict(mac=mac, name=a["name"], slot=a["slot"] or "", reports=a["n"], with_box=a["n_box"],
                box_pct=round(100 * a["n_box"] / a["n"], 1) if a["n"] else 0.0,
                classes={k: dict(n=v[0], conf=round(v[1] / v[0], 3)) for k, v in sorted(a["cls"].items())},
                runs=a["runs"], lum=round(a["lum_sum"] / a["lum_n"], 1) if a["lum_n"] else None,
                offline_s=round(off, 1), reboots=max(0, a["boots"] - a["boots0"]))


def live():
    """state 廣播用的精簡版（RUN 時才有）：每台 box_pct、各類框數、連續次數"""
    if not RUN:
        return None
    now = time.time()
    return dict(light=RUN["light"], scene=RUN["scene"], sec=round(now - RUN["t0"]),
                boards={m: dict(n=a["n"], box_pct=round(100 * a["n_box"] / a["n"]) if a["n"] else 0,
                                cls={k: v[0] for k, v in a["cls"].items()}, runs=a["runs"]) for m, a in RUN["boards"].items()})


def reset(dev):
    """清空（2026-12-04）：統計中 → 計數歸零、從現在重新計時（同樣的光線與情境，不存檔）；回傳給使用者的訊息"""
    global RUN
    if not RUN:
        return "已清空上一段的表格（存檔不受影響）"
    t0 = time.time()
    RUN = dict(RUN, t0=t0, boards={m: _acc(d, t0) for m, d in dev.items()})
    return "計數已歸零，從現在重新統計（這段不存檔）"


def _safe(t):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", t).strip("_")[:40] or "未命名"


def stop():
    """結束並存檔；回傳 (結果 dict, 錯誤字串)"""
    global RUN
    if not RUN:
        return None, "現在沒有統計在跑"
    t_end = time.time()
    rows = sorted((_row(m, a, t_end) for m, a in RUN["boards"].items()), key=lambda r: (r["slot"] or "9", r["mac"]))
    res = dict(light=RUN["light"], light_name=LIGHTS[RUN["light"]], scene=RUN["scene"],
               start=time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(RUN["t0"])), sec=round(t_end - RUN["t0"], 1),
               classes=list(E.CLASSES), boards=rows)
    os.makedirs(DIR, exist_ok=True)
    base = f"{time.strftime('%Y%m%d_%H%M%S', time.localtime(RUN['t0']))}_{RUN['light']}_{_safe(RUN['scene'])}"
    res["file"] = base
    json.dump(res, open(os.path.join(DIR, base + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    with open(os.path.join(DIR, base + ".csv"), "w", encoding="utf-8-sig", newline="") as f:   # BOM：Excel 直接開不亂碼
        w = csv.writer(f)
        w.writerow(["light", "scene", "slot", "name", "mac", "reports", "with_box", "box_pct", "runs", "lum", "offline_s", "reboots"]
                   + [f"{c}_n" for c in E.CLASSES] + [f"{c}_conf" for c in E.CLASSES])
        for r in rows:
            w.writerow([res["light"], res["scene"], r["slot"], r["name"], r["mac"], r["reports"], r["with_box"], r["box_pct"], r["runs"],
                        "" if r["lum"] is None else r["lum"], r["offline_s"], r["reboots"]]
                       + [r["classes"].get(c, {}).get("n", 0) for c in E.CLASSES]
                       + [r["classes"].get(c, {}).get("conf", "") for c in E.CLASSES])
    RUN = None
    return res, None


def history():
    """GET /api/stats：歷次結果，新的在前"""
    if not os.path.isdir(DIR):
        return []
    out = []
    for fn in sorted(os.listdir(DIR), reverse=True):
        if fn.endswith(".json"):
            try:
                out.append(json.load(open(os.path.join(DIR, fn), encoding="utf-8")))
            except Exception:
                pass
    return out
