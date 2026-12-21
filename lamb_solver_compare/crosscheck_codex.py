"""Independent recomputation of the numbers in final_project/ (Codex, 2026-12-21) with this project's own pipeline.

Usage (from the lamb_solver_compare folder):
    python -I collect.py --out results_v3 --runs final_project/runs
    python -I analyze.py --out results_v3
    python -I crosscheck_codex.py [--out results_v3]

Reads   OUT/summary.csv, OUT/cost_at_error_2d_pristine.csv, OUT/signals/*.csv, and Codex's tables
        final_project/tables/pristine.csv, accuracy_2d.csv, matrix_free.csv, time_order.csv.
Writes  OUT/crosscheck_codex.csv (one row per compared number) and OUT/CROSSCHECK.md. Nothing in final_project/ is written.

The numbers on both sides come from the same raw run folders, so agreement shows that the two pipelines parse and
compute alike; it does not repeat any measurement. The last sections add fairness checks that Codex's tables do
not contain: timing drift between the two sessions, and whether an entry meets its target only by cancelling errors.
"""
import argparse
import csv
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CODEX = os.path.join(HERE, "final_project", "tables")
REF_2D, REF_3D = "p_dg4_h250", "d3_dg4_h1000"
REL_TOL = 1e-5          # numbers printed with about 7 significant digits on one side


def load(path, key="case"):
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    return {r[key]: r for r in rows} if key else rows


def fl(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def signal(out, case):
    p = os.path.join(out, "signals", case + ".csv")
    return np.loadtxt(p, delimiter=",", skiprows=1) if os.path.exists(p) else None


def rel(a, b):
    """Relative L2 norm of a - b over the four channels, normalised by b."""
    return float(np.linalg.norm(a[:, 1:] - b[:, 1:]) / np.linalg.norm(b[:, 1:]))


def main():
    ap = argparse.ArgumentParser(description="Recompute Codex's final_project numbers from this project's pipeline.")
    ap.add_argument("--out", default=os.path.join(HERE, "results_v3"))
    args = ap.parse_args()
    out = os.path.realpath(args.out)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    mine = load(os.path.join(out, "summary.csv"))
    cost = load(os.path.join(out, "cost_at_error_2d_pristine.csv"), key=None)
    checks = []

    def check(section, item, codex, recomputed, tol=REL_TOL, absolute=None):
        c, r = fl(codex), fl(recomputed)
        if c is None or r is None:
            ok = str(codex).strip() == str(recomputed).strip()
            d = ""
        else:
            d = abs(r - c) / abs(c) if c else abs(r - c)
            ok = (abs(r - c) <= absolute) if absolute is not None else d <= tol
        checks.append({"section": section, "item": item, "codex": codex, "recomputed": recomputed,
                       "rel_diff": ("%.2e" % d) if d != "" else "", "status": "match" if ok else "DIFFERS"})
        return ok

    # 1. every run in Codex's pristine table
    codex_runs = load(os.path.join(CODEX, "pristine.csv"))
    for case, c in sorted(codex_runs.items()):
        m = mine.get(case)
        if m is None or m["valid"] != "1":
            check("runs", case + ": valid in this pipeline", "valid", "missing" if m is None else "not valid: " + m["invalid_reasons"])
            continue
        check("runs", case + ": study s", c["study_s"], m["study_run_s"], absolute=1e-5)
        check("runs", case + ": peak MiB", c["peak_ws_MiB"], m["peak_ws_mib"], absolute=0.05)
        check("runs", case + ": DOF", c["dof"], m["dof"], absolute=0)
        check("runs", case + ": steps", c["steps"], m["steps"], absolute=0)
        if c["linear_iterations"]:
            check("runs", case + ": linear iterations", c["linear_iterations"], m["linit_total"], absolute=0)
            check("runs", case + ": linear solves", c["linear_solves"], m["linsolves"], absolute=0)
        if case in (REF_2D, REF_3D):
            continue
        check("runs", case + ": difference % (four channels pooled)", c["global_pct"], 100 * fl(m["err_rel_l2"]))
        chans = [fl(m["err_ch%d" % j]) for j in range(1, 5)]
        if all(x is not None for x in chans):
            check("runs", case + ": worst channel %", c["worst_pct"], 100 * max(chans), tol=1e-3)
    extra = sorted(k for k, m in mine.items() if m["valid"] == "1" and m["kind"] == "benchmark" and m["set"] in ("2d_pristine", "3d_pristine")
                   and k not in codex_runs)
    check("runs", "valid pristine runs here that Codex's table lacks", "none", ", ".join(extra) or "none")

    # 2. fastest measured configuration per method and target, pooled difference
    acc = [r for r in load(os.path.join(CODEX, "accuracy_2d.csv"), key=None) if r["metric"] == "global_pct"]
    mycost = {(r["method"], float(r["target_pct"])): r for r in cost}
    for r in acc:
        q = mycost.get((r["method"], float(r["target_pct"])))
        name = "%s, %s %%" % (r["method"], r["target_pct"])
        if q is None:
            check("fastest", name, r["fastest"] or "not reached", "method missing here")
        elif r["fastest"]:
            check("fastest", name + ": case", r["fastest"], q.get("fastest_case", ""))
            check("fastest", name + ": study s", r["study_s"], q.get("fastest_solve_s", ""), tol=1e-3)
        else:
            check("fastest", name, "not reached", "not reached" if not q.get("fastest_case") else q["fastest_case"])

    # 3. the CG pairs: assembled against matrix-free, same mesh, step and Krylov method, no preconditioner
    for r in load(os.path.join(CODEX, "matrix_free.csv"), key=None):
        a, b = r["assembled"], r["matrix_free"]
        sa, sb = signal(out, a), signal(out, b)
        name = "%s / %s" % (b, a)
        check("cg pairs", name + ": time ratio", r["mf_over_cg_time"], fl(mine[b]["study_run_s"]) / fl(mine[a]["study_run_s"]), tol=1e-4)
        check("cg pairs", name + ": iterations per step ratio", r["mf_over_cg_it"], fl(mine[b]["linit_per_step"]) / fl(mine[a]["linit_per_step"]), tol=1e-3)
        check("cg pairs", name + ": waveform difference", r["rel_L2"], rel(sb, sa), tol=1e-3)

    # 4. observed order of the time integrator on one mesh, and the order-2 extrapolation
    ref2 = signal(out, REF_2D)
    for r in load(os.path.join(CODEX, "time_order.csv"), key=None):
        uc, um, uf = (signal(out, r[k]) for k in ("coarse", "middle", "fine"))
        p = math.log2(np.linalg.norm(uc[:, 1:] - um[:, 1:]) / np.linalg.norm(um[:, 1:] - uf[:, 1:]))
        ex = uf.copy()
        ex[:, 1:] = uf[:, 1:] + (uf[:, 1:] - um[:, 1:]) / 3.0
        name = "%s, %s, %s" % (r["coarse"], r["middle"], r["fine"])
        check("time order", name + ": observed order", r["observed_order"], p, tol=1e-6)
        check("time order", name + ": extrapolated difference %", r["extrapolated_global_pct"], 100 * rel(ex, ref2), tol=1e-6)
    f, a = signal(out, "p_direct_h125_dt31p25"), signal(out, "p_direct_h125_dt62p5")
    ex = f.copy()
    ex[:, 1:] = f[:, 1:] + (f[:, 1:] - a[:, 1:]) / 3.0
    check("time order", "h 0.125 mm, dt 62.5 and 31.25 ns extrapolated: difference %", "0.0276", 100 * rel(ex, ref2), absolute=5e-5)

    # 5. timing drift between sessions: MUMPS on one 2D mesh costs the same per step at any dt (one factorisation,
    #    then one back substitution and one right-hand side per step), so a straight line through the older session's
    #    runs predicts the new run of that mesh
    drift = []
    for h in ("0.25",):
        pts = sorted((fl(m["steps"]), fl(m["study_run_s"]), k, m["source"]) for k, m in mine.items()
                     if m["valid"] == "1" and m["kind"] == "benchmark" and m["set"] == "2d_pristine" and m["method_key"] == "direct" and m["h_mm"] == h)
        old = [(s, t) for s, t, k, src in pts if src == "runs" and s >= 800]
        new = [(s, t, k) for s, t, k, src in pts if src != "runs"]
        if len(old) >= 2 and new:
            slope, icpt = np.polyfit([s for s, _ in old], [t for _, t in old], 1)
            for s, t, k in new:
                pred = icpt + slope * s
                drift.append((h, k, s, t, pred, t / pred - 1, slope * 1e3, icpt, len(old)))
    for h, k, s, t, pred, d, slope, icpt, n in drift:
        checks.append({"section": "session drift", "item": "%s, %d steps: measured against the older session's line" % (k, s),
                       "codex": "", "recomputed": "%.4g s measured, %.4g s predicted (%.3g ms per step + %.3g s, %d runs)" % (t, pred, slope, icpt, n),
                       "rel_diff": "%+.1f %%" % (100 * d), "status": "note"})
    for k_new, k_old in (("p_direct_h500_dt62p5", "p_direct_h500_dt125"), ("p_direct_h125_dt62p5", "p_direct_h125_dt31p25")):
        a, b = mine[k_new], mine[k_old]
        r_ = (fl(a["study_run_s"]) / fl(a["steps"])) / (fl(b["study_run_s"]) / fl(b["steps"])) - 1
        checks.append({"section": "session drift", "item": "%s against %s: time per step, start-up included" % (k_new, k_old), "codex": "",
                       "recomputed": "%.4g against %.4g ms" % (1e3 * fl(a["study_run_s"]) / fl(a["steps"]), 1e3 * fl(b["study_run_s"]) / fl(b["steps"])),
                       "rel_diff": "%+.1f %%" % (100 * r_), "status": "note"})

    # 6. entries that meet their target only because time and mesh errors cancel (from analyze.py)
    for r in cost:
        if r.get("fastest_case") and r["method"] in ("direct", "amg", "cg", "mf"):
            checks.append({"section": "cancellation", "item": "%s, %s %%: fastest %s" % (r["method"], r["target_pct"].replace(".0", ""), r["fastest_case"]),
                           "codex": "", "recomputed": r["rests_on_cancellation"] or "no",
                           "rel_diff": "", "status": "note" if r["rests_on_cancellation"] else "ok"})
            if r["rests_on_cancellation"]:
                checks.append({"section": "cancellation", "item": "%s, %s %%: fastest without cancellation" % (r["method"], r["target_pct"].replace(".0", "")),
                               "codex": "", "recomputed": "%s, %s s" % (r.get("fastest_without_cancellation_case", ""), r.get("fastest_without_cancellation_solve_s", "")),
                               "rel_diff": "", "status": "note"})
            if r.get("fastest_if_errors_add_case") and r["fastest_if_errors_add_case"] != r["fastest_case"]:
                checks.append({"section": "cancellation", "item": "%s, %s %%: fastest if the errors added (fastest: mesh part %s %%, time part %s %%)" % (
                                   r["method"], r["target_pct"].replace(".0", ""), r.get("fastest_mesh_part_pct", ""), r.get("fastest_time_part_pct", "")),
                               "codex": "", "recomputed": "%s, sum %s %%, %s s" % (r["fastest_if_errors_add_case"], r.get("fastest_if_errors_add_sum_pct", ""),
                                                                                  r.get("fastest_if_errors_add_solve_s", "")) if r.get("fastest_if_errors_add_solve_s") else r["fastest_if_errors_add_case"],
                               "rel_diff": "", "status": "note"})

    with open(os.path.join(out, "crosscheck_codex.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["section", "item", "codex", "recomputed", "rel_diff", "status"])
        w.writeheader()
        w.writerows(checks)

    sections = []
    for c in checks:
        if c["section"] not in sections:
            sections.append(c["section"])
    bad = [c for c in checks if c["status"] == "DIFFERS"]
    md = ["# Cross-check of Codex's final_project numbers", "",
          "Written by crosscheck_codex.py from %s. Each number in Codex's tables was recomputed from the same raw run folders "
          "with collect.py and analyze.py of this project, which Codex's evaluate.py does not use. Agreement shows that the two "
          "pipelines read and compute alike; it repeats no measurement." % os.path.basename(out), "",
          "| section | compared | match | differ |", "| --- | --- | --- | --- |"]
    for s in sections:
        cs = [c for c in checks if c["section"] == s and c["status"] in ("match", "DIFFERS")]
        if cs:
            md.append("| %s | %d | %d | %d |" % (s, len(cs), sum(c["status"] == "match" for c in cs), sum(c["status"] == "DIFFERS" for c in cs)))
    md += [""]
    if bad:
        md += ["## Differences", ""] + ["- %s: %s, Codex %s, here %s" % (c["section"], c["item"], c["codex"], c["recomputed"]) for c in bad] + [""]
    else:
        md += ["No compared number differs beyond its tolerance (relative 1e-5 for differences, 1e-3 for ratios and the worst "
               "channel, 1e-5 s for times, exact for counts).", ""]
    md += ["## Timing drift between the two sessions", "",
           "Codex's 11 runs were made on 2026-12-21, the rest on 2026-12-19 and 12-20. No configuration was run in both sessions, "
           "so the drift is estimated from MUMPS, whose cost per step on one mesh does not depend on the step size.", ""]
    md += ["- %s: %s, %s" % (c["item"], c["recomputed"], c["rel_diff"]) for c in checks if c["section"] == "session drift"] + [""]
    md += ["The cleanest estimate is the first line: on the 0.25 mm mesh, with the start-up separated by the straight line, the new "
           "session ran 13 % faster. The two other lines do not separate the start-up, which weighs more in the run with fewer "
           "steps, so they only bracket the drift. A comparison between a new run and an old one therefore carries roughly 5 to 15 % "
           "in favour of the new run, on top of the about 10 % run-to-run scatter (timing_repeats.csv). Pairs from one session, "
           "such as the three CG variants at h 0.25 mm and dt 31.25 ns, do not carry it.", "",
           "## Entries that rest on cancelling errors", "",
           "From analyze.py (cost_at_error_2d_pristine.csv, error_split_2d_pristine.csv). An implicit run's difference is split "
           "into a mesh part and a time part with the time-converged solution of its mesh. `relies on cancellation` means one "
           "part alone is provably above the target; `if the errors added` asks that the two parts together stay within it, "
           "which holds whatever their signs. Codex's ranking uses the measured difference only.", ""]
    md += ["- %s: %s" % (c["item"], c["recomputed"]) for c in checks if c["section"] == "cancellation"] + [""]
    for eps in sorted({fl(r["target_pct"]) for r in cost}):
        row_t = [r for r in cost if fl(r["target_pct"]) == eps and r.get("fastest_case")]
        imp_t = [r for r in row_t if not r.get("fastest_dt_ns", "").startswith("stability limit")]
        exp_t = [r for r in row_t if r.get("fastest_dt_ns", "").startswith("stability limit")]
        if not imp_t or not all(r.get("fastest_mesh_part_pct") for r in imp_t):
            continue
        f = min(imp_t, key=lambda r: fl(r["fastest_solve_s"]))
        if f.get("fastest_if_errors_add_case") == f["fastest_case"] or fl(f["fastest_mesh_part_pct"]) > eps or fl(f["fastest_time_part_pct"]) > eps:
            continue
        strict = [(fl(r["fastest_if_errors_add_solve_s"]), r["method"], r["fastest_if_errors_add_case"]) for r in imp_t if r.get("fastest_if_errors_add_solve_s")]
        strict += [(fl(r["fastest_solve_s"]), r["method"], r["fastest_case"]) for r in exp_t]
        lost = [r["method"] for r in imp_t if not r.get("fastest_if_errors_add_solve_s")]
        best = min(strict) if strict else None
        md += ["Borderline at %g %%: the fastest implicit entry, %s, has a mesh part of %s %% and a time part of %s %%, each within the "
               "target but %.4g %% together, so it stays in the ranking unless the errors are required to add. If they are, %s%s." % (
                   eps, f["fastest_case"], f["fastest_mesh_part_pct"], f["fastest_time_part_pct"],
                   fl(f["fastest_mesh_part_pct"]) + fl(f["fastest_time_part_pct"]),
                   ("no run of %s meets it; " % ", ".join(lost)) if lost else "",
                   ("the fastest entry overall becomes %s, %s, %.4g s (explicit entries are taken as measured, their step being "
                    "fixed by stability)" % (best[1], best[2], best[0])) if best else "no entry meets it"), ""]
    with open(os.path.join(out, "CROSSCHECK.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md))

    n_cmp = sum(c["status"] in ("match", "DIFFERS") for c in checks)
    print("compared %d numbers: %d match, %d differ -> %s" % (n_cmp, n_cmp - len(bad), len(bad), out))
    for c in bad:
        print("  DIFFERS %s: %s | Codex %s | here %s" % (c["section"], c["item"], c["codex"], c["recomputed"]))
    for c in checks:
        if c["status"] == "note":
            print("  note %s: %s | %s %s" % (c["section"], c["item"], c["recomputed"], c["rel_diff"]))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
