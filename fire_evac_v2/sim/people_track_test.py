"""人流追蹤回歸測試：people_flow/test/sim_test.cpp 的同一組情境，改在地板 mm 座標上跑 app/people_track.py。

模擬手動拖磁鐵的人偶（速度忽快忽慢、會停、偶爾漏偵測、偶有誤判），比對各計數線的計數與正確答案。
兩種模式：
  單鏡頭   直接給地板點（= C++ 版：一台鏡頭、一份框），每 125～155 ms 一幀
  8 鏡頭   人偶腳底用 evac.project 投影到每台看得到它的鏡頭，各自加像素抖動、各自漏偵測，再走伺服器的完整流程
           （project_people → merge → update），每 200 ms 一次（= 中控台 5 Hz 重算）
路線（1F）：A→B = 西路口 (-1,0) → 中央 → 東路口 (1,0) → 北轉 → 東側出口；B→A 反過來走到西側出口。
每條路線的正確答案：兩段走廊各 +1（該方向）、出口 +1。

python people_track_test.py            # 每情境 200 次，結果寫進 people_track_test_output.md
"""
import math, os, random, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app")); sys.path.insert(0, HERE)   # 同 server.py：sim/evac.py 優先
import evac as E
import people_track as PT

STRESS_BIAS = 10.0      # 2026-12-16 實機：同一顆跳棋在對面兩台鏡頭的投影相差 20～25 mm（第三張表用）
CAM_BIAS = 0.0          # 目前模擬用的每台鏡頭投影偏差（mm）
FW = 200.0                              # C++ 版的「畫面寬」換成 mm（一台鏡頭近半邊約看到 200 mm 走廊）
C1 = E.FLOORS[1]["ringc"]; C2 = E.FLOORS[2]["ringc"]
EX = PT.DOORS["EXIT_E"]; WX = PT.DOORS["EXIT_W"]
ROUTE_AB = [(-C1, 0), (C1, 0), (C1, EX[2]), (EX[1] + 6, EX[2])]          # 走出外牆 6 mm 後就看不到
ROUTE_BA = [(C1, 0), (-C1, 0), (-C1, WX[2]), (WX[1] - 6, WX[2])]
WANT_AB = {("pass", "F1:-10-00", "ab"): 1, ("pass", "F1:00-10", "ab"): 1, ("door", "EXIT_E", "out"): 1}
WANT_BA = {("pass", "F1:-10-00", "ba"): 1, ("pass", "F1:00-10", "ba"): 1, ("door", "EXIT_W", "out"): 1}
SW2 = PT.DOORS["STAIR_W2"]; SW1 = PT.DOORS["STAIR_W1"]
ROUTE_DOWN2 = [(C2, C2), (-C2, C2), (SW2[1] + 8 * SW2[3], SW2[2] + 8 * SW2[4])]   # 2F 北側走廊往西走進西北梯
ROUTE_DOWN1 = [(SW1[1] + 4 * SW1[3], SW1[2] + 4 * SW1[4]), (-C1, C1), (-C1, 0)]     # 1F 從西北梯口出來往南
WANT_DOWN = {("pass", "F2:01-11", "ba"): 1, ("pass", "F2:-11-01", "ba"): 1, ("door", "STAIR_W2", "out"): 1,
             ("door", "STAIR_W1", "inn"): 1, ("pass", "F1:-10--11", "ba"): 1}


class Fig:
    def __init__(self, route, lat, speed, start, floor=1, want=None, then=None, gap=0.0, stay=False):
        self.route, self.lat, self.speed, self.start, self.floor = route, lat, speed, start, floor
        self.want = want or {}; self.then = then; self.gap = gap; self.stay = stay
        self.s = 0.0; self.done = False

    def length(self):
        return sum(math.dist(self.route[i], self.route[i + 1]) for i in range(len(self.route) - 1))

    def pos(self):
        s = self.s
        for i in range(len(self.route) - 1):
            a, b = self.route[i], self.route[i + 1]; L = math.dist(a, b)
            if s <= L:
                ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
                return a[0] + ux * s - uy * self.lat, a[1] + uy * s + ux * self.lat
            s -= L
        return self.route[-1]


def fig_ab(lat, speed, start): return Fig(ROUTE_AB, lat, speed * FW, start, want=WANT_AB)
def fig_ba(lat, speed, start): return Fig(ROUTE_BA, -lat, speed * FW, start, want=WANT_BA)   # lat 一律是「往 +y 偏」（同 C++ 版的 y）


def fig_down(speed, start):
    f2 = Fig(ROUTE_DOWN2, 0, speed * FW, start, floor=2, want=WANT_DOWN)
    f2.then = Fig(ROUTE_DOWN1, 0, speed * FW, 0, floor=1); f2.gap = 3.0     # 樓梯上走 3 秒才出現在 1F
    return f2


def fig_stop_at_exit(speed, start):
    """走到東側出口門內 8 mm 停住不出去（不應計出口）"""
    r = ROUTE_AB[:-1] + [(EX[1] - 8, EX[2])]
    return Fig(r, 0, speed * FW, start, want={k: v for k, v in WANT_AB.items() if k[0] == "pass"}, stay=True)


# (名稱, 人偶, 漏偵測, 每幀誤判機率, 抖動(畫面寬比例), 手動拖動, 交界晃動)
# 人偶在走廊上的橫向位置（mm，往 +y 為正）照 C++ 版的 y 比例縮到 42 mm 寬的中央走廊
SCENARIOS = [
    ("單一人偶 A→B，等速", lambda: [fig_ab(0, 0.12, 0)], 0, 0, 0.005, False, False),
    ("單一人偶，手動拖動（停頓＋忽快忽慢）", lambda: [fig_ab(0, 0.12, 0)], 0.05, 0, 0.01, True, False),
    ("3 人同向，間隔 2 秒", lambda: [fig_ab(-12, 0.12, 0), fig_ab(0, 0.12, 2), fig_ab(12, 0.12, 4)], 0.1, 0, 0.01, True, False),
    ("雙向交錯（2 往 B、2 往 A）", lambda: [fig_ab(-14, 0.12, 0), fig_ba(-4, 0.12, 0.5), fig_ab(4, 0.12, 3), fig_ba(14, 0.12, 3.5)], 0.1, 0, 0.01, True, False),
    ("漏偵測 25%", lambda: [fig_ab(-6, 0.12, 0), fig_ba(6, 0.12, 1)], 0.25, 0, 0.01, True, False),
    ("有誤判框（每幀 30%）", lambda: [fig_ab(-6, 0.12, 0), fig_ab(6, 0.12, 3)], 0.1, 0.3, 0.01, True, False),
    ("交界前後晃動（不應計數）", lambda: [fig_ab(0, 0.12, 0)], 0.05, 0, 0.01, True, True),
    ("並排靠近同向（間距 0.13）", lambda: [fig_ab(-13, 0.12, 0), fig_ab(13, 0.12, 0.3)], 0.1, 0, 0.01, True, False),
    # 伺服器端新增的計數線
    ("停在出口門內（不應計出口）", lambda: [fig_stop_at_exit(0.12, 0)], 0.25, 0, 0.01, True, False),
    ("2F 走進西北梯、1F 梯口出來", lambda: [fig_down(0.12, 0)], 0.1, 0, 0.01, True, False),
]


def cams_seeing(fl, x, y):
    """看得到這個地板點的鏡頭 → [(cam, u, v)]（腳底投影在畫面內）"""
    out = []
    for cam in E.CAMS:
        p, R = E.cam_pose(fl, cam)
        q = R.T @ ([x, y, E.FLOOR_TOP + (fl - 1) * E.PITCH] - p)
        if q[2] >= 0:
            continue
        b = math.hypot(x - p[0], y - p[1])          # 實機量到：每台鏡頭的投影點往「離開自己」的方向偏約 10 mm
        bx, by = x + CAM_BIAS * (x - p[0]) / b, y + CAM_BIAS * (y - p[1]) / b
        u0, v0 = E.project(fl, cam, (x, y, E.FLOOR_TOP + (fl - 1) * E.PITCH))      # 看不看得到：用真正的位置
        u, v = E.project(fl, cam, (bx, by, E.FLOOR_TOP + (fl - 1) * E.PITCH))      # 框的位置：帶偏差
        if 4 < u0 < E.IMG_W - 4 and 30 < v0 < E.IMG_H - 4:
            out.append((cam, u, v))          # 偏差是投影換算的誤差：框可以稍微超出畫面座標
    return out


def random_corridor_point(fl=1):
    segs = E.segments(fl); seg = random.choice(segs)
    (ax, ay), (bx, by) = E.jpos(fl, seg[0]), E.jpos(fl, seg[1])
    t = random.random(); hw = E.seg_hw(fl, seg)
    L = math.hypot(bx - ax, by - ay); ux, uy = (bx - ax) / L, (by - ay) / L
    lat = (random.random() * 2 - 1) * hw * 0.8
    return ax + (bx - ax) * t - uy * lat, ay + (by - ay) * t + ux * lat


def run(sc, seed, multi, bias=None):
    name, mk, miss, fp, jitter, pauses, linger = sc
    random.seed(seed)
    figs = mk()
    for f in list(figs):
        if f.then:
            f.then.start = None
    tr = PT.PeopleTracker()
    if bias:
        tr.bias, tr.bias_n = dict(bias[0]), dict(bias[1])
    want = {}
    for f in figs:
        for k, v in f.want.items():
            want[k] = want.get(k, 0) + v
    now = 0.0
    active = list(figs)
    while now < 40.0:
        frame = (0.2 if multi else 0.125) + random.random() * 0.03
        now += frame
        pts = []                       # 單鏡頭：(floor, x, y, conf, cams)
        dets = {}                      # 8 鏡頭：{(floor, cam): [(cls, cx, cy, w, h, conf)]}
        visible = []
        for f in list(active):
            if f.done or f.start is None or now < f.start:
                continue
            sp = f.speed
            if pauses:
                ph = math.fmod(now - f.start, 3.0)
                if ph < 0.6: sp = 0
                elif ph > 2.4: sp *= 2.2
                sp *= 0.6 + 0.8 * random.random()
            f.s += sp * frame
            if f.s > f.length() and f.stay:
                f.s = f.length()
            elif f.s > f.length():
                f.done = True
                TRUTH.append((now - frame / 2, "door"))
                if f.then:
                    f.then.start = now + f.gap; active.append(f.then)
                continue
            x, y = f.pos(); visible.append((f.floor, x, y, 50 + random.randint(0, 44)))
            j = PT.junction_of(f.floor, x, y)            # 真正通過路口／走出門口的時間（量延遲用）
            if j and j != getattr(f, "tj", None):
                if getattr(f, "tj", None): TRUTH.append((now, "pass"))
                f.tj = j
        if linger:                      # 在西路口區邊緣來回，永遠到不了中央路口
            x = -C1 + 30 + 12 * math.sin(now / 0.7)
            visible.append((1, x, 6.0, 70))
        for fl, x, y, sc_ in visible:
            if not multi:
                if random.random() < miss: continue
                jx, jy = (random.random() - 0.5) * jitter * FW, (random.random() - 0.5) * jitter * FW
                pts.append((fl, x + jx, y + jy, sc_ / 100, "N"))
            else:
                for cam, u, v in cams_seeing(fl, x, y):
                    if random.random() < miss: continue
                    ju, jv = (random.random() - 0.5) * jitter * E.IMG_W, (random.random() - 0.5) * jitter * E.IMG_W
                    h = 38 / E.IMG_H; w = 40 / E.IMG_W
                    vb = min(v + jv, E.IMG_H - 1)
                    dets.setdefault((fl, cam), []).append((6, (u + ju) / E.IMG_W, vb / E.IMG_H - h / 2, w, h, (sc_ + random.randint(-5, 5)) / 100))
        if random.random() < fp:        # 一閃而過的誤判（只有一台鏡頭、一幀）
            x, y = random_corridor_point(1)
            if not multi:
                pts.append((1, x, y, (40 + random.randint(0, 29)) / 100, "N"))
            else:
                cs = cams_seeing(1, x, y)
                if cs:
                    cam, u, v = random.choice(cs)
                    dets.setdefault((1, cam), []).append((6, u / E.IMG_W, v / E.IMG_H - 0.05, 0.05, 0.1, (40 + random.randint(0, 29)) / 100))
        if multi:
            tr.update_dets(dets, now)
        else:
            tr.update(PT.merge(pts), now)
    tr.update([], now + 2); tr.update([], now + 4)    # 結束：剩下的目標刪除（走出去的出口才會算）
    got = {}
    for seg, c in tr.passes.items():
        for d in ("ab", "ba"):
            if c[d]: got[("pass", seg, d)] = c[d]
    for k, c in tr.doors.items():
        for d in ("out", "inn"):
            if c[d]: got[("door", k, d)] = c[d]
    run.last = tr
    return want, got


TRUTH = []


def latency(runs=50):
    """單一人偶手動拖動、8 台鏡頭：系統「計入」的時間 − 人偶真的走進下一個路口／走出門口的時間"""
    out = {"pass": [], "door": []}
    for r in range(runs):
        TRUTH.clear()
        run(SCENARIOS[1], 2000 + r, True)
        ev = run.last.log
        for kind, ek in (("pass", ("pass",)), ("door", ("exit", "stair_out"))):
            tt = [t for t, k in TRUTH if k == kind]; es = [e["tc"] for e in ev if e["kind"] in ek]
            for t, e in zip(tt, es):
                out[kind].append(e - t)
    res = {}
    for k, v in out.items():
        v.sort()
        res[k] = (len(v), v[len(v) // 2], v[int(len(v) * 0.9)], v[-1]) if v else None
    return res


def warm_bias():
    """開場暖機：一顆人偶走兩趟（同一個 seed），讓中控台學好每台鏡頭的偏差（現場是一直開著，偏差不會每次歸零）"""
    b = None
    for seed in (1, 2, 3):
        run(SCENARIOS[1], seed, True, b); b = (run.last.bias, run.last.bias_n)
    return b


def main(runs=200):
    lines = ["# 人流追蹤回歸測試（app/people_track.py）", "",
             f"`python fire_evac_v2/sim/people_track_test.py`，{time.strftime('%Y-%m-%d')}，每情境 {runs} 次（種子 1000～{999 + runs}）。",
             "情境同 `people_flow/test/sim_test.cpp`（C++ 版準確率 97–100%），單位換成地板 mm（畫面寬 ≈ 200 mm）。",
             "計數準確率 = 1 − Σ|算出 − 正確| ÷ 正確總數；計數線含走廊段（兩方向）、出口、樓梯。", ""]
    global CAM_BIAS
    total_fail = 0
    modes = [("單鏡頭（地板點，8 fps）", False, 0.0),
             ("8 台鏡頭全流程（投影＋合併，5 Hz）", True, 0.0),
             (f"8 台鏡頭＋每台鏡頭投影偏差 {STRESS_BIAS:.0f} mm（實機量到的程度；先暖機學偏差）", True, STRESS_BIAS)]
    for title, multi, cb in modes:
        CAM_BIAS = cb
        bias = warm_bias() if cb else None
        lines += [f"## {title}", "",
                  "| 情境 | 完全正確 | 計數準確率 | 多算 | 少算 |", "|---|---|---|---|---|"]
        if bias:
            lines[-2:-2] = [f"暖機後學到的偏差（mm）：{', '.join(f'{fl}{c} {v:.1f}' for (fl, c), v in sorted(bias[0].items()))}", ""]
        for sc in SCENARIOS:
            fail = err = wsum = over = under = 0
            for r in range(runs):
                want, got = run(sc, 1000 + r, multi, bias)
                keys = set(want) | set(got)
                e = sum(abs(got.get(k, 0) - want.get(k, 0)) for k in keys)
                over += sum(max(0, got.get(k, 0) - want.get(k, 0)) for k in keys)
                under += sum(max(0, want.get(k, 0) - got.get(k, 0)) for k in keys)
                err += e; wsum += sum(want.values()); fail += e > 0
            acc = 100 * (1 - err / max(1, wsum))
            row = f"| {sc[0]} | {runs - fail}/{runs} | {acc:.1f}% | {over} | {under} |"
            lines.append(row); print(("8cam+bias " if cb else "8cam " if multi else "1cam ") + row, flush=True)
            total_fail += fail
        lines.append("")
    CAM_BIAS = 0.0
    lat = latency()
    lines += ["## 延遲（模擬，單一人偶手動拖動、8 台鏡頭、50 次）", "",
              "系統「計入」的時間 − 人偶真的進入下一個路口區／走出門口的時間（不含板子推論與網路，實機另量）。", "",
              "| 計數線 | 次數 | 中位數 | 90% | 最大 |", "|---|---|---|---|---|"]
    for k, name in (("pass", "走廊（進入下一個路口）"), ("door", "出口（走出門口）")):
        if lat[k]:
            n, med, p90, mx = lat[k]
            lines.append(f"| {name} | {n} | {med:.2f} s | {p90:.2f} s | {mx:.2f} s |")
    lines.append("")
    open(os.path.join(HERE, "people_track_test_output.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    return total_fail


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 200)
