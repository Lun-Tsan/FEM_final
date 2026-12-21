"""Read saved standard sweeps only. Run with python -I review/check_runs.py.

Write audit CSVs beside this script, independent of results/ and collect.py.
The metric is the pooled relative discrete L2 on the complete common output grid.
"""
import csv
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent
RUNS = OUT.parent / "runs"
REF = {"pristine": "p_dg4_h250", "notched": "dg4_h250", "3d": "d3_dg4_h1000"}
TAG = re.compile(r"(p_|d3_)?(direct|amg|mf|pardiso|cudss|dg4|cg1c?)_h([\dp]+)(?:_dt([\dp]+))?")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(d):
    thread = re.fullmatch(r"thr_(.+)_np(\d+)", d.name)
    match = TAG.fullmatch(thread[1] if thread else d.name)
    if not match:
        return None
    prefix, key, h, dt = match.groups()
    plate = {None: "notched", "p_": "pristine", "d3_": "3d"}[prefix]
    dim = 3 if plate == "3d" else 2
    r = json.loads((d / "runner.json").read_text(encoding="utf-8-sig"))
    check(not r.get("killed"), r.get("killed"))
    check(r["exit"] == 0 and r["wall_s"] > 0 and r["peak_ws_mb"] > 0, "runner")
    check(r["case"] == d.name or (r["case"], d.name) == ("dg4_h500_pristine", "p_dg4_h500"), "case name")
    check(str(r["np"]) == (thread[2] if thread else ""), "np")
    cfg = dict(item.split("=", 1) for item in r["cfg"].split(";"))
    check(not cfg.keys() - {"method","order","mass","direct","h","dt","notch","tend"}, "nonstandard settings")
    lines = (d / "stdout.txt").read_text(encoding="utf-8-sig").splitlines()
    m = dict(s.split(",", 2)[1:] for s in lines if s.startswith("META,"))
    check(m.get("phase") == "done" and "solve_failed" not in m and float(m["solve_s"]) > 0, "solve")
    check(not any(s.startswith("WARN,") for s in lines), "warning")
    check(int(m.get("dim", 2)) == dim and int(m["notch"]) == int(plate == "notched"), "plate")
    check(all(m["sel_" + k] == "1" for k in ("src", "rcv1", "rcv2")), "selection")
    if dim == 3:
        check(m["sel_symf"] == "14" and m["num_elem"] == m["num_hex"] and m["symmetry"], "3D model")
    check(m["store"] == "selection" and m["runmode"] == "study", "storage or run mode")
    check(abs(float(m["h"]) * 1e6 - float(h.replace("p", "."))) < 1e-7, "mesh tag")
    check(m["method"] == cfg["method"], "config")
    if key == "dg4":
        check(not dt and (m["method"], m["order"], m["timemethodexp"]) == ("exp_dg","4","erk"), "DG")
    elif key.startswith("cg1"):
        check(not dt and (m["method"], m["order"], m["timemethodexp"]) == ("exp_cg","1","verlet"), "CG1")
        check(m.get("mass", "lumped") == ("consistent" if key == "cg1c" else "lumped"), "mass")
    else:
        solver = {"direct":"mumps","mf":"cg+none,matrixfree","amg":"cg+amg"}.get(key,key)
        check(m["linsolver"] == solver and m["order"] == "2s", "solver")
        check(key != "mf" or m.get("precond") in ("removed","deactivated"), "preconditioner")
        check(dt and abs(float(m["dt"]) * 1e9 - float(dt.replace("p", "."))) < 1e-7, "dt tag")
    n = 801 if dim == 3 else 1601
    channel = "vz" if dim == 3 else "vy"
    check(f"HDR,t,R1{channel},R1vx,R2{channel},R2vx" in lines, "channels")
    a = np.array([s.split(",")[1:] for s in lines if s.startswith("SIG,")], dtype=float)
    check(int(m["rows"]) == n and a.shape == (n, 5) and np.isfinite(a).all(), "incomplete or invalid")
    check(np.allclose(a[:,0], np.arange(n)*62.5e-9, rtol=0, atol=1e-15), "time grid")
    check((np.linalg.norm(a[:,1:], axis=0) > 0).all(), "empty channel")
    log = (d / "batch.log").read_text(encoding="utf-8-sig")
    cores = int(re.search(r"Using \d+ sockets? with (\d+) cores? ", log)[1])
    check(cores == int(r["np"] or 14), "unexpected cores")
    dof = int(re.findall(r"degrees of freedom solved for:\s*(\d+)", log)[-1])
    last = next(s.split() for s in reversed(log.splitlines()) if re.match(r"^\s*\d+\s+[\d.eE+-]+\s+[\d.eE+-]+\s", s))
    if dt:
        check(abs(float(last[2])-float(m["dt"])) < 1e-15, "log step")
    it = int(last[-3])/int(last[0]) if "LinIt" in log else ""
    row = dict(case=d.name, recorded_case=r["case"], plate=plate, method=key, thread_trial=bool(thread),
               cores=cores, dof=dof, steps=int(last[0]), last_dt_ns=round(float(last[2])*1e9, 6),
               linit_per_step=it, solve_s=float(m["solve_s"]), wall_s=r["wall_s"],
               parent_peak_ws_MiB=r["peak_ws_mb"], ref="", relative_L2="", matched_direct="", vs_direct_L2="")
    return row, a[:,1:]


def write(name, rows, headers):
    with (OUT / name).open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=headers)
        w.writeheader()
        w.writerows(rows)


def rel(x, y):
    return np.linalg.norm(x-y) / np.linalg.norm(y)


def main():
    rows, signals, skipped = [], {}, []
    for d in sorted(RUNS.iterdir()):
        if not d.is_dir():
            continue
        try:
            item = read(d)
        except (ValueError, KeyError, IndexError, OSError, StopIteration, TypeError) as e:
            skipped.append(dict(case=d.name, reason=str(e) if not isinstance(e, FileNotFoundError) else "missing " + Path(e.filename).name))
            continue
        if item:
            row, signals[d.name] = item
            rows.append(row)
    for r in rows:
        c, ref = r["case"], REF[r["plate"]]
        if ref in signals:
            r.update(ref=ref, relative_L2=rel(signals[c], signals[ref]))
        if r["method"] in ("amg","mf","pardiso","cudss"):
            direct = c.replace(r["method"] + "_h", "direct_h")
            if direct in signals:
                r.update(matched_direct=direct, vs_direct_L2=rel(signals[c], signals[direct]))
    write("excluded.csv", skipped, ["case","reason"])
    check(rows, "no complete cases")
    write("checked.csv", rows, list(rows[0]))
    print(Counter("threads" if r["thread_trial"] else r["plate"] for r in rows), skipped)
    best = []
    for plate, ref in REF.items():
        if ref not in signals:
            print("Missing reference", ref)
            continue
        group = [r for r in rows if r["plate"] == plate and not r["thread_trial"] and r["case"] != ref]
        for method in sorted({r["method"] for r in group}):
            for pct in (10,5,1):
                eligible = [r for r in group if r["method"] == method and r["relative_L2"] <= pct/100]
                b = min(eligible, key=lambda r: r["solve_s"], default={})
                best.append(dict(plate=plate, method=method, target_pct=pct, ref=ref,
                                 **{k:b.get(k,"") for k in ("case","relative_L2","solve_s","wall_s","parent_peak_ws_MiB")}))
    if best:
        write("fastest_measured.csv", best, list(best[0]))


if __name__ == "__main__":
    main()
