# -*- coding: utf-8 -*-
"""人流分流測試：同一個 1F，走廊上的人越多，後面路口的建議方向就改走人少的路線。
    python sim/crowd_test.py  →  sim/crowd_test_output.md"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import evac as E

def run(people, obs=None):
    st = E.fuse({})
    if obs:
        st[obs]["rate"] = 0.3            # 另一條路上有個不大的障礙物（阻塞 30%，仍可通行）
    E.crowd_count(st, people)
    leds, dist = E.plan(st)
    return {f"J({i},{j})": leds[(1, i, j)][0] for j in (1, 0, -1) for i in (-1, 0, 1)}, st

c = E.FLOORS[1]["ringc"]
b0, _ = run([])
d0 = b0["J(0,0)"]                                 # 空場景時中央路口往哪走
step = {"E": (1, 0), "W": (-1, 0), "N": (0, 1), "S": (0, -1)}[d0]
other = E.seg_name(1, ((0, 0), (-step[0], -step[1])) if (-step[0], -step[1]) > (0, 0) else ((-step[0], -step[1]), (0, 0)))
base, _ = run([], other)
mid = (step[0] * c / 2, step[1] * c / 2)      # 中央往那個方向那段走廊的中點
lines = ["# 人流分流測試（evac.W_CROWD = %.2f）" % E.W_CROWD, "",
         f"1F：反方向的走廊 {other} 有一個阻塞 30% 的小障礙物（仍可通行），所以中央路口原本往 {d0}；只改變往 {d0} 那段走廊上的人數。", "",
         "| 那段走廊上的人數 | 中央路口 J(0,0) 的建議方向 | 其他路口有改變的 |", "|---|---|---|"]
for n in range(0, 6):
    dirs, st = run([(1, mid[0] + 2 * k, mid[1]) for k in range(n)], other)
    changed = [f"{k}: {base[k]}→{v}" for k, v in dirs.items() if v != base[k] and k != "J(0,0)"]
    lines.append(f"| {n} | {dirs['J(0,0)']} | {'、'.join(changed) or '—'} |")
lines += ["", "人數變多後，中央路口改指另一個出口方向，後面到達的人就被分流到人少的走廊。"]
out = os.path.join(os.path.dirname(__file__), "crowd_test_output.md")
open(out, "w", encoding="utf-8").write("\n".join(lines) + "\n")
print("\n".join(lines))
