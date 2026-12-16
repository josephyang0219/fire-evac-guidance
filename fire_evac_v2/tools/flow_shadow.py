"""人流計數實機驗證工具：接中控台 /ws，用同一份 people_track 在旁邊算（不用重啟中控台、不動板子），
並讓操作員在人偶真的通過時按鍵記錄，最後印出「人工 vs 系統」的比對與延遲。

  python flow_shadow.py [ws://127.0.0.1:8000/ws] [--sec 300] [--csv out.csv]

操作（每打一行按 Enter）：
  e  人偶剛走出東出口      w  走出西出口
  p  人偶剛走到下一個路口（走廊通過；比對時配對時間最近的系統通過事件）
  s  2F 人偶剛走進梯塔      q  結束並印出結果
中控台若已經是有 people_track 的版本，也可改看 GET /api/flow（同一套規則，數字應一致）。
"""
import argparse, asyncio, json, os, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app")); sys.path.insert(0, os.path.join(HERE, "..", "sim"))
import people_track as PT
import websockets

MARKS = []                    # (time, key)
STOP = threading.Event()


def keys():
    for line in sys.stdin:
        k = line.strip().lower()[:1]
        if k == "q":
            STOP.set(); return
        if k in "ewps":
            MARKS.append((time.time(), k)); print(f"  記下 {k} @ {time.strftime('%H:%M:%S')}", flush=True)


async def main(a):
    tr = PT.PeopleTracker(); n_seen = 0; t0 = time.time(); last_ev = 0; nact = []
    threading.Thread(target=keys, daemon=True).start()
    async with websockets.connect(a.url, max_size=None) as ws:
        while not STOP.is_set() and time.time() - t0 < a.sec:
            try:
                m = json.loads(await asyncio.wait_for(ws.recv(), 1.0))
            except asyncio.TimeoutError:
                tr.update([], time.time()); continue
            if m.get("type") != "state":
                continue
            st = m["state"]; now = time.time()
            net = st.get("net", {})
            dets = {(int(k[0]), k[1]): [tuple(d) for d in v] for k, v in (st.get("dets") or {}).items()
                    if net.get(f"HUB-{k}", {}).get("online")}
            tr.update_dets(dets, now); n_seen += 1
            nact.append(len(tr.active()))
            for e in tr.log[last_ev:]:
                print(f"  系統 {e['kind']} {e['where']} #{e['id']} @ {time.strftime('%H:%M:%S', time.localtime(e['t']))}", flush=True)
            last_ev = len(tr.log)
    act = [(t.floor, round(t.x), round(t.y), t.cams) for t in tr.active()]
    print(f"結束前追蹤中 {len(act)}：{act}；共建立過 {tr.next_id - 1} 個目標", flush=True)
    print("鏡頭偏差（mm，學了幾次）：", {f"{fl}{c}": (round(float(v), 1), tr.bias_n.get((fl, c), 0)) for (fl, c), v in sorted(tr.bias.items())}, flush=True)
    tr.update([], time.time() + 2)
    for e in tr.log[last_ev:]:
        print(f"  系統 {e['kind']} {e['where']} #{e['id']}（收尾）", flush=True)
    if nact:
        from collections import Counter
        print("同時追蹤人數的分布（次數）：", dict(sorted(Counter(nact).items())), flush=True)
    report(tr, n_seen, time.time() - t0, a.csv)


def report(tr, n, sec, csv):
    kind = {"e": ("exit", "EXIT_E"), "w": ("exit", "EXIT_W"), "s": ("stair_out", None), "p": ("pass", None)}
    used = set(); rows = []
    for t, k in MARKS:
        kd, where = kind[k]
        cand = [(abs(e["tc"] - t), i, e) for i, e in enumerate(tr.log) if i not in used and e["kind"] == kd
                and (where is None or e["where"] == where) and -2 <= e["tc"] - t <= 6]
        if cand:
            _, i, e = min(cand); used.add(i); rows.append((t, k, e["tc"] - t, e["where"]))
        else:
            rows.append((t, k, None, ""))
    extra = [e for i, e in enumerate(tr.log) if i not in used and e["kind"] in ("exit", "pass", "stair_out")]
    hit = [r for r in rows if r[2] is not None]
    print(f"\n收到 {n} 次狀態，{sec:.0f} 秒")
    print(f"人工記錄 {len(rows)} 次，系統對上 {len(hit)} 次，漏算 {len(rows) - len(hit)}，系統多算 {len(extra)}")
    if hit:
        lat = sorted(r[2] for r in hit)
        print(f"延遲（系統計入 − 按鍵）：中位數 {lat[len(lat) // 2]:.2f} s，最大 {lat[-1]:.2f} s")
    print("走廊通過：", json.dumps(tr.passes, ensure_ascii=False))
    print("出口／樓梯：", json.dumps(tr.doors, ensure_ascii=False))
    if csv:
        with open(csv, "w", encoding="utf-8") as f:
            f.write("mark_time,key,latency_s,where\n")
            for t, k, l, w in rows:
                f.write(f"{t:.2f},{k},{'' if l is None else f'{l:.2f}'},{w}\n")
            for e in extra:
                f.write(f"{e['t']:.2f},extra,,{e['kind']} {e['where']}\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("url", nargs="?", default="ws://127.0.0.1:8000/ws")
    ap.add_argument("--sec", type=float, default=300)
    ap.add_argument("--csv", default="")
    asyncio.run(main(ap.parse_args()))
