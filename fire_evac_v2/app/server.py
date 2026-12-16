"""Evacuation guidance server — runs on the demo laptop.

Boards -> POST /api/dev/{mac}/detections   one sketch for all boards; the console maps MAC -> position (devices.json)
       -> POST /api/dev/{mac}/frame        JPEG snapshot, only when the server asks (preview / cover-the-lens wizard)
HUBs   -> POST /api/hub/{hub}/detections   (legacy, fixed position in the sketch) YOLO boxes from the on-board NPU
       -> POST /api/hub/{hub}/frame        a JPEG snapshot (for the live-view button)
       <- GET  /api/hub/{hub}/leds         directions for the 2-3 LEDs this HUB drives (legacy)
Any    <- GET  /api/junctions[?floor=2]    one direction per junction, [{"id":"J(-1,1)","dir":"N"}, ...] (2F ids "J2(i,j)")
(old)   <- GET  /api/junctions?node=..&seq=N   same reply + heartbeat; was for H5-H7 (dropped 2026-11-18), kept for compatibility
Any    <- GET  /api/displays               display-only nodes H5 H6 H7: online, age, loss, ip, fw (also "displays" in the state)
Every detections reply carries both "junctions" (new, for the ceiling OLEDs) and "leds" (old, kept for compatibility).
Phones <-> WS /ws                          state broadcast, position / role updates, developer commands

python server.py                      live mode (HUBs on the same Wi-Fi hotspot)
python server.py --sim seq.json DIR   replay the simulated world (camera images in DIR/stepK/F1_N.jpg ...)
"""
import argparse, asyncio, json, math, os, re, sys, time, copy, zlib
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import HTMLResponse, Response, JSONResponse
import uvicorn

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "sim"))
import evac as E, states as ST
import dataset as DS                    # 錄製＋標記（實拍訓練資料），網頁 /label
import stats as STAT                    # 條件辨識統計（鏡頭牆上方，光線 L1–L8 × 情境），captures/stats/
import people_track as PT               # 人偶人流追蹤（8 台鏡頭投影到地板 → 跨幀追蹤 → 走廊人數、出口／樓梯計數）

HERE = os.path.dirname(os.path.abspath(__file__))
# legacy: which junction LEDs each camera HUB drives (9 per floor, 2-3 per HUB); only used for the old "leds" field.
# The "junctions" field lists the 9 junctions of the board's own floor; each board picks its own 2-3 from OLED_MAP (hub_node.ino).
HUB_LEDS = {"N": [(0, 1), (-1, 1)], "W": [(-1, 0), (-1, -1)], "S": [(0, -1), (1, -1)], "E": [(1, 0), (1, 1), (0, 0)]}

app = FastAPI()
S = dict(dets={}, hubs={}, displays={}, frames={}, clients={}, people={}, edits={}, cams_off=set(), stairs={"W": True, "E": True},
         sim=None, step=0, note="即時模式", t0=time.time(), state=None, prev=None)
COV = None
SLOTS = [f"{fl}{c}" for fl in (1, 2) for c in ("N", "W", "S", "E")]
DEV_FILE = os.path.join(HERE, "devices.json")
# devices: mac -> {name, slot, isp, last, fps, fw, ip, lum, blink_until, snap_until}
DEV = {}
# per-board camera (ISP) tuning, FW 2.9+ (2026-11-26): optional "isp" in devices.json, sent back in every detections
# reply with "ispv" = a checksum of it; the board re-applies only when ispv changes. Keys and ranges = what the SDK's
# CameraSetting accepts (Multimedia/examples/ISPControl): awb 0 manual / 1 auto; red, blue = white-balance gains
# 256..2047 (only with awb 0); sat, con 0..100; bri -64..64; gray 0/1. No key = the SDK default. There is no settable
# colour temperature in this SDK (only getWBTemp), so manual white balance is red/blue gains.
ISP_KEYS = {"awb": (0, 1), "red": (256, 2047), "blue": (256, 2047), "sat": (0, 100), "con": (0, 100), "bri": (-64, 64), "gray": (0, 1)}


def isp_clean(v):
    """dict (or "sat=30 red=400" text) -> {key: int} with known keys only, clamped to the SDK ranges"""
    if isinstance(v, str):
        v = dict(re.findall(r"([a-z]+)\s*[=:]\s*(-?\d+)", v.lower()))
    out = {}
    for k, (lo, hi) in ISP_KEYS.items():
        if isinstance(v, dict) and v.get(k) not in (None, ""):
            try:
                out[k] = max(lo, min(hi, int(v[k])))
            except (TypeError, ValueError):
                pass
    if ("red" in out or "blue" in out) and "awb" not in out:
        out["awb"] = 0                          # gains only take effect with manual white balance
    return out


def isp_version(isp):
    """0 = nothing to apply; otherwise a 1..65535 checksum, so hand edits of devices.json are picked up too"""
    return (zlib.crc32(json.dumps(isp, sort_keys=True).encode()) % 65535) + 1 if isp else 0


try:
    for mac, d in json.load(open(DEV_FILE, encoding="utf-8")).items():
        DEV[mac] = dict(name=d.get("name", mac[-4:]), slot=d.get("slot"), isp=isp_clean(d.get("isp") or {}), last=0, fps=0, fw="", ip="", lum=None)
except Exception:
    pass
# ---------- hotspot list (FW 2.20, 2026-12-02) ----------
# FW 2.23 (user 2026-12-02: "以 6267 為基準，可以試其他熱點，失敗也一定要能連回 6267"): entry 1 is HOME (secrets.h WIFI_SSID,
# compiled into the boards). "試連" sends wgo+1 and "wtry" = entry 1..3: a board leaves home for it and must reach this
# server over it within 90 s, else it goes back home and reports why ("wres": ok / nossid / badpass / noserver / lost,
# "wressid"). Away from home 60 s without a reply -> home. A reboot always starts at home. FW 2.20-2.22 boards ignore
# "wtry": a new wgo just sends them home (entry 1), so they can never be stranded by this either.
# Up to 3 hotspots, kept in app/hotspots.json (NOT in git: .git/info/exclude; it holds the passwords). The boards get the
# list in the detections reply: "wifiv" = checksum of the list as sent, "wifi" = [["ssid","pass","host"],...] only while a
# board reports another wifiv (so passwords go out once per change), "wgo" = switch counter. The list goes out in table
# order (home first); a board saves it to flash. host = the laptop's address on that
# hotspot ("" = the gateway = the laptop itself when it hosts the hotspot, e.g. the Windows hotspot 192.168.137.1).
# Passwords never go into the state broadcast, the log or git: the console only sees has_pass.
HOT_FILE = os.path.join(HERE, "hotspots.json")
SECRETS_H = os.path.join(HERE, "..", "firmware", "hub_node", "secrets.h")
HOT_MAX = 3
HOT = dict(list=[], use=0, go=0)
HOME = None              # FW 2.23: the compiled home SSID (secrets.h WIFI_SSID); entry 1 must be this one
_IPV4 = re.compile(r"^(25[0-5]|2[0-4]\d|1?\d?\d)(\.(25[0-5]|2[0-4]\d|1?\d?\d)){3}$")


def hot_seed():
    """first run: the list the boards were compiled with (secrets.h on this laptop), entry 1 in use"""
    try:
        t = open(SECRETS_H, encoding="utf-8").read()
        g = lambda k: (re.search(r'#define\s+' + k + r'\s+"([^"]*)"', t) or [None, ""])[1]
        global HOME
        HOME = g("WIFI_SSID") or None
        out = [dict(ssid=g("WIFI_SSID"), pass_=g("WIFI_PASS"), host=g("EVAC_SERVER_IP"))] if g("WIFI_SSID") else []
        for n in ("2", "3"):                       # FW 2.20 optional entries 2 and 3
            if out and g("WIFI_SSID" + n):
                out.append(dict(ssid=g("WIFI_SSID" + n), pass_=g("WIFI_PASS" + n), host=g("WIFI_HOST" + n)))
        return out
    except Exception:
        pass
    return []


def hot_load():
    seed = hot_seed()                           # also sets HOME
    try:
        h = json.load(open(HOT_FILE, encoding="utf-8"))
        HOT.update(list=[dict(ssid=e["ssid"], pass_=e.get("pass", ""), host=e.get("host", "")) for e in h.get("list", [])][:HOT_MAX],
                   use=int(h.get("use", 0)), go=int(h.get("go", 0)))
    except FileNotFoundError:
        HOT["list"] = seed
        if HOT["list"]:
            hot_save()
    except Exception as e:
        print("hotspots.json unreadable:", type(e).__name__)
    if not 0 <= HOT["use"] < len(HOT["list"]):
        HOT["use"] = 0


def hot_save():
    json.dump(dict(list=[dict(ssid=e["ssid"], **{"pass": e["pass_"]}, host=e["host"]) for e in HOT["list"]], use=HOT["use"], go=HOT["go"]),
              open(HOT_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def hot_sent():
    """the list as the boards get it, in table order (FW 2.23: entry 1 = home; the try target goes in "wtry")"""
    return [[e["ssid"], e["pass_"], e["host"]] for e in HOT["list"]]


def hot_version():
    s = hot_sent()
    return (zlib.crc32(json.dumps(s, ensure_ascii=False).encode()) % 65535) + 1 if s else 0


def hot_check(ssid, pw, host):
    """error text or None. The board parses the reply without JSON escapes: no " or \\ anywhere."""
    if not ssid or len(ssid.encode()) > 32:
        return "SSID 要 1–32 bytes"
    if any(c in s for s in (ssid, pw, host) for c in '"\\'):
        return "SSID／密碼不能有 \" 或 \\"
    if pw and not 8 <= len(pw.encode()) <= 63:
        return f"「{ssid}」的密碼要 8–63 字元（WPA2）"
    if host and not _IPV4.match(host):
        return f"「{ssid}」的伺服器位址要是 IPv4（例 172.20.10.2），或留空＝閘道"
    return None


def hot_boards():
    """FW 2.20+ boards online now, and how many already have the current list"""
    now, ver = time.time(), hot_version()
    on = [d for d in DEV.values() if now - d["last"] < 5 and d.get("wifiv") is not None]
    return on, sum(1 for d in on if d.get("wifiv") == ver)


_LAPTOP_IPS = {"t": 0, "ips": []}


def laptop_ips():
    """this laptop's IPv4 addresses (to fill in "server address" for a phone hotspot), cached 10 s"""
    if time.time() - _LAPTOP_IPS["t"] > 10:
        import socket
        try:
            ips = sorted({a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)} - {"127.0.0.1"})
        except Exception:
            ips = []
        _LAPTOP_IPS.update(t=time.time(), ips=ips)
    return _LAPTOP_IPS["ips"]


def hot_state():
    on, ok = hot_boards()
    old = sum(1 for d in DEV.values() if time.time() - d["last"] < 5 and d.get("wifiv") is None)
    return dict(list=[dict(ssid=e["ssid"], host=e["host"], has_pass=bool(e["pass_"])) for e in HOT["list"]], use=HOT["use"],
                ver=hot_version(), go=HOT["go"], online=len(on), updated=ok, old_fw=old, laptop_ips=laptop_ips(), home=HOME)


def hot_reply(d):
    """detections-reply fields for a FW 2.20+ board (older boards get nothing new)"""
    if d.get("wifiv") is None or not HOT["list"]:
        return {}
    ver = hot_version()
    out = {"wifiv": ver, "wgo": HOT["go"], "wtry": HOT["use"] + 1}   # FW 2.23: wtry = entry to try on a new wgo
    if d["wifiv"] != ver:
        out["wifi"] = hot_sent()
    return out


def hot_set(rows):
    """console "儲存清單": rows = [{ssid, pass ("" = keep the saved one), host}], at most 3, blank SSIDs dropped.
    The hotspot in use stays in use (by SSID) and boards are NOT told to switch."""
    old = {e["ssid"]: e["pass_"] for e in HOT["list"]}
    cur = HOT["list"][HOT["use"]]["ssid"] if HOT["list"] else None
    new = []
    for r in (rows or [])[:HOT_MAX]:
        ssid, pw, host = (r.get("ssid") or "").strip(), r.get("pass") or "", (r.get("host") or "").strip()
        if not ssid:
            continue
        pw = pw or old.get(ssid, "")
        err = hot_check(ssid, pw, host)
        if err:
            return err
        if not pw:
            return f"「{ssid}」還沒有密碼"
        if any(e["ssid"] == ssid for e in new):
            return f"「{ssid}」重複了"
        new.append(dict(ssid=ssid, pass_=pw, host=host))
    if not new:
        return "至少要留一組熱點"
    if HOME and new[0]["ssid"] != HOME:
        return f"第 1 組必須是 {HOME}（板子內建的家，連不上別組時一定回這組）"
    HOT["list"] = new
    HOT["use"] = next((i for i, e in enumerate(new) if e["ssid"] == cur), 0)
    hot_save()
    return None


def hot_switch(i, force=False):
    """console "試連這組" (FW 2.23): only once every online FW 2.20+ board has the current list (so each knows the target's
    password). Then wgo counts up and "wtry" points at entry i; i = 0 sends every board home."""
    if not 0 <= i < len(HOT["list"]):
        return "沒有這一組"
    on, ok = hot_boards()
    if not force and ok < len(on):
        return f"還有 {len(on) - ok} 台在線板子沒拿到最新清單，等全部 ✓ 再切（或勾「強制」）"
    HOT["use"] = i; HOT["go"] += 1
    hot_save()
    return None


hot_load()
WIZ = None   # cover-the-lens wizard: {"slots":[...], "i":0, "base":{mac:lum}, "hits":{mac:n}}


def dev_save():
    json.dump({m: dict(name=d["name"], slot=d["slot"], **({"isp": d["isp"]} if d.get("isp") else {})) for m, d in DEV.items()},
              open(DEV_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def dev_assign(mac, slot):
    """put board `mac` on `slot` (None = unassign); a board already on that slot is freed"""
    for m, d in DEV.items():
        if slot and d["slot"] == slot and m != mac:
            d["slot"] = None
    if mac in DEV:
        old = DEV[mac]["slot"]
        DEV[mac]["slot"] = slot
        if old and old != slot:
            S["dets"].pop((int(old[0]), old[1]), None); S["hubs"].pop(old, None)
    dev_save()


CAM_STALE_S = 10   # FW 2.22: previews asked for, but no new picture this long -> 「鏡頭停」


def cam_stopped(d, now):
    """FW 2.22: the camera of an online board looks stopped: it reports nn=0 (no NN result for 5 s; FW 2.19+, not in
    the first 15 s after boot), says "dead"/"retry" itself, or previews have been asked for over 10 s and none came."""
    if now - d["last"] >= 5:
        return False
    if d.get("cam") in ("dead", "retry"):
        return True
    if d.get("nn") == 0 and (d.get("up") or 0) > 15:
        return True
    asked = now - d.get("snap_last", 0) < 5 and now - d.get("snap_from", now) > CAM_STALE_S
    return asked and now - max(d.get("frame_t", 0), d.get("snap_from", 0)) > CAM_STALE_S


def dev_list():
    now = time.time()
    # dets: this board's latest boxes [cls, cx, cy, w, h, conf] (normalised), also for unassigned boards -> camera wall overlay
    return [dict(mac=m, name=d["name"], slot=d["slot"], online=now - d["last"] < 5, age=round(now - d["last"], 1) if d["last"] else None,
                 fps=d["fps"], fw=d["fw"], ip=d["ip"], lum=None if d["lum"] is None else round(d["lum"]), blink=d.get("blink_until", 0) > now,
                 dets=d.get("dets", []) if now - d["last"] < 5 else [], frame=bool(d.get("frame")),
                 rssi=d.get("rssi"), up=d.get("up"), boots=d.get("boots", 0), isp=d.get("isp") or {},
                 ssid=d.get("ssid"), wl=d.get("wl"), wres=d.get("wres"), wressid=d.get("wressid"), wifi_ok=None if d.get("wifiv") is None else d.get("wifiv") == hot_version(),
                 nn=d.get("nn"), cam=d.get("cam"), camr=d.get("camr"), cam_stop=cam_stopped(d, now),
                 ol=d.get("ol") if now - d["last"] < 5 else None)   # FW 2.24: per-OLED "1"/"0"
            for m, d in sorted(DEV.items(), key=lambda kv: (kv[1]["slot"] or "9", kv[0]))]


def wiz_state():
    if not WIZ:
        return None
    return dict(slots=WIZ["slots"], i=WIZ["i"], slot=WIZ["slots"][WIZ["i"]] if WIZ["i"] < len(WIZ["slots"]) else None, msg=WIZ.get("msg", ""))


def wiz_begin_step():
    WIZ["base"] = {m: d["lum"] for m, d in DEV.items() if d["lum"] is not None and time.time() - d["last"] < 5}
    WIZ["hits"] = {}


def wiz_check(mac):
    """called on every snapshot while the wizard runs: the board whose image goes dark is the one being covered"""
    if not WIZ or WIZ["i"] >= len(WIZ["slots"]) or mac in WIZ.setdefault("done", set()):
        return
    base, lum = WIZ["base"].get(mac), DEV[mac]["lum"]
    if base is None:
        WIZ["base"][mac] = lum; return
    if base > 25 and lum < base * 0.45:
        WIZ["hits"][mac] = WIZ["hits"].get(mac, 0) + 1
    else:
        WIZ["hits"][mac] = 0
    if WIZ["hits"][mac] >= 2:
        slot = WIZ["slots"][WIZ["i"]]
        dev_assign(mac, slot); WIZ["done"].add(mac)
        WIZ["msg"] = f"{DEV[mac]['name']} → {slot}"
        WIZ["i"] += 1
        WIZ["cool"] = time.time() + 2.5        # give the user time to uncover before the next step
        WIZ["base"] = {}


# Direction hysteresis (2026-12-01): with two near-equal routes (to the W and E stairs) the shortest path flips with every
# small change in the detections, and J(1,-1) / J2(1,1) / J2(0,0) switched N<->W about once a second. Now a junction keeps
# the direction it shows unless
#   - the new one has been the best for HYST_HOLD_S without a break, and keeping the old costs more than HYST_TIE x best, or
#   - safety: the old way is gone (blocked / no route / X) or costs more than HYST_URGENT x best -> switch at once.
# dirtest (junc()) overrides afterwards, so it is not delayed.
HYST_HOLD_S = 2.5
HYST_TIE = 1.05        # keeping the old way costs at most 5 % more: not worth a change
HYST_URGENT = 1.25     # keeping the old way costs 25 % more (smoke, fire, a blocked corridor): switch now
HYST = {}              # node -> {"shown": (dir, via), "cand": dir or None, "since": t}


def hop_dir(n, v):
    """direction shown at junction n when the next hop is v (same rules as evac.plan)"""
    fl, i, j = n
    if isinstance(v, str):
        a, b = E.EXITS[v]
        return E.direction((i, j), b if (i, j) == a else a)
    if v[0] != fl:
        return "DOWN" if v[0] < fl else "UP"
    return E.direction((i, j), v[1:])


def steady_dirs(leds, dist, G):
    now, inf, out = time.time(), float("inf"), {}
    step = {}                           # step[n][v] = cost of walking n -> v (G edge u->v is walked v->u)
    for u, es in G.items():
        for v, w in es:
            step.setdefault(v, {})[u] = min(w, step.get(v, {}).get(u, inf))
    for n, (d, via) in leds.items():
        h = HYST.get(n)
        if h is None or h["shown"][0] == d or d == "X" or h["shown"][0] == "X":
            HYST[n] = dict(shown=(d, via), cand=None, since=now); out[n] = (d, via); continue
        old, best = h["shown"][0], dist.get(n, inf)
        keep, keep_via = inf, None
        for v, w in step.get(n, {}).items():
            if hop_dir(n, v) == old and w + dist.get(v, inf) < keep:
                keep, keep_via = w + dist.get(v, inf), v
        if keep == inf or keep > best * HYST_URGENT:          # old way blocked or clearly worse: no delay
            HYST[n] = dict(shown=(d, via), cand=None, since=now); out[n] = (d, via); continue
        if h["cand"] != d:
            h.update(cand=d, since=now)
        if keep > best * HYST_TIE and now - h["since"] >= HYST_HOLD_S:
            HYST[n] = dict(shown=(d, via), cand=None, since=now); out[n] = (d, via); continue
        h["shown"] = (old, keep_via); out[n] = (old, keep_via)
    return out


def compute():
    global COV
    if COV is None:
        import run_steps
        COV = run_steps.coverage()
    online = {(fl, c) for fl in E.FLOORS for c in E.CAMS if f"{fl}{c}" not in S["cams_off"] and (S["sim"] or f"{fl}{c}" in S["hubs"])}
    st = E.fuse({k: v for k, v in S["dets"].items() if k in online})
    if S["prev"]:
        for k, s in st.items():
            if not (COV.get(k, set()) & online):
                for f in ("rate", "gate", "smoke", "items"):
                    s[f] = copy.deepcopy(S["prev"][k][f])
                s["unknown"] = True
    S["prev"] = copy.deepcopy(st)
    for k, tool in S["edits"].items():
        s = st.get(k)
        if not s:
            continue
        if tool == "clear": s.update(rate=0.0, gate=False, smoke=0.0, items=[])
        if tool == "obs": s["rate"] = max(s["rate"], 0.5); s["items"].append(("manual", 0.5))
        if tool == "gate": s.update(gate=True, rate=1.0); s["items"].append(("gate", 1.0))
        if tool == "smoke": s["smoke"] = max(s["smoke"], 0.7)
    flow_update()
    campeople = cam_people()
    E.crowd_count(st, [(p["floor"], p["x"], p["y"]) for p in S["people"].values()])   # 人流分流：手機／模擬人員
    for k, n in PTR.crowd().items():                # ＋鏡頭追蹤到的人偶（people_track，取代每幀直接數人）
        if k in st:
            st[k]["crowd"] += n
    stairs = tuple(k for k, v in S["stairs"].items() if v)
    fire = S.get("fire_manual") or ST.fire_estimate(st)     # 2026-12-04: a fire point set on the console map wins
    leds, dist = E.plan(st, stairs_open=stairs, fire=fire)
    if not S["sim"]:                    # live boards only: scripted demo steps stay exact
        leds = steady_dirs(leds, dist, E.build_graph(st, stairs, fire))
    people = []
    allp = list(S["people"].items()) + [(f"cam{n}", p) for n, p in enumerate(campeople, 1)]
    for pid, p in allp:
        fl = p["floor"]; c = E.FLOORS[fl]["ringc"]
        i, j = min(((i, j) for i in (-1, 0, 1) for j in (-1, 0, 1)), key=lambda ij: (ij[0] * c - p["x"]) ** 2 + (ij[1] * c - p["y"]) ** 2)
        d = leds[(fl, i, j)][0]
        people.append(dict(p, id=pid, dir=d, trapped=(d == "X" and p["role"] == "evacuee")))
    step = dict(t=time.strftime("%M:%S", time.gmtime(time.time() - S["t0"])) if not S["sim"] else S["sim"][S["step"]]["t"], note=S["note"])
    js = ST.to_json(step, st, leds, online, people=people, net=net_stats())
    js["dets"] = {f"{k[0]}{k[1]}": v for k, v in S["dets"].items()}
    js["devices"] = dev_list(); js["wizard"] = wiz_state(); js["junctions"] = junc(leds); js["junctions2"] = junc(leds, 2); js["dirtest"] = DIRTEST["dir"] if time.time() < DIRTEST["until"] else None; js["freeze"] = freeze_state(); js["displays"] = display_list(); js["hotspots"] = hot_state(); js["stats"] = STAT.live(); js["stats_last"] = S.get("stats_last")
    js["flow"] = flow_summary()
    S["state"], S["leds"] = js, leds
    return js


CAM_PERSON_CONF = PT.MIN_CONF      # same threshold as the boards' boxes on the camera wall
PTR = PT.PeopleTracker()
FLOW_FRESH_S = 1.5                 # a board's last boxes older than this are not used for tracking (offline / stalled)


def flow_update():
    """人偶追蹤：有新的框才更新一次（中控台可能為了別的事重算，同一份框不重複餵，免得誤判框被重複「確認」）；
    都沒新框時每 0.5 秒餵一次空的，讓消失的目標照常刪除。"""
    now = time.time()
    rev = S.get("det_rev", 0)
    if rev == S.get("flow_rev") and now - (PTR.last_update or 0) < 0.5:
        return
    S["flow_rev"] = rev
    dets = {}
    for (fl, c), d in S["dets"].items():
        slot = f"{fl}{c}"
        if slot in S["cams_off"] or (not S["sim"] and now - S["hubs"].get(slot, {}).get("last", 0) > FLOW_FRESH_S):
            continue
        dets[(fl, c)] = d
    PTR.update_dets(dets, now)


def flow_summary():
    f = PTR.summary()
    f["since"] = time.strftime("%H:%M:%S", time.localtime(f["since"])) if f["since"] else None
    return f


def cam_people():
    """鏡頭追蹤到的人偶（people_track 的正式目標，ID 跨幀固定）→ 人員位置清單。
    給消防員看「鏡頭偵測到的避難者」與受困位置；不影響走廊阻塞（evac.fuse 本來就略過 person）。"""
    out = []
    for t in sorted(PTR.active(), key=lambda t: (t.floor, t.id)):
        out.append(dict(name=f"鏡頭偵測 {t.floor}F-#{t.id}", role="evacuee", floor=t.floor, x=round(t.x, 1), y=round(t.y, 1),
                        cam=f"{t.floor}{t.cams[0]}" if t.cams else "", conf=round(t.conf, 2), track=t.id))
    return out


def net_stats():
    out, now = {}, time.time()
    for fl in E.FLOORS:
        for c in E.CAMS:
            h = S["hubs"].get(f"{fl}{c}")
            if not h:
                out[f"HUB-{fl}{c}"] = dict(online=False); continue
            out[f"HUB-{fl}{c}"] = dict(online=now - h["last"] < 5 and f"{fl}{c}" not in S["cams_off"], latency=int(h["lat"]), loss=round(100 * h["lost"] / max(1, h["n"] + h["lost"]), 1), fps=round(h["fps"], 1), age=round(now - h["last"], 1))
    return out


BCAST_HZ = 5.0          # 2026-11-25: state is computed and pushed at most 5 times a second, not once per board report


async def _send_all():
    js = compute()
    msg = json.dumps({"type": "state", "state": js}, ensure_ascii=False)

    async def one(ws):
        try:
            await asyncio.wait_for(ws.send_text(msg), 0.5)   # a stuck browser tab is dropped instead of stalling everyone
        except Exception:
            S["clients"].pop(ws, None)
            try:
                await ws.close()
            except Exception:
                pass
    await asyncio.gather(*(one(ws) for ws in list(S["clients"])))


async def broadcast(now=False):
    """mark the state as changed; the loop below recomputes and pushes it at most BCAST_HZ times a second.
    Board reports used to recompute + push on every POST: with the camera wall open the boards reported 15-22 times
    a second each, the server fell behind, board requests timed out and FW 2.5 rebooted them ("2 of 4 offline")."""
    if now:
        await _send_all()
    else:
        S["dirty"] = True


async def bcast_loop():
    while True:
        await asyncio.sleep(1 / BCAST_HZ)
        if S.get("dirty") or S["state"] is None:
            S["dirty"] = False
            try:
                await _send_all()
            except Exception as e:
                print("broadcast error", e)


@app.on_event("startup")
async def _bcast_start():
    asyncio.create_task(bcast_loop())


DS.init(DEV)
app.include_router(DS.router)


@app.get("/label")
async def label_page():
    return HTMLResponse(open(os.path.join(HERE, "static", "label.html"), encoding="utf-8").read())


@app.get("/")
async def index():
    return HTMLResponse(open(os.path.join(HERE, "static", "index.html"), encoding="utf-8").read())


def ingest(hub, b):
    fl, c = int(hub[0]), hub[1]
    h = S["hubs"].setdefault(hub, dict(n=0, lost=0, seq=None, last=0, lat=0, fps=0))
    if h["seq"] is not None and b.get("seq", 0) > h["seq"] + 1:
        h["lost"] += b["seq"] - h["seq"] - 1
    h.update(seq=b.get("seq", 0), n=h["n"] + 1, last=time.time(), fps=b.get("fps", 0), lat=max(0, (time.time() - b.get("ts", time.time())) * 1000))
    S["dets"][(fl, c)] = [tuple(d) for d in b.get("dets", [])]
    S["det_rev"] = S.get("det_rev", 0) + 1


@app.post("/api/hub/{hub}/detections")
async def hub_dets(hub: str, req: Request):
    ingest(hub, await req.json())
    await broadcast()
    return JSONResponse(hub_leds(hub))


@app.post("/api/dev/{mac}/detections")
async def dev_dets(mac: str, req: Request):
    b = await req.json(); now = time.time()
    d = DEV.get(mac)
    if d is None:                       # a new board says hello -> listed in the console as unassigned
        d = DEV[mac] = dict(name=f"板子 {len(DEV) + 1}（{mac[-4:]}）", slot=None, isp={}, last=0, fps=0, fw="", ip="", lum=None); dev_save()
    if d["last"] and now - d["last"] < 5:   # measured report rate (what the board actually achieves)
        d["fps"] = round(0.8 * (d["fps"] or 0) + 0.2 / max(now - d["last"], 1e-3), 1)
    if b.get("up") is not None and d.get("up") is not None and b["up"] + 5 < d["up"]:
        d["boots"] = d.get("boots", 0) + 1          # uptime went backwards: the board rebooted since its last report
    d.update(last=now, fw=b.get("fw", ""), ip=req.client.host if req.client else "", dets=[list(x) for x in b.get("dets", [])][:30],
             rssi=b.get("rssi"), up=b.get("up"), ssid=b.get("ssid"), wifiv=b.get("wifiv"), wl=b.get("wl"), wres=b.get("wres"), wressid=b.get("wressid"),   # FW 2.20: hotspot
             nn=b.get("nn"), cam=b.get("cam"), camr=b.get("camr"), ol=b.get("ol"))   # FW 2.24 ol; FW 2.19 nn = NN results/s; FW 2.22 camera state
    if STAT.RUN:                                    # 條件辨識統計：沒在統計時只有這個 if
        STAT.on_report(mac, d, b, now)
    slot = d["slot"]
    if slot:
        ingest(slot, b)
    if WIZ and WIZ.get("cool") and now > WIZ["cool"]:
        WIZ["cool"] = None; wiz_begin_step()
    await broadcast()
    out = hub_leds(slot) if slot else {"leds": [], "junctions": junc(S.get("leds") or {})}
    out.update(slot=slot or "", node=slot[1] if slot else "", blink=int(d.get("blink_until", 0) > now),
               snap=int(bool(WIZ) or d.get("snap_until", 0) > now or DS.wants_snap(mac)))
    if out["snap"]:                                 # FW 2.22: when previews are asked for, note since when (cam_stopped)
        if now - d.get("snap_last", 0) > 5:
            d["snap_from"] = now
        d["snap_last"] = now
    out.update(hot_reply(d))                        # FW 2.20: hotspot list (before ispv, which stays last)
    out.update(dev_isp_reply(d))
    return JSONResponse(out)


def dev_isp_reply(d):
    """{"ispv": n, "isp": {...}} for the detections reply ("ispv":0 and no "isp" when the board runs SDK defaults)"""
    isp = d.get("isp") or {}
    return {"isp": isp, "ispv": isp_version(isp)} if isp else {"ispv": 0}   # ispv last: a cut-off reply has no ispv


@app.post("/api/dev/{mac}/frame")
async def dev_frame(mac: str, req: Request):
    body = await req.body(); d = DEV.get(mac)
    if d is None:
        return Response(status_code=404)
    d["frame"] = body; d["frame_t"] = time.time()
    try:
        from PIL import Image, ImageStat
        import io
        d["lum"] = ImageStat.Stat(Image.open(io.BytesIO(body)).convert("L").resize((64, 36))).mean[0]
    except Exception:
        pass
    if d["slot"]:
        S["frames"][d["slot"]] = body
    DS.on_frame(mac, d)                             # 連續錄製中：依間隔存進目前的組
    if WIZ and not WIZ.get("cool"):
        wiz_check(mac)
        await broadcast()
    return {"ok": True}


@app.get("/api/stats")
async def get_stats():
    """條件辨識統計的歷次結果（captures/stats/*.json，新的在前），以及正在跑的那段"""
    return JSONResponse({"running": STAT.live(), "results": STAT.history()})


@app.post("/api/stats/start")
async def post_stats_start(light: str = "", scene: str = ""):
    err = STAT.start(light, scene, DEV)
    await broadcast()
    return JSONResponse({"ok": not err, "error": err})


@app.post("/api/stats/reset")
async def post_stats_reset():
    if not STAT.RUN:
        S["stats_last"] = None
    msg = STAT.reset(DEV)
    await broadcast()
    return JSONResponse({"ok": True, "text": msg})


@app.post("/api/stats/stop")
async def post_stats_stop():
    res, err = STAT.stop()
    if res:
        S["stats_last"] = res
    await broadcast()
    return JSONResponse({"ok": not err, "error": err, "result": res})


@app.get("/api/flow")
async def get_flow():
    # 人流計數：各走廊人數、各走廊通過次數（ab = 往 seg 第二個路口）、出口累計、樓梯進出、目前追蹤目標、最近事件
    return JSONResponse(flow_summary())


@app.post("/api/flow/reset")
async def post_flow_reset():
    PTR.reset()
    await broadcast(now=True)
    return JSONResponse({"ok": True})


@app.get("/api/devframe/{mac}.jpg")
async def dev_jpg(mac: str):
    d = DEV.get(mac)
    return Response(d["frame"], media_type="image/jpeg") if d and d.get("frame") else Response(status_code=404)


# 2026-12-01: OLED direction test. Every junction of both floors shows the same direction for a while, so each ceiling
# OLED's top / mirroring can be checked by eye: with "N" every arrow must point to the model's north side, with "E" to
# its east side (an E/W swap with N correct = mirrored). Start: POST /api/dirtest?dir=N&sec=60, or websocket
# {"type":"dirtest","dir":"N","sec":60}; stop: dir=off. Only what is sent to the boards and the console changes.
DIRTEST = {"dir": None, "until": 0.0}
DIRTEST_OK = ("N", "S", "E", "W", "UP", "DOWN", "X")


def dirtest_set(d, sec=60):
    d = (d or "").upper()
    if d in DIRTEST_OK:
        DIRTEST.update(dir=d, until=time.time() + max(5, min(int(sec or 60), 600)))
    else:
        DIRTEST.update(dir=None, until=0.0)
    return {"dir": DIRTEST["dir"], "left": max(0, round(DIRTEST["until"] - time.time()))}


# 2026-12-04: freeze ("定格逃生方向"). The console can hold every junction's current direction (both floors) so the
# OLEDs keep showing the evacuation route while it is photographed; detections keep coming in but the arrows do not
# change until released. Start: POST /api/freeze?on=1 (or websocket {"type":"freeze","on":true}); stop: on=0.
# Safety cap: released by itself after 30 minutes. dirtest still wins while it runs.
FREEZE = {"on": False, "until": 0.0, "at": 0.0, "js": {}}


def freeze_set(on):
    if on:
        leds = S.get("leds") or {}
        FREEZE.update(on=True, at=time.time(), until=time.time() + 1800, js={1: E.junctions(leds, 1), 2: E.junctions(leds, 2)})
    else:
        FREEZE.update(on=False, until=0.0, js={})
    return freeze_state()


def freeze_state():
    if FREEZE["on"] and time.time() >= FREEZE["until"]:
        FREEZE.update(on=False, until=0.0, js={})
    return {"on": FREEZE["on"], "since": time.strftime("%H:%M:%S", time.localtime(FREEZE["at"])) if FREEZE["on"] else None,
            "left": max(0, round(FREEZE["until"] - time.time())) if FREEZE["on"] else 0}


def junc(leds, floor=1):
    """E.junctions(), but every dir replaced while a direction test runs, or held while frozen"""
    js = E.junctions(leds, floor)
    if freeze_state()["on"] and FREEZE["js"].get(floor):
        js = [dict(j) for j in FREEZE["js"][floor]]
    if DIRTEST["dir"] and time.time() < DIRTEST["until"]:
        js = [dict(j, dir=DIRTEST["dir"]) for j in js]
    return js


def hub_leds(hub):
    fl, c = int(hub[0]), hub[1]
    leds = S.get("leds") or {}
    # junctions: only this board's floor (1F ids "J(i,j)", 2F ids "J2(i,j)"); each board picks its own 2-3 from OLED_MAP
    return {"leds": [leds.get((fl,) + ij, ("X", None))[0] for ij in HUB_LEDS[c]], "junctions": junc(leds, fl)}


# 2026-11-18: the 3 display-only HUBs (H5/H6/H7, plan D) are dropped -- the 8 camera HUBs drive all 18 OLEDs
# (2-3 each, Wire + Wire1, see wiring_8hub/). /api/junctions?node=.. and /api/displays stay for compatibility.
DISPLAY_NODES = ()


def display_list():
    now, out = time.time(), {}
    for n in DISPLAY_NODES + tuple(k for k in S["displays"] if k not in DISPLAY_NODES):
        d = S["displays"].get(n)
        out[n] = dict(online=False, age=None, loss=0.0, n=0, ip="", fw="") if not d else             dict(online=now - d["last"] < 5, age=round(now - d["last"], 1), loss=round(100 * d["lost"] / max(1, d["n"] + d["lost"]), 1),
                 n=d["n"], ip=d["ip"], fw=d["fw"])
    return out


@app.post("/api/freeze")
async def post_freeze(on: int = 1):
    out = freeze_set(bool(on))
    await broadcast()
    return JSONResponse(out)


@app.post("/api/dirtest")
async def post_dirtest(dir: str = "", sec: int = 60):
    out = dirtest_set(dir, sec)
    await broadcast()
    return JSONResponse(out)


@app.get("/api/junctions")
async def get_junctions(req: Request, node: str = "", seq: int = -1, fw: str = "", floor: int = 1):
    if node:                            # a display-only node (H5/H6/H7) polling: remember it as a heartbeat
        d = S["displays"].setdefault(node[:16], dict(n=0, lost=0, seq=None, last=0, ip="", fw=""))
        if d["seq"] is not None and seq > d["seq"] + 1:
            d["lost"] += seq - d["seq"] - 1
        d.update(n=d["n"] + 1, seq=seq, last=time.time(), fw=fw[:16], ip=req.client.host if req.client else "")
    return JSONResponse({"junctions": junc(S.get("leds") or {}, floor if floor in (1, 2) else 1)})


@app.get("/api/displays")
async def get_displays():
    return JSONResponse({"displays": display_list()})


@app.get("/api/hub/{hub}/leds")
async def get_leds(hub: str):
    return JSONResponse(hub_leds(hub))


@app.post("/api/hub/{hub}/frame")
async def hub_frame(hub: str, req: Request):
    S["frames"][hub] = await req.body()
    return {"ok": True}


@app.get("/api/cam/{cid}.jpg")
async def cam(cid: str):
    b = S["frames"].get(cid)
    return Response(b, media_type="image/jpeg") if b else Response(status_code=404)


@app.websocket("/ws")
async def ws_ep(ws: WebSocket):
    global WIZ
    await ws.accept()
    pid = f"u{id(ws) % 100000}"
    S["clients"][ws] = pid
    await ws.send_text(json.dumps({"type": "state", "state": compute()}, ensure_ascii=False))
    try:
        while True:
            m = json.loads(await ws.receive_text())
            t = m.get("type")
            if t == "pos":
                S["people"][pid] = dict(name=m.get("name", "手機 " + pid[-3:]), role=m["role"], floor=m["floor"], x=m["x"], y=m["y"])
            elif t == "edit":
                S["edits"][m["seg"]] = m["tool"]
            elif t == "fire":              # console "設定起火點": used by the planner (OLEDs follow), until reset
                S["fire_manual"] = dict(floor=int(m["floor"]), x=float(m["x"]), y=float(m["y"]), conf=1.0, manual=True)
            elif t == "cam":
                (S["cams_off"].discard if m["online"] else S["cams_off"].add)(m["id"])
            elif t == "stair":
                S["stairs"][m["id"]] = m["open"]
            elif t == "assign":            # console: board -> position (None = unassign)
                dev_assign(m["mac"], m.get("slot") or None)
            elif t == "rename" and m.get("mac") in DEV:
                DEV[m["mac"]]["name"] = m["name"][:30]; dev_save()
            elif t == "isp" and m.get("mac") in DEV:  # console: camera tuning for one board (FW 2.9+), saved at once
                DEV[m["mac"]]["isp"] = isp_clean(m.get("isp") or {}); dev_save()
            elif t == "blink" and m.get("mac") in DEV:
                DEV[m["mac"]]["blink_until"] = time.time() + 6
            elif t == "snap" and m.get("mac") in DEV:
                DEV[m["mac"]]["snap_until"] = time.time() + 15
            elif t == "forget" and m.get("mac") in DEV:
                dev_assign(m["mac"], None); DEV.pop(m["mac"]); dev_save()
            elif t == "wizard":
                if m.get("on"):
                    WIZ = dict(slots=m.get("slots") or SLOTS[:4], i=0, base={}, hits={}, cool=time.time() + 2.0, msg="")
                else:
                    WIZ = None
            elif t == "wizard_skip" and WIZ:
                WIZ["i"] += 1; WIZ["cool"] = time.time() + 1.0
            elif t == "reset":
                S["edits"].clear(); S["cams_off"].clear(); S.pop("fire_manual", None)
            elif t == "freeze":            # 定格逃生方向 (see FREEZE)
                freeze_set(bool(m.get("on")))
            elif t == "dirtest":           # OLED direction test (see DIRTEST)
                dirtest_set(m.get("dir"), m.get("sec", 60))
            elif t == "flow_reset":            # 人流計數歸零（走廊通過、出口、樓梯；追蹤目標重新開始）
                PTR.reset()
            elif t == "stats_reset":                # 清空：統計中歸零重來；沒在統計就收掉上一段的表格
                if not STAT.RUN:
                    S["stats_last"] = None
                await ws.send_text(json.dumps({"type": "stats_msg", "ok": True, "text": STAT.reset(DEV)}, ensure_ascii=False))
            elif t in ("stats_start", "stats_stop"):   # 條件辨識統計（stats.py）
                if t == "stats_start":
                    err = STAT.start(m.get("light"), m.get("scene"), DEV); res = None
                else:
                    res, err = STAT.stop()
                    if res:
                        S["stats_last"] = res
                await ws.send_text(json.dumps({"type": "stats_msg", "ok": not err, "text": err or ("開始統計" if t == "stats_start" else f"已存檔 captures/stats/{res['file']}.json／.csv")}, ensure_ascii=False))
            elif t in ("wifi_save", "wifi_use"):   # hotspot list (FW 2.20), see HOT
                err = hot_set(m.get("list")) if t == "wifi_save" else hot_switch(int(m.get("i", -1)), bool(m.get("force")))
                await ws.send_text(json.dumps({"type": "wifi_msg", "ok": not err, "text": err or ("已儲存，在線板子下一次回報就收到" if t == "wifi_save" else "已切換，板子收到後改連這一組")}, ensure_ascii=False))
            await broadcast(now=t not in ("snap",))
    except WebSocketDisconnect:
        S["clients"].pop(ws, None); S["people"].pop(pid, None)
        await broadcast()


async def sim_loop(seq, imgdir, period):
    """pretend to be the 8 HUBs: replay each step's detections and images"""
    import random
    while True:
        for k, step in enumerate(seq):
            S["step"], S["note"] = k, step["note"]
            S["dets"] = {(int(h[0]), h[1]): [tuple(d) for d in v] for h, v in step.get("dets", {}).items()}
            for fl in E.FLOORS:
                for c in E.CAMS:
                    hub = f"{fl}{c}"
                    if any(cm["id"] == hub and not cm["online"] for cm in step["cams"]):
                        continue
                    h = S["hubs"].setdefault(hub, dict(n=0, lost=0, seq=0, last=0, lat=0, fps=0))
                    h.update(n=h["n"] + 1, last=time.time(), lat=random.uniform(30, 110), fps=random.uniform(4.2, 5.8))
                    p = os.path.join(imgdir, f"step{k}", f"F{fl}_{c}.jpg") if imgdir else None
                    if p and os.path.exists(p):
                        S["frames"][hub] = open(p, "rb").read()
            for p in step.get("people", []):
                S["people"][p["id"]] = dict(name=p["name"], role=p["role"], floor=p["floor"], x=p["x"], y=p["y"])
            await broadcast()
            await asyncio.sleep(period)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sim", nargs="*")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--period", type=float, default=4.0)
    a = ap.parse_args()
    if a.sim:
        S["sim"] = json.load(open(a.sim[0], encoding="utf-8"))
        img = a.sim[1] if len(a.sim) > 1 else None

        @app.on_event("startup")
        async def _start():
            asyncio.create_task(sim_loop(S["sim"], img, a.period))
    # Windows: uvicorn defaults to ProactorEventLoop, whose accept loop dies for good on WinError 64 (hotspot interface
    # flap, 2026-11-26) while the process stays up -> boards reboot every 60 s. SelectorEventLoop just drops that connection.
    uvicorn.run(app, host="0.0.0.0", port=a.port, loop="asyncio:SelectorEventLoop" if sys.platform == "win32" else "auto")
