"""人偶人流追蹤與計數（伺服器端，地板 mm 座標）。

由 people_flow/hub_people_flow/PeopleFlow.h 改寫：配對、確認、保留、計數規則相同，單位從畫面正規化座標換成地板 mm，
輸入從「一台鏡頭的框」換成「8 台鏡頭的人偶框投影到地板後合併的點集」。

  1. 投影＋合併：人偶框（第 6 類）底邊中點 → evac.unproject 投影到地板；不同鏡頭、同層、相距 < MERGE_MM 的點視為
     同一顆人偶（信心加權平均），同一台鏡頭的兩個框永遠不合併（偵測器已經分開了）。
  2. 配對：前後幀用中心距離貪婪配對（點沒有 IoU）；漏偵測後重新出現時距離上限隨消失時間放寬（MAX_SPEED），
     但最多 MAX_GAP，小於兩個路口區之間的緩衝距離，一次配對不可能從一個路口跳到下一個路口。
  3. 確認：連續命中 CONFIRM_HITS 幀才算數 → 濾掉一閃而過的誤判。
  4. 保留：消失 KEEP_S 內回來沿用同一個 ID；還沒確認的目標消失 TENTATIVE_S 就刪。
  5. 計數線：
     - 走廊段：每個路口是一個區（半徑 JUNC_R），兩個路口之間的走廊中段是緩衝區；只有「最後在路口 a、之後到路口 b」
       才算走廊 a-b 往 b 方向一人（= C++ 版的 A→B）。在路口邊緣晃不會重複計數。
     - 出口、樓梯：在門口（DOOR_R 內）消失、PENDING_S 內沒有在門口再出現、而且最後 2 秒是往門口／門外移動，才算走出去（停在門口被漏偵測不算）；
       樓梯另外記「從樓梯口出現」的人數（樓梯進入）。
  6. 走廊人數：正式目標目前所在的走廊段（evac.locate，在兩段交界時沿用上一段），給 evac 的 W_CROWD 分流用。
"""
import math
import evac as E

PERSON = 6
MIN_CONF = 0.40          # = PeopleFlow minScore 40
MERGE_MM = 22.0          # 不同鏡頭看到同一顆人偶：投影誤差內合併（鏡頭偏差修正後）
MERGE_EXTRA = 12.0       # 這台鏡頭的偏差還沒學好（BIAS_LEARNED 次以內）時多放寬：2026-12-16 實機對面兩台相差可到 20～25 mm
BIAS_LEARNED = 60
MAX_JUMP = 24.0          # 連續幀中心點最多移動（PeopleFlow maxJump 0.12 × 約 200 mm 畫面寬）
MAX_SPEED = 120.0        # mm/s：漏偵測後重新出現時放寬距離（maxSpeed 0.6）
MAX_GAP = 44.0           # 但最多這麼遠（maxGap 0.22）；要小於路口區之間的緩衝距離（約 99 − 2×22 = 55 mm）
CONFIRM_HITS = 3
KEEP_S = 1.0
TENTATIVE_S = 0.3
MOVING_SPEED = 12.0      # mm/s 以上算移動中（movingSpeed 0.05）
VEL_ALPHA = 0.3
PRED = 1.0               # 配對時沿平滑速度往前預測（最多 0.5 秒）；C++ 版靠框的 IoU，點沒有形狀，雙向交錯時靠這個不換 ID
JUNC_R = 22.0            # 路口區半徑（走廊寬約 30～42 mm）
DOOR_R = 24.0            # 出口／樓梯門口範圍
DOOR_OUT_MM = 5.0        # 消失前 HIST_S 秒內往門外移動（或往門口靠近）至少這麼多才算走出去（停在門口被漏偵測不算）
HIST_S = 2.0
BIAS_RATE = 0.05         # 鏡頭偏差的學習速度（每次多鏡頭合併修正殘差的 5%）
BIAS_MAX = 30.0
PENDING_S = 1.5          # 在門口消失後這麼久沒在門口再出現，才算走出去（跨鏡頭位置跳動造成的短暫消失不算）
COMEBACK_MM = 15.0       # 而且是在消失的地方附近（太遠的是後面跟上來的另一顆人偶）
DOOR_LINE_MM = 4.0       # 離門口線（外牆）這麼近就消失 → 提早刪除
MIN_TRAVEL = 30.0        # 從出現到消失至少走了這麼遠（或到過路口區）才可能算出口／樓梯


def doors():
    """門口位置：出口在那段走廊外牆的中點；樓梯在路口往外角的方向（梯塔在西北、東南角外）。
    回傳 {name: (floor, x, y, ux, uy)}，(ux, uy) = 往門外的單位向量。"""
    out = {}
    for name, (a, b) in E.EXITS.items():
        fl = 1
        (ax, ay), (bx, by) = E.jpos(fl, a), E.jpos(fl, b)
        mx, my = (ax + bx) / 2, (ay + by) / 2
        hw = E.seg_hw(fl, (a, b))
        ux, uy = (1.0, 0.0) if a[1] != b[1] and a[0] > 0 else (-1.0, 0.0) if a[1] != b[1] else (0.0, 1.0 if a[1] > 0 else -1.0)
        out[name] = (fl, mx + ux * hw, my + uy * hw, ux, uy)
    for t, ij in E.STAIRS.items():
        for fl in E.FLOORS:
            x, y = E.jpos(fl, ij)
            hw = E.FLOORS[fl]["ring_hw"]
            ux, uy = ij[0] / math.sqrt(2), ij[1] / math.sqrt(2)
            out[f"STAIR_{t}{fl}"] = (fl, x + ux * hw, y + uy * hw, ux, uy)
    return out


DOORS = doors()


def project_people(dets_by_cam, min_conf=MIN_CONF):
    """{(floor, cam): [(cls, cx, cy, w, h, conf), ...]} → [(floor, x, y, conf, cam), ...]（人偶腳底的地板座標，落在走廊上的）"""
    pts = []
    for (fl, cam), dets in dets_by_cam.items():
        for d in dets:
            if len(d) < 6 or int(d[0]) != PERSON or d[5] < min_conf:
                continue
            _, cx, cy, w, h, conf = d[:6]
            q = E.unproject(fl, cam, cx * E.IMG_W, min(cy + h / 2, 0.99) * E.IMG_H, E.FLOOR_TOP)
            if q and E.locate(fl, *q):
                pts.append((fl, q[0], q[1], conf, cam))
    return pts


def merge(pts, merge_mm=None, extra=None):
    """多台鏡頭的點 → 一顆人偶一個點。由近到遠兩兩合併（同層、距離 < merge_mm、兩群沒有同一台鏡頭的點），
    位置取信心加權平均；同一台鏡頭的兩個框永遠不合併（偵測器已經分開了）。
    extra(floor, cam) → 這台鏡頭的偏差還沒學好時，合併距離多放寬幾 mm。"""
    merge_mm = MERGE_MM if merge_mm is None else merge_mm
    gs = [dict(floor=fl, x=x, y=y, w=conf, conf=conf, cams=[cam], mem=[(x, y, cam)]) for fl, x, y, conf, cam in pts]
    while True:
        best = None
        for i in range(len(gs)):
            for j in range(i + 1, len(gs)):
                a, b = gs[i], gs[j]
                if a["floor"] != b["floor"] or set(a["cams"]) & set(b["cams"]):
                    continue
                d = math.hypot(a["x"] - b["x"], a["y"] - b["y"])
                lim = merge_mm + (max(extra(a["floor"], c) for c in a["cams"] + b["cams"]) if extra else 0)
                if d < lim and (best is None or d < best[0]):
                    best = (d, i, j)
        if not best:
            break
        _, i, j = best
        a, b = gs[i], gs.pop(j); w = a["w"] + b["w"]
        a.update(x=(a["x"] * a["w"] + b["x"] * b["w"]) / w, y=(a["y"] * a["w"] + b["y"] * b["w"]) / w, w=w,
                 conf=max(a["conf"], b["conf"]), cams=a["cams"] + b["cams"], mem=a["mem"] + b["mem"])
    return [(g["floor"], g["x"], g["y"], g["conf"], g["cams"], g["mem"]) for g in gs]


def junction_of(fl, x, y):
    c = E.FLOORS[fl]["ringc"]
    i, j = round(x / c), round(y / c)
    if abs(i) <= 1 and abs(j) <= 1 and math.hypot(x - i * c, y - j * c) <= JUNC_R:
        return (i, j)
    return None


class Track:
    __slots__ = ("id", "floor", "x", "y", "vx", "vy", "hits", "confirmed", "last", "born", "junc", "seg",
                 "x0", "y0", "visited", "hist", "door0", "cams", "conf", "qualified")


class PeopleTracker:
    def __init__(self):
        self.reset()

    def reset(self):
        self.tracks = []
        self.next_id = 1
        self.pending = []           # 在門口消失、等著確定是不是走出去的 (track, door, 確定時間)
        self.passes = {}
        if not hasattr(self, "bias"):
            self.bias = {}          # (floor, cam) -> mm；重設計數不清掉（是鏡頭的性質）
            self.bias_n = {}        # 學了幾次            # seg_name -> {"ab": n, "ba": n}；ab = 往 seg[1]（路口 b）
        self.doors = {k: dict(out=0, inn=0) for k in DOORS}
        self.log = []               # 最近的事件（給驗證報告比對延遲用）
        self.t_reset = None
        self.last_update = None

    # ---- 主流程：每次中控台重算時呼叫一次 ----
    def update_dets(self, dets_by_cam, now):
        pts = [(fl,) + self._unbias(fl, cam, x, y) + (conf, cam) for fl, x, y, conf, cam in project_people(dets_by_cam)]
        groups = merge(pts, extra=lambda fl, cam: 0.0 if self.bias_n.get((fl, cam), 0) >= BIAS_LEARNED else MERGE_EXTRA)
        self._learn_bias(groups)
        return self.update(groups, now)

    # ---- 每台鏡頭的投影偏差（2026-12-16 實機：同一顆跳棋，對面兩台鏡頭的投影相差 20～25 mm）----
    # 模型：每台鏡頭的投影點沿「鏡頭 → 點」方向多推了 bias mm（鏡頭高度／傾角的誤差主要造成這個方向的偏移）。
    # 同一群裡有兩台以上鏡頭時，看每台的點比群中心遠了多少，慢慢修正；修正後再合併，群心就不會因為哪台漏偵測而跳。
    def _cam_xy(self, fl, cam):
        p, _ = E.cam_pose(fl, cam)
        return p[0], p[1]

    def _unbias(self, fl, cam, x, y):
        b = self.bias.get((fl, cam), 0.0)
        cx, cy = self._cam_xy(fl, cam); d = math.hypot(x - cx, y - cy)
        return (x - b * (x - cx) / d, y - b * (y - cy) / d) if d > 1 else (x, y)

    def _learn_bias(self, groups):
        for g in groups:
            if len(g) < 6 or len(g[5]) < 2:
                continue
            fl, gx, gy = g[0], g[1], g[2]
            for x, y, cam in g[5]:
                cx, cy = self._cam_xy(fl, cam); d = math.hypot(x - cx, y - cy)
                r = ((x - gx) * (x - cx) + (y - gy) * (y - cy)) / d      # 比群中心離鏡頭遠了多少
                k = (fl, cam)
                self.bias[k] = max(-BIAS_MAX, min(BIAS_MAX, self.bias.get(k, 0.0) + BIAS_RATE * r))
                self.bias_n[k] = self.bias_n.get(k, 0) + 1

    def update(self, points, now):
        """points: [(floor, x, y, conf, cams), ...]（已合併的點），now: 秒"""
        if self.t_reset is None:
            self.t_reset = now
        self.last_update = now
        used_p, used_t = set(), set()
        while True:                                   # 貪婪配對：每次挑分數最高的（目標, 點）
            best, bt, bp = 0.0, None, None
            for ti, t in enumerate(self.tracks):
                if ti in used_t:
                    continue
                for pi, p in enumerate(points):
                    if pi in used_p or p[0] != t.floor:
                        continue
                    s = self._score(t, p, now)
                    if s > best:
                        best, bt, bp = s, ti, pi
            if bt is None:
                break
            used_t.add(bt); used_p.add(bp)
            self._apply(self.tracks[bt], points[bp], now)
        for pi, p in enumerate(points):               # 沒配到的點 → 新目標
            if pi in used_p:
                continue
            back = self._comeback(p)
            if back:                                  # 剛在門口消失的目標又出現了：不是走出去，沿用原來的目標
                self._apply(back, p, now); self.tracks.append(back); used_t.add(len(self.tracks) - 1)
                continue
            t = Track()
            t.id = self.next_id; self.next_id += 1
            t.floor, t.x, t.y = p[0], p[1], p[2]
            t.vx = t.vy = 0.0; t.hits = 1; t.confirmed = CONFIRM_HITS <= 1
            t.last = t.born = now; t.x0, t.y0 = t.x, t.y
            t.junc = junction_of(t.floor, t.x, t.y); t.visited = t.junc is not None
            seg = E.locate(t.floor, t.x, t.y); t.seg = E.seg_name(t.floor, seg) if seg else None
            t.hist = [(now, t.x, t.y)]; t.door0 = self._door_at(t); t.qualified = None; t.cams = list(p[4]); t.conf = p[3]
            self.tracks.append(t); used_t.add(len(self.tracks) - 1)
        keep = []
        for ti, t in enumerate(self.tracks):          # 太久沒看到的刪除；沒配到的速度慢慢歸零
            if ti in used_t:
                keep.append(t); continue
            gone = now - t.last
            if gone > (KEEP_S if t.confirmed and not self._at_door_line(t) else TENTATIVE_S):
                self._leave(t, now)
            else:
                t.vx *= 0.8; t.vy *= 0.8; keep.append(t)
        self.tracks = keep
        for item in [x for x in self.pending if now >= x[2]]:   # 門口消失超過 PENDING_S 沒回來 → 確定走出去
            t, door, _ = item
            self.pending.remove(item)
            self.doors[door]["out"] += 1
            self._event(t.last, "exit" if door.startswith("EXIT") else "stair_out", door, t, tc=now)

    def _comeback(self, p):
        for item in self.pending:
            t, door, _ = item
            fl, dx, dy, ux, uy = DOORS[door]
            if p[0] == fl and math.hypot(p[1] - t.x, p[2] - t.y) <= COMEBACK_MM and math.hypot(p[1] - dx, p[2] - dy) <= DOOR_R + 10:
                self.pending.remove(item)
                return t
        return None

    def _score(self, t, p, now):
        dt = min(now - t.last, 0.5)
        d = math.hypot(p[1] - t.x - PRED * t.vx * dt, p[2] - t.y - PRED * t.vy * dt)
        lim = min(MAX_GAP, max(MAX_JUMP, MAX_SPEED * (now - t.last)))
        if d > lim:
            return 0.0
        return 1.0 - d / lim + 0.001

    def _apply(self, t, p, now):
        x, y = p[1], p[2]
        dt = now - t.last
        if dt > 1e-3:
            t.vx = VEL_ALPHA * (x - t.x) / dt + (1 - VEL_ALPHA) * t.vx
            t.vy = VEL_ALPHA * (y - t.y) / dt + (1 - VEL_ALPHA) * t.vy
        t.x, t.y, t.last, t.cams, t.conf = x, y, now, list(p[4]), p[3]
        t.hist.append((now, x, y))
        while len(t.hist) > 2 and now - t.hist[0][0] > HIST_S:
            t.hist.pop(0)
        t.hits += 1
        if not t.confirmed and t.hits >= CONFIRM_HITS:
            t.confirmed = True
            if t.door0 and t.door0.startswith("STAIR"):   # 從樓梯口出現（下樓／上樓進到這層）
                self.doors[t.door0]["inn"] += 1; self._event(now, "stair_in", t.door0, t)
        seg = E.locate(t.floor, x, y)
        if seg:
            n = E.seg_name(t.floor, seg)
            if n != t.seg and not self._still_on(t, x, y):
                t.seg = n
        j = junction_of(t.floor, x, y)
        if j is None:
            return                                    # 在走廊中段（緩衝區）：不改變
        t.visited = True
        if t.confirmed and t.junc is not None and j != t.junc and abs(j[0] - t.junc[0]) + abs(j[1] - t.junc[1]) == 1:
            a, b = sorted([t.junc, j])                # evac.segments 的順序：a < b
            name = E.seg_name(t.floor, (a, b))
            c = self.passes.setdefault(name, dict(ab=0, ba=0))
            c["ab" if j == b else "ba"] += 1
            self._event(now, "pass", name + ("→b" if j == b else "→a"), t)
        t.junc = j

    def _still_on(self, t, x, y):
        """還在上一段走廊的寬度內（路口交界時不來回跳段）"""
        if not t.seg:
            return False
        fl = t.floor
        for seg in E.segments(fl):
            if E.seg_name(fl, seg) == t.seg:
                (ax, ay), (bx, by) = E.jpos(fl, seg[0]), E.jpos(fl, seg[1])
                vx, vy = bx - ax, by - ay; L2 = vx * vx + vy * vy
                u = max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / L2))
                return math.hypot(x - (ax + u * vx), y - (ay + u * vy)) <= E.seg_hw(fl, seg) + 4
        return False

    def _door_at(self, t):
        for k, (fl, dx, dy, ux, uy) in DOORS.items():
            if fl == t.floor and math.hypot(t.x - dx, t.y - dy) <= DOOR_R:
                return k
        return None

    def _at_door_line(self, t):
        """已經走到門口線上（= C++ 版在畫面邊緣消失）：視為走出去，提早刪除，免得這個目標去搶後面跟上來的人偶"""
        door = self._door_at(t)
        if not door:
            return False
        fl, dx, dy, ux, uy = DOORS[door]
        return (t.x - dx) * ux + (t.y - dy) * uy >= -DOOR_LINE_MM

    def _leave(self, t, now):
        """目標被刪除：在門口、往門外走、而且是從別處走過來的 → 算走出去"""
        if not t.confirmed:
            return
        door = self._door_at(t)
        if not door:
            return
        fl, dx, dy, ux, uy = DOORS[door]
        h0 = t.hist[0]
        outward = max((t.x - h0[1]) * ux + (t.y - h0[2]) * uy,                       # 往門外移動，或
                      math.hypot(h0[1] - dx, h0[2] - dy) - math.hypot(t.x - dx, t.y - dy))   # 往門口靠近
        travel = math.hypot(t.x - t.x0, t.y - t.y0)
        if t.qualified == door or (outward >= DOOR_OUT_MM and (travel >= MIN_TRAVEL or (t.visited and t.door0 != door))):
            t.qualified = door                                    # 在門口晃一下又消失：已經符合過走出去的條件，照算
            self.pending.append((t, door, t.last + PENDING_S))   # 先記下，PENDING_S 內在門口又出現就取消

    def _event(self, now, kind, where, t, tc=None):
        """t = 事件發生（最後看到）的時間，tc = 中控台確定計入的時間（出口要等 PENDING_S）"""
        self.log.append(dict(t=round(now, 2), tc=round(now if tc is None else tc, 2), kind=kind, where=where, id=t.id))
        del self.log[:-200]

    # ---- 查詢 ----
    def active(self):
        return [t for t in self.tracks if t.confirmed]

    def crowd(self):
        """{seg_name: 目前在這段走廊上的正式目標數}"""
        out = {}
        for t in self.active():
            if t.seg:
                out[t.seg] = out.get(t.seg, 0) + 1
        return out

    def apply_crowd(self, state):
        """寫進 evac state 的 crowd（取代每幀直接算人數的 evac.crowd_count）"""
        c = self.crowd()
        for k, s in state.items():
            s["crowd"] = c.get(k, 0)
        return state

    def summary(self, now=None):
        exits = {k: v["out"] for k, v in self.doors.items() if k.startswith("EXIT")}
        stairs = {k[6:]: dict(out=v["out"], inn=v["inn"]) for k, v in self.doors.items() if k.startswith("STAIR")}
        return dict(
            crowd=self.crowd(), passes=self.passes, exits=exits, exit_total=sum(exits.values()), stairs=stairs,
            tracks=[dict(id=t.id, floor=t.floor, x=round(t.x, 1), y=round(t.y, 1), seg=t.seg, cams=t.cams,
                         moving=math.hypot(t.vx, t.vy) > MOVING_SPEED) for t in self.active()],
            since=self.t_reset, events=self.log[-20:],
            cam_bias={f"{fl}{c}": round(float(v), 1) for (fl, c), v in sorted(self.bias.items())})
