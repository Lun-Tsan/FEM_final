"""Summarize the rerun session of 2026-12-22.

Usage, from the lamb_solver_compare folder:
    python -I collect.py --out results_v4 --runs final_project/runs --runs session_1222/runs
    python -I analyze.py --out results_v4
    python -I session_1222/summarize.py --out results_v4

Reads OUT/summary.csv, OUT/error_split_2d_pristine.csv and session_1222/runs/*/runner.json.
Writes session_1222/session_1222.csv and session_1222/SESSION_1222.md.
Only the configurations rerun in this session are compared with each other; their times come from one
session with the rounds interleaved, so they can be ranked against each other. Earlier single runs of the
same configurations are listed only to show the difference between sessions.
Exits 1 if a session run is missing from summary.csv or is not valid.
"""
import argparse
import csv
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TARGETS = (10.0, 5.0, 1.0, 0.1)
NAMES = {"cg": "plain CG", "direct": "MUMPS", "dg4": "dG p = 4", "amg": "CG + AMG", "mf": "matrix-free CG"}


def fl(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def med(vals):
    vals = [v for v in vals if v is not None]
    return statistics.median(vals) if vals else None


def g(x, fmt="%.4g"):
    return "" if x is None else fmt % x


def label(c):
    s = NAMES.get(c["key"], c["key"]) + ", h %g mm" % c["h"]
    return s + (", dt %g ns" % c["dt"] if c["dt"] else "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results_v4")
    a = ap.parse_args()
    base = os.path.dirname(HERE)
    out = a.out if os.path.isabs(a.out) else os.path.join(base, a.out)
    rows = list(csv.DictReader(open(os.path.join(out, "summary.csv"), encoding="utf-8")))
    by_case = {r["case"]: r for r in rows}
    sp = os.path.join(out, "error_split_2d_pristine.csv")
    # one row per configuration, named after its first case, so it is matched by method, mesh and step
    split = {}
    if os.path.exists(sp):
        for r in csv.DictReader(open(sp, encoding="utf-8")):
            split[(r["method"], fl(r["h_mm"]), fl(r["dt_ns"]))] = r

    runs_dir = os.path.join(HERE, "runs")
    session = sorted(d for d in os.listdir(runs_dir) if os.path.isdir(os.path.join(runs_dir, d)))
    runner, problems = {}, []
    for c in session:
        rj = os.path.join(runs_dir, c, "runner.json")
        runner[c] = json.load(open(rj, encoding="utf-8-sig")) if os.path.exists(rj) else {}
        r = by_case.get(c)
        if r is None:
            problems.append("%s: not in summary.csv" % c)
        elif r["valid"] != "1":
            problems.append("%s: not valid (%s)" % (c, r.get("invalid_reasons", "")))
    good = [c for c in session if c in by_case and by_case[c]["valid"] == "1"]

    configs = {}
    for c in good:
        configs.setdefault(by_case[c]["config_id"], []).append(c)
    table = []
    for cid, cases in configs.items():
        rs = [by_case[c] for c in sorted(cases, key=lambda c: by_case[c]["start"])]
        solve = [fl(r["study_run_s"]) for r in rs]
        errs = [fl(r["err_rel_l2"]) for r in rs]
        e_med = med(errs)
        e_dev = max(abs(e - e_med) / e_med for e in errs if e is not None) if e_med else None
        s_row = split.get((rs[0]["method_key"], fl(rs[0]["h_mm"]), fl(rs[0]["dt_ns"])))
        mesh = fl(s_row["mesh_part_pct"]) if s_row else None
        tpart = fl(s_row["time_part_pct"]) if s_row else None
        ssum = fl(s_row["sum_pct"]) if s_row else None
        earlier = sorted((r for r in rows if r["config_id"] == cid and r["valid"] == "1" and r["case"] not in session),
                         key=lambda r: r["start"])
        s_med = med(solve)
        table.append({
            "config_id": cid, "key": rs[0]["method_key"], "h": fl(rs[0]["h_mm"]), "dt": fl(rs[0]["dt_ns"]),
            "dof": rs[0]["dof"], "steps": rs[0]["steps"], "cases": [r["case"] for r in rs], "n": len(rs),
            "solve_med": s_med, "solve_min": min(solve), "solve_max": max(solve),
            "spread_pct": 100 * (max(solve) - min(solve)) / s_med if len(solve) > 1 else None,
            "wall_med": med([fl(r["wall_s"]) for r in rs]), "mem_med": med([fl(r["peak_ws_mib"]) for r in rs]),
            "err_pct": 100 * e_med if e_med is not None else None, "err_repeat_dev": e_dev,
            "mesh_pct": mesh, "time_pct": tpart, "sum_pct": ssum,
            "linit": med([fl(r["linit_per_step"]) for r in rs]), "lsps": med([fl(r["linsolves_per_step"]) for r in rs]),
            "cpu_max": max([fl(runner[c].get("pre_cpu_pct")) or 0.0 for c in cases]),
            "rounds": [runner[c].get("round") for c in cases],
            "earlier": [(r["case"], r["start"][:10], fl(r["study_run_s"]), r["source"]) for r in earlier],
        })
    table.sort(key=lambda t: (t["key"], t["h"], -(t["dt"] or 0)))

    cols = ["method", "h_mm", "dt_ns", "runs", "cases", "solve_s_median", "solve_s_min", "solve_s_max", "spread_pct",
            "wall_s_median", "peak_ws_mib_median", "error_pct", "error_max_rel_dev_between_runs", "mesh_part_pct",
            "time_part_pct", "sum_pct", "linear_iterations_per_step", "linear_solves_per_step", "max_cpu_pct_before_runs",
            "earlier_runs", "session_median_over_earlier"]
    with open(os.path.join(HERE, "session_1222.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for t in table:
            ratios = ["%.3f" % (t["solve_med"] / e[2]) for e in t["earlier"] if e[2]]
            w.writerow([t["key"], g(t["h"]), g(t["dt"]), t["n"], " ".join(t["cases"]), g(t["solve_med"]), g(t["solve_min"]),
                        g(t["solve_max"]), g(t["spread_pct"], "%.1f"), g(t["wall_med"]), g(t["mem_med"], "%.1f"),
                        g(t["err_pct"]), g(t["err_repeat_dev"], "%.2e"), g(t["mesh_pct"]), g(t["time_pct"]), g(t["sum_pct"]),
                        g(t["linit"]), g(t["lsps"]), g(t["cpu_max"], "%.1f"),
                        " ".join("%s:%s:%s" % (e[0], e[1], g(e[2])) for e in t["earlier"]), " ".join(ratios)])

    md = ["# Rerun session of 2026-12-22", "",
          "Produced by `session_1222/summarize.py` from `%s`. The batch is `session_1222/run.ps1`." % os.path.basename(out), ""]
    starts = sorted(runner[c].get("start", "") for c in session if runner[c].get("start"))
    cpus = [fl(runner[c].get("pre_cpu_pct")) for c in session if runner[c].get("pre_cpu_pct") is not None]
    others = sorted({runner[c].get("other_comsol_before") for c in session if "other_comsol_before" in runner[c]})
    md += ["- %d runs in this session, %d valid, %d configurations, from %s to %s." % (
               len(session), len(good), len(table), starts[0] if starts else "?", starts[-1] if starts else "?"),
           "- Three rounds; each round ran every configuration once, in a different order. 14 cores, 2D pristine plate, 100 us.",
           "- Total CPU load just before each run: %s to %s %%. Other COMSOL processes before a run: %s." % (
               g(min(cpus), "%.1f") if cpus else "?", g(max(cpus), "%.1f") if cpus else "?", ", ".join(str(o) for o in others) or "?")]
    if problems:
        md += ["- Problems: " + "; ".join(problems)]
    md += ["", "## Same-session times", "",
           "Solve time is the study.run() time. Error is against the dG reference p_dg4_h250. The mesh part and the time "
           "part are from `error_split_2d_pristine.csv`, matched by method, mesh and step; their sum bounds the error "
           "without counting on cancellation.", "",
           "| configuration | runs | solve s, median | min to max | spread % | error % | mesh part % | time part % | sum % | linear iterations per step | peak MiB |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for t in table:
        md.append("| %s | %d | %s | %s to %s | %s | %s | %s | %s | %s | %s | %s |" % (
            label(t), t["n"], g(t["solve_med"]), g(t["solve_min"]), g(t["solve_max"]), g(t["spread_pct"], "%.1f"),
            g(t["err_pct"]), g(t["mesh_pct"]), g(t["time_pct"]), g(t["sum_pct"]), g(t["linit"]), g(t["mem_med"], "%.0f")))
    devs = [t["err_repeat_dev"] for t in table if t["err_repeat_dev"] is not None]
    if devs:
        md += ["", "The error of repeated runs of one configuration differs by at most %.1e relative." % max(devs)]

    md += ["", "## Against the earlier runs of the same configurations", "",
           "| configuration | earlier run | date | earlier solve s | this session, median s | ratio |", "|---|---|---|---|---|---|"]
    for t in table:
        for e in t["earlier"]:
            md.append("| %s | %s | %s | %s | %s | %s |" % (label(t), e[0], e[1], g(e[2]), g(t["solve_med"]),
                                                    "%.3f" % (t["solve_med"] / e[2]) if e[2] else ""))
        if not t["earlier"]:
            md.append("| %s | none, new in this session | | | %s | |" % (label(t), g(t["solve_med"])))

    md += ["", "## Fastest in this session at each target", "",
           "Only the configurations rerun here compete. Others, such as CG + AMG, matrix-free CG and the explicit linear "
           "elements, were not rerun, so this is not the full comparison. The gap is the runner-up's median over the "
           "winner's; the spread is the larger of the two configurations' spreads in this session.", ""]
    md += ["| target | criterion | fastest | solve s | runner-up | solve s | gap | spread |", "|---|---|---|---|---|---|---|---|"]
    for tgt in TARGETS:
        for crit in ("measured error", "sum of parts"):
            ok = []
            for t in table:
                if crit == "measured error" or t["key"].startswith("dg"):
                    v = t["err_pct"]
                else:
                    v = t["sum_pct"]
                if v is not None and v <= tgt:
                    ok.append(t)
            ok.sort(key=lambda t: t["solve_med"])
            if not ok:
                md.append("| %g %% | %s | none of these | | | | | |" % (tgt, crit))
                continue
            w1 = ok[0]
            if len(ok) > 1:
                w2 = ok[1]
                spread = max(x for x in (w1["spread_pct"], w2["spread_pct"]) if x is not None) if (
                    w1["spread_pct"] is not None or w2["spread_pct"] is not None) else None
                md.append("| %g %% | %s | %s | %s | %s | %s | %.2f | %s %% |" % (
                    tgt, crit, label(w1), g(w1["solve_med"]), label(w2), g(w2["solve_med"]), w2["solve_med"] / w1["solve_med"],
                    g(spread, "%.1f")))
            else:
                md.append("| %g %% | %s | %s | %s | only one | | | |" % (tgt, crit, label(w1), g(w1["solve_med"])))
    md += ["", "For dG the measured error is used under both criteria; the split applies to the implicit runs only."]

    with open(os.path.join(HERE, "SESSION_1222.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("session runs %d, valid %d, configurations %d" % (len(session), len(good), len(table)))
    for p in problems:
        print("problem:", p)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
