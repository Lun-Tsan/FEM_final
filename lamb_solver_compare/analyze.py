"""Analysis of the Lamb-plate solver comparison, from DIR/summary.csv and DIR/reference_report.csv.

Usage (from the lamb_solver_compare folder):
    python -I analyze.py [--out DIR]

Run collect.py first. Reads DIR (default results_v2/) and writes tables, figures and ANALYSIS.md there.
Only rows with valid = 1 are used. Nothing under runs/ or results/ is touched. Outputs are built in a
temporary folder and moved into DIR at the end; files this script wrote earlier and did not write again
are removed (analyze_manifest.txt), so the folder never mixes outputs of two runs.

What the numbers mean
  * Error = relative L2 difference from a NUMERICAL reference, pooled over four receiver channels. Each
    model's reference gets a credibility statement from its own refinement ladder and from the closest
    run of another family: credible, self-consistent only, or not established. Accuracy targets are
    checked per configuration: difference + the reference's last change <= target.
  * BEST ACHIEVED: fastest measured configuration per method and target, and the leanest one (memory
    differences inside the measured scatter count as ties). A minimum over measured runs depends on what
    was run: methods were not sampled alike, and each entry says whether it is bracketed by a cheaper run
    that misses the target, only an upper bound, or not reached. Complete configurations are compared:
    time integrator, element, mass matrix, linear solver and operator storage differ between methods.
  * CONTROLLED: pairs of runs on the same model, mesh and time step that differ in named ingredients.
  * Convergence: refinement ladders (with what changed between levels), fixed-mesh time-step series and
    fixed-step mesh pairs are kept apart. A ladder slope is not a spatial order.
  * Single runs unless a configuration was run more than once (timing_repeats.csv).
"""
import argparse
import csv
import math
import os
import re
import shutil
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT = os.path.join(HERE, "results_v2")
RUNS = os.path.join(HERE, "runs")
OLD_RESULTS = os.path.join(HERE, "results")
CL = 5856.0                      # longitudinal wave speed of the steel [m/s]
TARGETS = (0.10, 0.05, 0.01)
TIME_ORDER_TOL = 0.02   # a step enters the mesh-error bound only if its observed time order is 2 within 1 %
FLOOR_FACTOR = 3.0               # a target below FLOOR_FACTOR x (reference's last change) is below its resolution
ERR_TIE = 1e-3                   # errors within 0.1 % of each other (relative) are equal for the Pareto fronts
TIME_TIE = 0.10                  # solve times within 10 % are not resolved by single runs
MEM_TIE_MIB = 150.0              # peak working sets within max(150 MiB, 10 %) are ties
MODEL_MAX_ERR = 0.15             # points used for the two-term error model (linear regime only)
DIAG_DT = {2.0: 500.0, 1.0: 250.0, 0.5: 125.0, 0.25: 62.5, 0.125: 31.25}   # implicit ladder: h [mm] -> dt [ns]
IMPLICIT = ("direct", "pardiso", "cudss", "amg", "cg", "mf")
# Runs whose timing is known to be disturbed: other heavy work ran on the same machine during the run.
# Their errors and memory stand; their times must be repeated on a quiet machine before use.
DISTURBED = {
    "d3_mf_h500_dt125": "02:49-04:18 on 2026-12-20, overlapped by an external review script and a multi-agent verification (03:10-04:16)",
}
# Runs that overlapped light work on the same machine (short analysis scripts at below-normal priority, progress checks).
# Their times are kept but flagged; the notched 2D sweep (2026-12-19 23:27 to 2026-12-20 00:31) also had light work at
# times that cannot be matched to individual runs.
POSSIBLY_DISTURBED = {
    "p_direct_h500_dt125": "analysis scripts ran 00:46-00:48 on 2026-12-20",
    "p_amg_h500_dt125": "analysis scripts ran 00:46-00:48 on 2026-12-20",
    "p_mf_h500_dt125": "analysis scripts ran 00:46-00:48 on 2026-12-20",
    "p_amg_h250_dt62p5": "analysis scripts ran 00:46-00:48 on 2026-12-20",
    "d3_amg_h500_dt125": "progress checks and a short script ran 02:39-02:45 on 2026-12-20",
}
TEXT, TEXT2, GRID, NEUTRAL = "#191919", "#666666", "#e6e6e6", "#8a8a8a"

# key -> (label, short name, colour, marker, line style). Colours: the reference categorical palette in fixed
# order. A variant keeps its parent's hue with a dashed line (cg1c of cg1, assembled cg of matrix-free mf).
METHODS = {
    "direct":  ("Implicit, MUMPS", "mumps", "#257de0", "o", "-"),
    "pardiso": ("Implicit, PARDISO", "pardiso", "#008a17", "P", "-"),
    "cudss":   ("Implicit, cuDSS (GPU)", "cudss", "#6a4ce2", "X", "-"),
    "amg":     ("Implicit, CG + AMG", "amg", "#f47230", "s", "-"),
    "cg":      ("Implicit, CG, no preconditioner, assembled", "cg", "#00b894", "^", "--"),
    "mf":      ("Implicit, CG, no preconditioner, matrix-free", "mf", "#00b894", "^", "-"),
    "cg1":     ("Explicit, linear, lumped mass", "cg1", "#f2a600", "D", "-"),
    "cg1c":    ("Explicit, linear, consistent mass", "cg1c", "#f2a600", "d", "--"),
    "dg4":     ("Explicit, quartic dG, RK4", "dg4", "#ee7fac", "v", "-"),
}
# (formulation, time integration, element, integration rule, mass matrix, linear system, preconditioner, operator storage, status)
FACTS = {
    "direct":  ("displacement", "implicit generalized-alpha, rho_inf 0.75", "quadratic serendipity", "full (default)", "consistent", "sparse direct, MUMPS", "-", "assembled sparse matrix", "run"),
    "pardiso": ("displacement", "implicit generalized-alpha, rho_inf 0.75", "quadratic serendipity", "full (default)", "consistent", "sparse direct, PARDISO", "-", "assembled sparse matrix", "run"),
    "cudss":   ("displacement", "implicit generalized-alpha, rho_inf 0.75", "quadratic serendipity", "full (default)", "consistent", "sparse direct, cuDSS on the GPU", "-", "assembled sparse matrix", "run"),
    "amg":     ("displacement", "implicit generalized-alpha, rho_inf 0.75", "quadratic serendipity", "full (default)", "consistent", "conjugate gradients", "algebraic multigrid", "assembled sparse matrix", "run"),
    "cg":      ("displacement", "implicit generalized-alpha, rho_inf 0.75", "quadratic serendipity", "full (default)", "consistent", "conjugate gradients", "none", "assembled sparse matrix", "planned control, no runs yet"),
    "mf":      ("displacement", "implicit generalized-alpha, rho_inf 0.75", "quadratic serendipity", "full (default)", "consistent", "conjugate gradients", "none", "matrix-free", "run"),
    "cg1":     ("displacement", "explicit Verlet at the stability limit", "linear", "reduced (interface default per the manual; not recorded)", "lumped", "none", "-", "residual evaluation only", "run"),
    "cg1c":    ("displacement", "explicit Verlet at the stability limit", "linear", "reduced (interface default per the manual; not recorded)", "consistent", "mass-matrix solve every step", "-", "residual evaluation and assembled mass matrix", "run"),
    "dg4":     ("velocity and strain, first order", "explicit Runge-Kutta 4", "quartic discontinuous Galerkin", "dG quadrature (default)", "element-local", "none", "-", "residual evaluation only", "run"),
}
ORDER = list(METHODS)
SETS = (("2d_pristine", "2D pristine plate"), ("2d_notched", "2D notched plate"), ("3d_pristine", "3D half model, pristine plate"))
OWN_PATTERNS = (r"^fig_(?!exp0_).*\.png$", r"^(cost_at_error|pareto|convergence|error_model|controlled_pairs|implicit_error_grid|temporal_self|error_split)_.*\.csv$",
                r"^(krylov_iterations|thread_scaling|direct_solvers|timing_repeats|methods|notch_transmission|repeat_candidates)\.csv$",
                r"^ANALYSIS\.md$")


def fl(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def pct(x):
    return "-" if x is None else ("%.4g %%" % (x * 100))


def label(mid):
    return METHODS[mid][0] if mid in METHODS else mid


def short(mid):
    return METHODS[mid][1] if mid in METHODS else mid


def look(mid):
    return METHODS[mid][2:] if mid in METHODS else (NEUTRAL, "o", ":")


def method_order(pts):
    mids = {p["mid"] for p in pts}
    return [m for m in ORDER if m in mids] + sorted(m for m in mids if m not in METHODS)


def load(out):
    rows = list(csv.DictReader(open(os.path.join(out, "summary.csv"), encoding="utf-8")))
    data = []
    for r in rows:
        p = {"case": r["case"], "kind": r["kind"], "status": r["status"], "valid": r["valid"] == "1", "set": r["set"],
             "is_ref": r.get("is_reference") == "1", "is_ref_cfg": r.get("is_reference_config") == "1",
             "key": r["method_key"], "variant": r.get("variant", ""), "ref": r.get("ref", ""), "config": r.get("config_id", ""),
             "stop": r.get("stop_note", ""), "start": r.get("start", ""), "err_note": r.get("err_note", "")}
        p["mid"] = p["key"] + ("[" + p["variant"] + "]" if p["variant"] else "")
        for name, col in (("h", "h_mm"), ("hmin", "h_min_thickness_mm"), ("dt", "dt_ns"), ("step", "stepsize_ns"), ("dof", "dof"),
                          ("steps", "steps"), ("linit", "linit_per_step"), ("lsps", "linsolves_per_step"), ("solve", "study_run_s"),
                          ("wall", "wall_s"), ("mem", "peak_ws_mib"), ("commit", "peak_pagefile_mib"), ("incr", "incr_phys_mib"),
                          ("err", "err_rel_l2"), ("floor", "ref_last_change"), ("cores", "cores_used"), ("gpu", "gpu_devicewide_added_mib_est"),
                          ("vs_direct", "vs_direct_l2"), ("tps", "time_per_step_ms"), ("dim", "dim")):
            p[name] = fl(r.get(col))
        p["cudss"] = r.get("cudss_used") == "1"
        data.append(p)
    refs = {}
    rp = os.path.join(out, "reference_report.csv")
    if os.path.exists(rp):
        for r in csv.DictReader(open(rp, encoding="utf-8")):
            lc, co = fl(r.get("last_change")), fl(r.get("closest_other_family_diff"))
            if lc is None:
                status = "unknown"
            elif lc > 1e-3:
                status = "not established"
            elif co is not None and co <= 0.01:
                status = "credible"
            else:
                status = "self-consistent only"
            refs[r["set"]] = dict(r, last=lc, closest=co, status=status)
    return data, refs


def groups(data, set_name):
    """Valid runs of one model merged by configuration (repeats and the thread run with the same thread count).
    The reference and repeats of it are left out; a group needs one standard benchmark run."""
    gs = {}
    for p in data:
        if p["valid"] and p["kind"] in ("benchmark", "thread") and p["set"] == set_name and not p["is_ref"] and not p["is_ref_cfg"]:
            gs.setdefault(p["config"], []).append(p)
    out = []
    for g in gs.values():
        bench = [p for p in g if p["kind"] == "benchmark"]
        if not bench:
            continue
        bench.sort(key=lambda p: p["case"])
        q = dict(bench[0])
        clean = [p for p in g if p["case"] not in DISTURBED] or g
        for k in ("solve", "wall"):
            vals = [p[k] for p in clean if p[k] is not None]
            q[k] = float(np.median(vals)) if vals else None
        for k in ("mem", "incr", "err", "commit"):
            vals = [p[k] for p in g if p[k] is not None]
            q[k] = float(np.median(vals)) if vals else None
        q["disturbed"] = "; ".join(sorted({"%s: %s" % (p["case"], DISTURBED[p["case"]]) for p in clean if p["case"] in DISTURBED}))
        q["possibly_disturbed"] = "; ".join(sorted({"%s: %s" % (p["case"], POSSIBLY_DISTURBED[p["case"]]) for p in clean if p["case"] in POSSIBLY_DISTURBED}))
        sv = [p["solve"] for p in clean if p["solve"] is not None]
        q["n"] = len(g)
        q["spread"] = (max(sv) - min(sv)) / float(np.median(sv)) if len(sv) > 1 else None
        q["cases"] = " ".join(sorted(p["case"] for p in g))
        out.append(q)
    return out


def pareto(pts, xk, yk="err", ymax=1.0, tie=ERR_TIE):
    """Points not dominated within the tolerance: a point is on the front only if its y value is lower,
    by more than `tie` relative, than that of EVERY cheaper point. For differences (yk = err) values of
    100 % or more (no better than a zero signal) are left out; pass ymax = inf for other quantities."""
    front, best = [], float("inf")
    for p in sorted((p for p in pts if p.get(xk) is not None and p.get(yk) is not None and p[yk] < ymax), key=lambda p: (p[xk], p[yk])):
        if p[yk] < best / (1.0 + tie):
            front.append(p)
        best = min(best, p[yk])
    return front


def ladder(pts, mid):
    """The refinement path of one method: implicit runs with dt tied to h (DIAG_DT); explicit runs at
    every h (their step is set by stability). Coarsest first."""
    lad = [p for p in pts if p["mid"] == mid and (p["dt"] is None or abs(p["dt"] - DIAG_DT.get(p["h"], -1.0)) < 1e-9)]
    return sorted(lad, key=lambda p: -p["h"])


def step_changed(a, b):
    if a["step"] is None or b["step"] is None:
        return "unknown"
    return "mesh and time step" if abs(a["step"] - b["step"]) > 1e-6 * a["step"] else "mesh only (same time step)"


def ladder_estimate(lad, eps):
    """Kept only to show how far the earlier interpolation is from the measurement. Interpolates solve time
    along the ladder across a DOWNWARD crossing only; a coarser level that already meets the target wins."""
    if not lad:
        return None, "no ladder"
    for i, p in enumerate(lad):
        if p["err"] <= eps:
            prev = lad[i - 1] if i > 0 else None
            if prev is None:
                return p["solve"], "coarsest level %s already meets the target: an upper bound" % p["case"]
            if prev["err"] > eps and p["err"] > 0 and prev["err"] > 0 and p["solve"] > 0 and prev["solve"] > 0:
                w = math.log(eps / prev["err"]) / math.log(p["err"] / prev["err"])
                return math.exp(math.log(prev["solve"]) + w * (math.log(p["solve"]) - math.log(prev["solve"]))), \
                    "estimate between %s and %s" % (prev["case"], p["case"])
            return p["solve"], "level %s meets the target" % p["case"]
    return None, "not reached on the ladder"


def cost_at_error(cands, ref, mesh_lb=None, split=None):
    rows = []
    last = ref["last"] if ref else None
    status = ref["status"] if ref else "unknown"
    imp = [p for p in cands if p["mid"] in IMPLICIT]

    def rests(q, eps):
        """Why an implicit entry meets the target only because its time and mesh errors cancel, or ''. Explicit runs
        step at their stability limit, so their time error cannot be varied alone and they are not checked."""
        if q["mid"] not in IMPLICIT or q["dt"] is None:
            return ""
        why = []
        finer = sorted((x for x in imp if x["dt"] is not None and abs(x["dt"] - q["dt"]) < 1e-9 and x["h"] < q["h"] and x["err"] > eps),
                       key=lambda x: x["h"])
        if finer:
            why.append("at the same dt the finer mesh of %s misses the target (%s)" % (finer[0]["case"], pct(finer[0]["err"])))
        b = (mesh_lb or {}).get(q["h"])
        if b and b[0] > eps:
            why.append("without its time error this mesh would differ by at least %s (at dt %g ns its time error, about %s, "
                       "exceeds its difference, %s, by that much)" % (pct(b[0]), b[1], pct(b[2]), pct(b[3])))
        return ("yes: " + "; ".join(why)) if why else ""

    for mid in method_order(cands):
        pts = [p for p in cands if p["mid"] == mid]
        cheapest = min(pts, key=lambda p: p["solve"])
        for eps in TARGETS:
            ok = [p for p in pts if p["err"] <= eps]
            row = {"method": mid, "label": label(mid), "target_pct": eps * 100, "configs_tested": len(pts), "configs_meeting": len(ok),
                   "reference_status": status, "reference_last_change": "%.3g" % last if last is not None else "unknown",
                   "target_resolved_by_reference": ("yes" if eps >= FLOOR_FACTOR * last else "no") if last is not None else "unknown"}
            if ok:
                f = min(ok, key=lambda p: (p["solve"], p["mem"] if p["mem"] is not None else 0))
                fw = min(ok, key=lambda p: (p["wall"] if p["wall"] is not None else float("inf")))
                with_mem = [p for p in ok if p["mem"] is not None]
                if with_mem:
                    mmin = min(p["mem"] for p in with_mem)
                    tol = max(MEM_TIE_MIB, 0.10 * mmin)
                    tied = [p for p in with_mem if p["mem"] <= mmin + tol]
                    lean = min(tied, key=lambda p: p["solve"])
                else:
                    lean, tied, tol = None, [], 0.0
                row["state"] = ("upper bound: the cheapest tested run already meets it" if f is cheapest
                                else "bracketed: a cheaper tested run misses it")
                if status == "not established":
                    row["margin_check"] = "n/a: reference not established"
                elif last is None:
                    row["margin_check"] = "unknown"
                else:
                    row["margin_check"] = "yes" if f["err"] + last <= eps else "no: difference + reference's last change > target"
                    if status == "self-consistent only":
                        row["margin_check"] += " (reference not confirmed by another family)"
                tn = []
                if f.get("disturbed"):
                    tn.append("timing disturbed: " + f["disturbed"])
                if f.get("possibly_disturbed"):
                    tn.append("possibly disturbed: " + f["possibly_disturbed"])
                row["timing_note"] = "; ".join(tn)
                if mid in IMPLICIT and f["dt"] is not None:
                    row["rests_on_cancellation"] = rests(f, eps)
                    clean = [p for p in ok if not rests(p, eps)]
                    c = min(clean, key=lambda p: (p["solve"], p["mem"] if p["mem"] is not None else 0)) if clean else None
                    row["fastest_without_cancellation_case"] = c["case"] if c else "none of the configurations that meet it"
                    row["fastest_without_cancellation_err_pct"] = ("%.4g" % (c["err"] * 100)) if c else ""
                    row["fastest_without_cancellation_solve_s"] = ("%.4g" % c["solve"]) if c else ""
                    row["fastest_without_cancellation_peak_ws_mib"] = c["mem"] if c else ""
                    if split:
                        sp = split.get(f["case"])
                        row["fastest_mesh_part_pct"] = ("%.4g" % (sp[0] * 100)) if sp else ""
                        row["fastest_time_part_pct"] = ("%.4g" % (sp[1] * 100)) if sp else ""
                        safe = [p for p in ok if p["case"] in split and sum(split[p["case"]]) <= eps]
                        c2 = min(safe, key=lambda p: (p["solve"], p["mem"] if p["mem"] is not None else 0)) if safe else None
                        row["fastest_if_errors_add_case"] = c2["case"] if c2 else "none of the configurations that meet it"
                        row["fastest_if_errors_add_sum_pct"] = ("%.4g" % (sum(split[c2["case"]]) * 100)) if c2 else ""
                        row["fastest_if_errors_add_solve_s"] = ("%.4g" % c2["solve"]) if c2 else ""
                        row["fastest_if_errors_add_peak_ws_mib"] = c2["mem"] if c2 else ""
                for tag, b in (("fastest", f), ("fastest_wall", fw), ("leanest", lean)):
                    row.update({tag + "_case": b["case"] if b else "", tag + "_h_mm": b["h"] if b else "",
                                tag + "_dt_ns": (("%g" % b["dt"]) if b["dt"] is not None else ("stability limit, %.4g" % b["step"] if b["step"] is not None else "stability limit, unknown")) if b else "",
                                tag + "_dof": int(b["dof"]) if (b and b["dof"]) else "", tag + "_err_pct": ("%.4g" % (b["err"] * 100)) if b else "",
                                tag + "_solve_s": ("%.4g" % b["solve"]) if b else "", tag + "_wall_s": ("%.4g" % b["wall"]) if (b and b["wall"] is not None) else "",
                                tag + "_peak_ws_mib": b["mem"] if b else "", tag + "_runs": b["n"] if b else ""})
                row["leanest_note"] = ("%d configurations within %.0f MiB of the lowest peak count as tied; the fastest of them is shown" % (len(tied), tol)) if lean else ""
            else:
                best = min(pts, key=lambda p: p["err"])
                row["state"] = "not reached: best %s at %s" % (pct(best["err"]), best["case"])
                row["margin_check"] = ""
            if mid in IMPLICIT:
                mine = {(p["h"], p["dt"]) for p in pts}
                gap = sorted({(p["h"], p["dt"]) for p in imp if p["mid"] != mid and p["err"] <= eps and (p["h"], p["dt"]) not in mine}, reverse=True)
                row["not_run_but_met_by_another_implicit_solver"] = "; ".join("h %g mm, dt %g ns" % hd for hd in gap)
            val, note = ladder_estimate(ladder(cands, mid), eps)
            row["ladder_estimate_solve_s"] = ("%.4g" % val) if val is not None else ""
            row["ladder_estimate_note"] = note
            rows.append(row)
    return rows


def fit_error_model(points):
    """Two-term hypothesis E = |a dt^2 - b h^p|: the time integrator's lag against the consistent-mass mesh
    lead, with opposite signs. Searched on a grid of p and r = b/a, so the sign of every term follows from r
    (no sign pattern is missed and the order of the points does not matter); a is a closed-form least-squares
    scale in relative terms. Baselines without cancellation: the best constant, a dt^2, b h^p, and
    a dt^2 + b h^p with a, b >= 0. The hypothesis is accepted only if no optimum sits on the edge of the grid,
    its rms relative residual is below 5 %, and its leave-one-out prediction error is less than half that of
    the best baseline. points: (h mm, dt ns, err)."""
    pts = [x for x in points if 0 < x[2] < MODEL_MAX_ERR]
    n = len(pts)
    if n < 5:
        return None
    H = np.array([x[0] for x in pts]) / 0.25
    D = np.array([x[1] for x in pts]) / 31.25
    E = np.array([x[2] for x in pts])
    PG = np.arange(0.5, 8.0001, 0.05)
    RG = np.logspace(-6, 6, 1201)

    def rel_rms(model, e):
        return float(np.sqrt(np.mean(((model - e) / e) ** 2)))

    def scale(g, e):
        w = g / e
        den = float((w * w).sum())
        return float(w.sum()) / den if den > 0 else 0.0

    def fit_cancel(idx):
        d2, e, best = D[idx] ** 2, E[idx], None
        for pe in PG:
            hp = H[idx] ** pe
            G = np.abs(d2[None, :] - RG[:, None] * hp[None, :])
            W = G / e[None, :]
            den = (W * W).sum(axis=1)
            a = np.where(den > 0, W.sum(axis=1) / np.where(den > 0, den, 1.0), 0.0)
            res = np.sqrt(np.mean(((a[:, None] * G - e[None, :]) / e[None, :]) ** 2, axis=1))
            k = int(np.argmin(res))
            if best is None or res[k] < best[0]:
                best = (float(res[k]), float(pe), float(RG[k]), float(a[k]))
        edge = best[1] <= PG[0] + 1e-9 or best[1] >= PG[-1] - 1e-9 or best[2] <= RG[0] * 1.0001 or best[2] >= RG[-1] / 1.0001
        # local refinement around the grid optimum: p to 0.002, r to about 0.05 %
        for pe in np.linspace(best[1] - 0.05, best[1] + 0.05, 51):
            hp = H[idx] ** pe
            rr = np.logspace(math.log10(best[2]) - 0.012, math.log10(best[2]) + 0.012, 49)
            G = np.abs(d2[None, :] - rr[:, None] * hp[None, :])
            W = G / e[None, :]
            den = (W * W).sum(axis=1)
            a = np.where(den > 0, W.sum(axis=1) / np.where(den > 0, den, 1.0), 0.0)
            res = np.sqrt(np.mean(((a[:, None] * G - e[None, :]) / e[None, :]) ** 2, axis=1))
            k = int(np.argmin(res))
            if res[k] < best[0]:
                best = (float(res[k]), float(pe), float(rr[k]), float(a[k]))
        rms, pe, r, a = best
        return {"rms": rms, "p": pe, "a": a, "b": a * r, "edge": edge}

    def fit_baselines(idx):
        e, d2, out = E[idx], D[idx] ** 2, {}
        c = float((1 / e).sum() / (1 / e ** 2).sum())
        out["constant"] = (rel_rms(np.full_like(e, c), e), lambda h, d, c=c: c)
        a = scale(d2, e)
        out["a dt^2"] = (rel_rms(a * d2, e), lambda h, d, a=a: a * d ** 2)
        best_b, best_add = None, None
        for pe in PG:
            hp = H[idx] ** pe
            b = scale(hp, e)
            r1 = rel_rms(b * hp, e)
            if best_b is None or r1 < best_b[0]:
                best_b = (r1, lambda h, d, b=b, pe=pe: b * h ** pe)
            sol = np.linalg.lstsq(np.column_stack([d2 / e, hp / e]), np.ones_like(e), rcond=None)[0]
            if sol[0] >= 0 and sol[1] >= 0:
                r2 = rel_rms(sol[0] * d2 + sol[1] * hp, e)
                if best_add is None or r2 < best_add[0]:
                    best_add = (r2, lambda h, d, a=float(sol[0]), b=float(sol[1]), pe=pe: a * d ** 2 + b * h ** pe)
        out["b h^p"] = best_b
        # with a, b >= 0 the additive model's optimum is either interior or one of the two one-term models
        add = min([x for x in (best_add, out["a dt^2"], out["b h^p"]) if x], key=lambda x: x[0])
        out["a dt^2 + b h^p"] = add
        return out

    allp = np.arange(n)
    full = fit_cancel(allp)
    base = fit_baselines(allp)
    loo_c, loo_b, loo_p = [], {k: [] for k in base}, []
    for i in range(n):
        rest = np.array([j for j in range(n) if j != i])
        f = fit_cancel(rest)
        loo_p.append(f["p"])
        loo_c.append((abs(f["a"] * D[i] ** 2 - f["b"] * H[i] ** f["p"]) - E[i]) / E[i])
        for k, (_, fn) in fit_baselines(rest).items():
            loo_b[k].append((fn(H[i], D[i]) - E[i]) / E[i])
    loo_rms_c = float(np.sqrt(np.mean(np.square(loo_c))))
    loo_rms_b = {k: float(np.sqrt(np.mean(np.square(v)))) for k, v in loo_b.items()}
    best_base = min(loo_rms_b, key=loo_rms_b.get)
    edge_loo = any(pe <= PG[0] + 1e-9 or pe >= PG[-1] - 1e-9 for pe in loo_p)
    ok = (not full["edge"]) and (not edge_loo) and full["rms"] < 0.05 and loo_rms_c < 0.5 * loo_rms_b[best_base]
    if full["edge"] or edge_loo:
        why = "an optimum lies on the edge of the searched grid"
    elif full["rms"] >= 0.05:
        why = "rms relative residual %.2g %% is too large" % (full["rms"] * 100)
    elif not ok:
        why = "its leave-one-out prediction error (%.2g %%) is not clearly below that of %s (%.2g %%)" % (loo_rms_c * 100, best_base, loo_rms_b[best_base] * 100)
    else:
        why = ""
    a, b, pe = full["a"], full["b"], full["p"]
    rows = [{"h_mm": x[0], "dt_ns": x[1], "measured_pct": "%.4g" % (x[2] * 100),
             "model_pct": "%.4g" % (abs(a * (x[1] / 31.25) ** 2 - b * (x[0] / 0.25) ** pe) * 100),
             "temporal_term_pct": "%.3g" % (a * (x[1] / 31.25) ** 2 * 100), "spatial_term_pct": "%.3g" % (b * (x[0] / 0.25) ** pe * 100)}
            for x in pts]
    return {"ok": ok, "n": n, "p": pe, "p_range": (min(loo_p), max(loo_p)), "a": a, "b": b, "rms": full["rms"], "loo_rms": loo_rms_c,
            "base_rms": {k: v[0] for k, v in base.items()}, "base_loo": loo_rms_b, "best_base": best_base, "rows": rows, "why": why}


def read_signal(out, case):
    path = os.path.join(out, "signals", case + ".csv")
    if not os.path.exists(path):
        return None
    return np.loadtxt(path, delimiter=",", skiprows=1)


def envelope(x):
    n = len(x)
    w = np.zeros(n)
    w[0] = 1
    if n % 2 == 0:
        w[n // 2] = 1
        w[1:n // 2] = 2
    else:
        w[1:(n + 1) // 2] = 2
    return np.abs(np.fft.ifft(np.fft.fft(x) * w))


def notch_transmission(out, data):
    """For every discretisation run on both 2D plates: transmitted A0 packet at the far receiver (vertical
    channel, 55-100 us, tapered), notched against pristine of the SAME discretisation. A converged method
    gives the same amplitude ratio whatever its mesh; the size of the elements at the notch corners is
    min(h, 1 mm) along the plate and min(h, 0.5 mm) through the thickness."""
    by = {}
    for p in data:
        if p["valid"] and p["kind"] == "benchmark" and p["set"] in ("2d_notched", "2d_pristine"):
            by.setdefault((p["mid"], p["h"], p["dt"]), {})[p["set"]] = p
    rows = []
    for (mid, h, dt), g in by.items():
        if "2d_notched" not in g or "2d_pristine" not in g:
            continue
        a, b = read_signal(out, g["2d_notched"]["case"]), read_signal(out, g["2d_pristine"]["case"])
        if a is None or b is None or a.shape != b.shape:
            continue
        t = a[:, 0]
        win = np.zeros_like(t)
        m = (t >= 55e-6) & (t <= 100e-6)
        win[m] = np.clip(np.sin(np.pi * (t[m] - 55e-6) / 45e-6), 0.0, None) ** 0.5
        ya, yb = a[:, 3] * win, b[:, 3] * win
        rows.append({"method": mid, "h_mm": h, "dt_ns": dt if dt is not None else "", "corner_element_mm": "%g x %g" % (min(h, 1.0), min(h, 0.5)),
                     "notched_case": g["2d_notched"]["case"], "pristine_case": g["2d_pristine"]["case"],
                     "pristine_twin_diff_pct": ("0" if g["2d_pristine"]["is_ref"] else
                                                ("%.4g" % (g["2d_pristine"]["err"] * 100) if g["2d_pristine"]["err"] is not None else "")),
                     "amplitude_ratio": round(float(envelope(ya).max() / envelope(yb).max()), 5)})
    rows.sort(key=lambda r: (ORDER.index(r["method"]) if r["method"] in ORDER else 99, -r["h_mm"], -(r["dt_ns"] or 0)))
    return rows


def time_corrected_check(out, data, set_name, ref_name):
    """Cross-check of a reference by the implicit family with its time error removed: the finest implicit run plus
    (u(dt) - u(2 dt)) / 3 taken from the finest mesh that has both steps (order 2; assumes the time error does not
    depend on the mesh). Returns None when the runs needed do not exist."""
    imp = [p for p in data if p["valid"] and p["kind"] == "benchmark" and p["set"] == set_name and p["key"] in IMPLICIT and p["dt"] and not p["variant"]]
    if not imp or not ref_name:
        return None
    by = {}
    for p in imp:
        g = by.setdefault((p["h"], p["dt"]), p)
        if p["key"] == "direct" and g["key"] != "direct":
            by[(p["h"], p["dt"])] = p
    hmin = min(h for h, _ in by)
    dtm = min(dt for h, dt in by if h == hmin)
    pair = sorted(h for h, dt in by if abs(dt - dtm) < 1e-9 and (h, 2 * dtm) in by)
    if not pair:
        return None
    hc = pair[0]
    f, a, b, r = (read_signal(out, c) for c in (by[(hmin, dtm)]["case"], by[(hc, 2 * dtm)]["case"], by[(hc, dtm)]["case"], ref_name))
    if any(x is None for x in (f, a, b, r)) or not (f.shape == a.shape == b.shape == r.shape):
        return None
    corr = (b[:, 1:] - a[:, 1:]) / 3.0
    d = float(np.linalg.norm(f[:, 1:] + corr - r[:, 1:]) / np.linalg.norm(r[:, 1:]))
    return {"case": by[(hmin, dtm)]["case"], "raw": by[(hmin, dtm)]["err"], "corrected": d, "dt": dtm, "from_h": hc, "h": hmin}


def mesh_error_lower_bounds(out, cands, ref_name):
    """Lower bound on each implicit mesh's error without its time error, from the triangle inequality: if T(dt) is the
    time error at step dt and E(dt) the difference from the reference, the mesh's own error is at least T(dt) - E(dt),
    for every dt run on that mesh. T is estimated at order 2 from the difference to the smallest step on the same mesh,
    T(dt) = D dt^2 / (dt^2 - dt_min^2), as in temporal_self. That estimate holds only where the time error behaves at order 2,
    and the bound is a small difference of two large numbers at a large step, so a step is used only if its observed order
    with the next two smaller steps on the mesh is 2 within TIME_ORDER_TOL; the second-smallest step, which has no such
    triple, is used unchecked. Returns {h: (bound, dt, T, E)} for meshes with two or more steps; fractions, not per cent."""
    refsig = read_signal(out, ref_name) if ref_name else None
    if refsig is None:
        return {}
    grid = {}
    for p in cands:
        if p["mid"] in IMPLICIT and p["dt"] is not None:
            g = grid.get((p["h"], p["dt"]))
            if g is None or (p["mid"] == "direct" and g["mid"] != "direct"):
                grid[(p["h"], p["dt"])] = p
    bounds = {}
    for h in sorted({h for h, _ in grid}):
        ser = sorted(((dt, grid[(h, dt)]) for hh, dt in grid if hh == h), key=lambda x: -x[0])
        if len(ser) < 2:
            continue
        dtm = ser[-1][0]
        sig = {dt: read_signal(out, p["case"]) for dt, p in ser}
        finest = sig[dtm]
        if finest is None or finest.shape != refsig.shape:
            continue
        best = None
        for i, (dt0, p0) in enumerate(ser[:-1]):
            s0 = sig[dt0]
            if s0 is None or s0.shape != finest.shape:
                continue
            if i + 2 < len(ser):
                (dt1, _), (dt2, _) = ser[i + 1], ser[i + 2]
                s1, s2 = sig[dt1], sig[dt2]
                if s1 is None or s2 is None or abs(dt0 / dt1 - dt1 / dt2) > 1e-6 * (dt0 / dt1):
                    continue
                n12 = float(np.linalg.norm(s1[:, 1:] - s2[:, 1:]))
                if n12 <= 0 or abs(math.log(float(np.linalg.norm(s0[:, 1:] - s1[:, 1:])) / n12) / math.log(dt0 / dt1) - 2.0) > TIME_ORDER_TOL:
                    continue
            d = float(np.sqrt(((s0[:, 1:] - finest[:, 1:]) ** 2).sum() / (refsig[:, 1:] ** 2).sum()))
            t = d * dt0 ** 2 / (dt0 ** 2 - dtm ** 2)
            if best is None or t - p0["err"] > best[0]:
                best = (t - p0["err"], dt0, t, p0["err"])
        if best is not None:
            bounds[h] = best
    return bounds


def error_split(out, cands, ref_name):
    """Each implicit run's difference split into a mesh part and a time part. On every implicit mesh with two or more
    steps, the two smallest steps dt_f < dt_c give that mesh's time-converged solution at order 2,
    u_mesh = u_f + (u_f - u_c) / ((dt_c / dt_f)^2 - 1). The mesh part is |u_mesh - reference| and a run's time part is
    |u - u_mesh|, both relative to the reference's norm. By the triangle inequality the run's difference is at most their
    sum whatever the signs, so a sum within the target means the run meets it without help from cancelling errors.
    Returns ({h: (mesh part, dt_c, dt_f)}, {case: (mesh part, time part)}), fractions, not per cent."""
    refsig = read_signal(out, ref_name) if ref_name else None
    if refsig is None:
        return {}, {}
    grid = {}
    for p in cands:
        if p["mid"] in IMPLICIT and p["dt"] is not None:
            g = grid.get((p["h"], p["dt"]))
            if g is None or (p["mid"] == "direct" and g["mid"] != "direct"):
                grid[(p["h"], p["dt"])] = p
    nref = float(np.linalg.norm(refsig[:, 1:]))
    meshes, runs = {}, {}
    for h in sorted({h for h, _ in grid}):
        steps = sorted(dt for hh, dt in grid if hh == h)
        if len(steps) < 2:
            continue
        dtf, dtc = steps[0], steps[1]
        uf, uc = read_signal(out, grid[(h, dtf)]["case"]), read_signal(out, grid[(h, dtc)]["case"])
        if uf is None or uc is None or not (uf.shape == uc.shape == refsig.shape):
            continue
        um = uf[:, 1:] + (uf[:, 1:] - uc[:, 1:]) / ((dtc / dtf) ** 2 - 1.0)
        s = float(np.linalg.norm(um - refsig[:, 1:])) / nref
        meshes[h] = (s, dtc, dtf)
        for p in cands:
            if p["mid"] in IMPLICIT and p["dt"] is not None and p["h"] == h:
                u = read_signal(out, p["case"])
                if u is not None and u.shape == refsig.shape:
                    runs[p["case"]] = (s, float(np.linalg.norm(u[:, 1:] - um)) / nref)
    return meshes, runs


def style(ax, xlabel, ylabel):
    ax.set_xlabel(xlabel, color=TEXT)
    ax.set_ylabel(ylabel, color=TEXT)
    ax.grid(True, which="major", color=GRID, lw=0.8)
    ax.grid(True, which="minor", color=GRID, lw=0.4, alpha=0.6)
    for s in ax.spines.values():
        s.set_color("#bdbdbd")
    ax.tick_params(colors=TEXT2, which="both")
    ax.set_axisbelow(True)


def nice_log(ax, which):
    """Plain-number ticks at 1, 2, 5 x 10^k (or 1 x 10^k on wide ranges) on a log axis."""
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullFormatter
    lo, hi = ax.get_xlim() if which == "x" else ax.get_ylim()
    lo, hi = min(lo, hi), max(lo, hi)
    if lo <= 0:
        return
    span = math.log10(hi / lo)
    mult = (1, 2, 5) if span <= 3.5 else (1,)
    ticks = [m * 10 ** k for k in range(int(math.floor(math.log10(lo))) - 1, int(math.ceil(math.log10(hi))) + 1)
             for m in mult if lo <= m * 10 ** k <= hi]
    axis = ax.xaxis if which == "x" else ax.yaxis
    axis.set_major_locator(FixedLocator(ticks))
    axis.set_major_formatter(FuncFormatter(lambda v, _: "%g" % v))
    axis.set_minor_formatter(NullFormatter())


def plain_ticks(ax, values, which="x"):
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
    vals = sorted(set(values))
    axis = ax.xaxis if which == "x" else ax.yaxis
    axis.set_major_locator(FixedLocator(vals))
    axis.set_major_formatter(FuncFormatter(lambda v, _: "%g" % v))
    axis.set_minor_locator(NullLocator())


def floor_band(ax, floor):
    """Shade the part of an error axis below the reference's last change."""
    lo, hi = ax.get_ylim()
    if floor and floor > lo:
        ax.axhspan(lo, min(floor, hi), color="#f0f0f0", zorder=0)
        ax.axhline(floor, color=NEUTRAL, lw=0.8, ls=(0, (4, 3)), zorder=1)
        ax.annotate("reference's last refinement change", (ax.get_xlim()[0], floor), xytext=(4, -9), textcoords="offset points",
                    fontsize=7, color=TEXT2)
        ax.set_ylim(lo, hi)


def legend_outside(ax):
    ax.legend(fontsize=7, frameon=False, loc="upper left", bbox_to_anchor=(1.01, 1.0))


def write_csv(path, rows, fields=None):
    if not rows and not fields:
        return
    if not fields:
        fields = []
        for r in rows:
            for k in r:
                if k not in fields:
                    fields.append(k)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def md_table(rows, cols):
    lines = ["| " + " | ".join(c[1] for c in cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    for r in rows:
        lines.append("| " + " | ".join(str(r.get(c[0], "")).replace("|", "/") for c in cols) + " |")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Analyse the collected Lamb-plate runs.")
    ap.add_argument("--out", default=DEFAULT_OUT, help="folder written by collect.py; outputs go there too")
    out = os.path.realpath(os.path.abspath(ap.parse_args().out))

    def inside(path, folder):
        a, b = os.path.normcase(os.path.realpath(path)), os.path.normcase(os.path.realpath(folder))
        try:
            return os.path.commonpath([a, b]) == b
        except ValueError:
            return False

    if inside(out, RUNS) or inside(out, OLD_RESULTS):
        sys.exit("refusing to write into runs/ or results/")
    if not os.path.exists(os.path.join(out, "summary.csv")):
        sys.exit("no summary.csv in %s: run collect.py first" % out)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "axes.titlesize": 10, "figure.dpi": 130})
    data, refs = load(out)
    tmp = os.path.join(out, "_analyze_tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    T = lambda name: os.path.join(tmp, name)

    md = ["# Solver comparison on the Lamb-wave plate: analysis", "",
          "Generated by analyze.py from summary.csv and reference_report.csv (collect.py).", "",
          "All runs: COMSOL Multiphysics 6.4 (build 429) in batch mode on one PC (Intel Core i7-14700, 20 cores, 28 threads, "
          "64 GB), COMSOL's default of 14 threads unless stated. The numbers describe these COMSOL configurations on this machine, "
          "not the numerical methods in general. Signals: velocity at two top-surface points; 2D 100 us and 1601 samples, "
          "3D 50 us and 801 samples.", "",
          "Error = relative L2 difference from a numerical reference, pooled over the four receiver channels, written as a fraction "
          "(0.01) or in per cent (1 %). It is not an error against an exact solution. Times are single runs unless stated; repeated "
          "configurations differ by up to about 11 % (Timing repeatability), so smaller time differences are not rankings. "
          "Memory is the peak working set of the whole COMSOL process (runtime, JVM, model, mesh and solver), in MiB; it is not matrix "
          "storage. GPU memory is a device-wide estimate.", ""]

    has_runs = {p["key"] for p in data if p["valid"] and p["kind"] == "benchmark"}
    methods_rows = [dict(zip(("method", "label", "formulation", "time_integration", "element", "integration_rule", "mass_matrix",
                              "linear_system", "preconditioner", "operator_storage", "status"),
                             (k, METHODS[k][0]) + FACTS[k][:-1] + ("run" if k in has_runs else ("no runs yet" if FACTS[k][-1] == "run" else FACTS[k][-1]),)))
                    for k in ORDER]
    write_csv(T("methods.csv"), methods_rows)
    md += ["## What each method is", "",
           "Matrix-free is a way to apply the operator, not a time integrator: the matrix-free runs are implicit generalized-alpha. "
           "The explicit linear runs use the Explicit Dynamics interface, whose default integration rule (reduced, per the COMSOL 6.4 "
           "manual) was not recorded by the runs.", "",
           md_table(methods_rows, [("method", "key"), ("formulation", "formulation"), ("time_integration", "time integration"),
                                   ("element", "element"), ("integration_rule", "integration"), ("mass_matrix", "mass matrix"),
                                   ("linear_system", "linear system"), ("preconditioner", "preconditioner"),
                                   ("operator_storage", "operator storage"), ("status", "status")]), ""]

    md += ["## Numerical references and how far they can be trusted", "",
           "Status: credible = the last refinement step changed the reference by less than 1e-3 and another family agrees within 1 %; "
           "self-consistent only = the first holds, the second does not (yet); not established = the reference still changed by more than "
           "1e-3 at its last refinement step. The last change is the size of that step, not a bound on the reference's error.", ""]
    for s, title in SETS:
        r = refs.get(s)
        if r:
            md.append("- %s, %s: **%s**. Last change %s (%s). Ladder: %s. Closest run of another family: %s." % (
                title, r["reference"], r["status"], pct(r["last"]), r.get("last_change_kind", ""), r.get("ladder", "") or "none",
                r.get("closest_other_family", "").split(" | ")[0] or "none"))
            tc = time_corrected_check(out, data, s, r["reference"])
            if tc:
                where = ("on the same h = %g mm mesh" % tc["from_h"] if abs(tc["from_h"] - tc["h"]) < 1e-12 else
                         "on the h = %g mm mesh, assuming the time error does not depend on the mesh" % tc["from_h"])
                md.append("  Cross-check: the finest implicit run %s differs from the reference by %s; with its time error removed (estimated "
                          "%s from dt %g and %g ns, order 2) it differs by %s. The raw figure includes cancelling time and mesh errors." % (
                              tc["case"], pct(tc["raw"]), where, 2 * tc["dt"], tc["dt"], pct(tc["corrected"])))
    md.append("")

    nt = notch_transmission(out, data)
    if nt:
        write_csv(T("notch_transmission.csv"), nt)
        fig, ax = plt.subplots(figsize=(8.6, 4.4))
        resolved = [r for r in nt if fl(r["pristine_twin_diff_pct"]) is not None and fl(r["pristine_twin_diff_pct"]) < 30.0]
        for mid in [m for m in ORDER if any(r["method"] == m for r in resolved)]:
            if mid in IMPLICIT and mid != "direct":
                continue                                  # the implicit solvers give the same signals; MUMPS stands for them
            col, mk, ls = look(mid)
            pts = sorted((r for r in resolved if r["method"] == mid and (mid not in IMPLICIT or abs(r["dt_ns"] - DIAG_DT.get(r["h_mm"], -1)) < 1e-9)),
                         key=lambda r: -r["h_mm"])
            if pts:
                ax.plot([min(r["h_mm"], 1.0) for r in pts], [r["amplitude_ratio"] for r in pts], color=col, lw=1.4, ls=ls, marker=mk, ms=6.5,
                        mec="white", mew=0.8, label=("Implicit generalized-alpha (all linear solvers)" if mid == "direct" else label(mid)), zorder=3)
                for r in pts:
                    if r["h_mm"] > 1.0:
                        ax.annotate("h %g" % r["h_mm"], (1.0, r["amplitude_ratio"]), xytext=(6, -3), textcoords="offset points", fontsize=7, color=TEXT2)
        ax.set_xscale("log")
        plain_ticks(ax, [min(r["h_mm"], 1.0) for r in resolved])
        ax.invert_xaxis()
        style(ax, "element size at the notch corners along the plate [mm] (through the thickness: min(h, 0.5 mm))",
              "transmitted A0 amplitude, notched / pristine")
        ax.set_title("Transmission through the notch at the far receiver\n(left out: runs whose pristine twin is 30 % or more from the reference)",
                     color=TEXT, fontsize=9)
        legend_outside(ax)
        fig.tight_layout()
        fig.savefig(T("fig_notch_transmission.png"))
        plt.close(fig)
        fam = {}
        for r in nt:
            fam.setdefault(r["method"], []).append(r)
        md += ["### Notch transmission: an independent check of the notched reference", "",
               "Transmitted A0 amplitude at the far receiver, notched run divided by the pristine run of the same discretisation "
               "(notch_transmission.csv, fig_notch_transmission.png). Elements at the notch corners are min(h, 1 mm) along the plate "
               "and min(h, 0.5 mm) through the thickness:", ""]
        for mid, rr in fam.items():
            rr = sorted(rr, key=lambda r: (-r["h_mm"], -(r["dt_ns"] or 0)))
            md.append("- %s: %s" % (label(mid), ", ".join("h %g mm%s: %.4f%s" % (
                r["h_mm"], (" dt %g ns" % r["dt_ns"]) if r["dt_ns"] != "" else "", r["amplitude_ratio"],
                " (packet not resolved: pristine twin %s %% from the reference)" % r["pristine_twin_diff_pct"]
                if (fl(r["pristine_twin_diff_pct"]) or 0) >= 30 else "") for r in rr)))
        coarse_dg = sorted((r for r in nt if r["method"] == "dg4" and r["h_mm"] >= 1.0), key=lambda r: -r["h_mm"])
        md += ["", "Ratios use a tapered window over 55-100 us (sine to the power 0.5) and the Hilbert envelope. Where the implicit "
               "and the explicit linear families agree with each other but the dG levels still move, the dG reference is the least "
               "resolved run at the notch, and differences measured against it on the notched plate are mostly its own error."
               + ((" At h = %s mm the element under the notch is the same (1 x 0.5 mm) while the elements beside the notch shrink; the "
                   "dG ratios there are %s. So the element under the notch alone does not decide the dG value; the data fit "
                   "under-resolution at the notch without showing which elements control it." % (
                       ", ".join("%g" % r["h_mm"] for r in coarse_dg), ", ".join("%.4f" % r["amplitude_ratio"] for r in coarse_dg)))
                  if len(coarse_dg) > 1 else "") +
               " Whether the corner singularity is the mechanism is a hypothesis, to be tested with corner-graded meshes.", ""]

    for set_name, title in SETS:
        cands = groups(data, set_name)
        if not cands:
            continue
        ref = refs.get(set_name)
        floor = ref["last"] if ref else None
        rstat = ref["status"] if ref else "unknown"
        ref_txt = ref["reference"] if ref else "none"
        no_err = [p for p in data if p["valid"] and p["kind"] == "benchmark" and p["set"] == set_name and not p["is_ref"] and p["err"] is None]
        cands = [p for p in cands if p["err"] is not None]
        if not cands:
            md += ["## %s" % title, "", "No valid configuration with a difference from a reference.", ""]
            continue
        print("=== %s: %d configurations, reference %s (%s, last change %s) ===" % (set_name, len(cands), ref_txt, rstat, pct(floor)))
        md += ["## %s" % title, "",
               "Reference %s, status **%s**, last refinement change %s. %d configurations with a difference; %d valid runs without one%s." % (
                   ref_txt, rstat, pct(floor), len(cands), len(no_err),
                   (" (" + "; ".join(sorted({p["case"] + ": " + p["err_note"] for p in no_err})) + ")") if no_err else ""), ""]
        if rstat == "not established":
            md += ["The reference of this model is not established, so the tables below are differences from it and are not used "
                   "to rank methods.", ""]
        elif rstat == "self-consistent only":
            md += ["The reference agrees with its own coarser runs, but no other family has come close to it yet; differences "
                   "below a few per cent are not confirmed independently.", ""]
        elif rstat == "unknown":
            md += ["The convergence of this model's reference is unknown (no coarser run of its family), so small differences "
                   "from it are not confirmed.", ""]

        # ---- best achieved ----
        mesh_lb = mesh_error_lower_bounds(out, cands, ref_txt) if rstat == "credible" else {}
        split_mesh, split = error_split(out, cands, ref_txt) if rstat == "credible" else ({}, {})
        rows = cost_at_error(cands, ref, mesh_lb, split)
        write_csv(T("cost_at_error_%s.csv" % set_name), rows)
        if split:
            write_csv(T("error_split_%s.csv" % set_name), [
                {"case": p["case"], "method": p["mid"], "h_mm": p["h"], "dt_ns": "%g" % p["dt"], "difference_pct": "%.4g" % (p["err"] * 100),
                 "mesh_part_pct": "%.4g" % (split[p["case"]][0] * 100), "time_part_pct": "%.4g" % (split[p["case"]][1] * 100),
                 "sum_pct": "%.4g" % (sum(split[p["case"]]) * 100), "solve_s": "%.4g" % p["solve"],
                 "mesh_part_from_dt_ns": "%g and %g" % split_mesh[p["h"]][1:]}
                for p in sorted((p for p in cands if p["case"] in split), key=lambda p: (-p["h"], -p["dt"], ORDER.index(p["mid"])))])
        print("fastest measured configuration with difference <= target, then the leanest within the memory scatter:")
        for r in rows:
            if r.get("fastest_case"):
                print("  %-8s %3g%%: %8s s %6s MiB %-24s %-9s | lean %6s MiB %8s s %-24s | %s" % (
                    short(r["method"]), r["target_pct"], r["fastest_solve_s"], r["fastest_peak_ws_mib"], r["fastest_case"], r["fastest_err_pct"] + "%",
                    r["leanest_peak_ws_mib"], r["leanest_solve_s"], r["leanest_case"], r["state"][:40]))
            else:
                print("  %-8s %3g%%: %s" % (short(r["method"]), r["target_pct"], r["state"]))
        tested = {}
        for p in cands:
            tested[p["mid"]] = tested.get(p["mid"], 0) + 1
        md += ["### Best achieved: fastest and leanest measured configuration", "",
               "Minimum over every valid (h, dt) that was run, not an interpolation. The methods were not sampled alike (configurations "
               "tested: %s), and a minimum favours the method sampled more. `state` says whether a cheaper tested run misses the target "
               "(bracketed) or the cheapest tested run already meets it (upper bound: a cheaper setting may exist). For implicit "
               "methods the column 'not run here' lists (h, dt) where another implicit linear solver meets the target but this method was "
               "not run; the implicit solvers give the same difference on the same (h, dt), so those entries are coverage gaps, not "
               "results. Leanest = the fastest among configurations within max(150 MiB, 10 %%) of the lowest peak working set: 2D "
               "peaks are dominated by COMSOL's own baseline; identical runs differ by up to about 80 MiB and runs on one mesh and "
               "solver by up to about 170 MiB. `relies on error cancellation`, for implicit entries: the same time step on a finer "
               "mesh misses the target, or (where the reference is credible) the mesh's own error is already above the target, by the "
               "lower bound time error minus difference at some step on that mesh (time error at order 2 from the same mesh's smallest "
               "step, at steps whose observed order with the next two smaller steps is 2 within 1 %%). Such an entry meets the target only because its time and mesh errors cancel, and another step on the same mesh "
               "may miss it. `fastest without cancellation` is the fastest entry that neither check flags. `fastest if the errors "
               "added` is stricter: each implicit run's difference is split into a mesh part, the difference of its mesh's "
               "time-converged solution (order-2 extrapolation from the mesh's two smallest steps), and a time part, its distance to "
               "that solution; the entry shown is the fastest whose two parts add up to no more than the target, so it meets the "
               "target whatever the signs of the two errors (error_split_<set>.csv lists every run). Explicit runs step at their "
               "stability limit, so their time error cannot be varied alone and they are not checked. `margin` = difference + "
               "reference's last change <= target. `ladder estimate` is the earlier interpolation along one refinement path, shown only "
               "for comparison."
               % ", ".join("%s %d" % (short(m), tested[m]) for m in method_order(cands)), "",
               md_table(rows, [("label", "method"), ("target_pct", "target %"), ("configs_meeting", "meet"), ("state", "state"),
                               ("fastest_case", "fastest case"), ("fastest_err_pct", "its difference %"), ("fastest_solve_s", "solve s"),
                               ("fastest_wall_s", "its wall s"), ("fastest_peak_ws_mib", "its peak MiB"), ("leanest_case", "leanest case"),
                               ("leanest_peak_ws_mib", "peak MiB"), ("leanest_solve_s", "its solve s"), ("margin_check", "margin"),
                               ("not_run_but_met_by_another_implicit_solver", "not run here, met by another implicit solver"),
                               ("rests_on_cancellation", "relies on error cancellation"),
                               ("fastest_without_cancellation_case", "fastest without cancellation"),
                               ("fastest_without_cancellation_solve_s", "its solve s"),
                               ("fastest_mesh_part_pct", "fastest: mesh part %"), ("fastest_time_part_pct", "time part %"),
                               ("fastest_if_errors_add_case", "fastest if the errors added"), ("fastest_if_errors_add_sum_pct", "its sum %"),
                               ("fastest_if_errors_add_solve_s", "its solve s"),
                               ("ladder_estimate_solve_s", "ladder estimate s"), ("timing_note", "timing")]), ""]
        if mesh_lb:
            md += ["Mesh error without the time error, lower bounds from the triangle inequality (implicit, by mesh): " +
                   "; ".join("h %g mm at least %s (dt %g ns: time error about %s, difference %s)" % (h, pct(b[0]), b[1], pct(b[2]), pct(b[3]))
                             for h, b in sorted(mesh_lb.items())) + ".", ""]
        if split_mesh:
            below = ["h %g mm" % h for h, s in sorted(split_mesh.items()) if h in mesh_lb and s[0] < mesh_lb[h][0]]
            hs = sorted(split_mesh)
            orders = ["%g to %g mm: %.3g" % (b, a, math.log(split_mesh[b][0] / split_mesh[a][0]) / math.log(b / a))
                      for a, b in zip(hs, hs[1:]) if split_mesh[a][0] > 0 and split_mesh[b][0] > 0]
            md += ["Mesh part of the difference, from each mesh's time-converged solution (implicit, order-2 extrapolation): " +
                   "; ".join("h %g mm %s (dt %g and %g ns)" % (h, pct(s[0]), s[1], s[2]) for h, s in sorted(split_mesh.items())) + ". " +
                   ("Below the lower bound above, so the order-2 assumption fails there: " + ", ".join(below) + "." if below
                    else "Every estimate lies at or above its lower bound, as it must if the time error is of order 2.") +
                   (" Observed order of the mesh part between neighbouring meshes, " + "; ".join(orders) + ". Only the 0.25 mm "
                    "mesh has three or more steps to confirm order 2 in time; the other meshes assume it." if orders else ""), ""]
        dist = sorted({p["case"] for p in cands if p["case"] in DISTURBED})
        if dist:
            md += ["Timing disturbed by other work on the machine, to be repeated before use: " +
                   "; ".join("%s (%s)" % (c, DISTURBED[c]) for c in dist) + ".", ""]
        wall_swaps = [r for r in rows if r.get("fastest_case") and r["fastest_wall_case"] != r["fastest_case"]]
        if wall_swaps:
            md += ["By wall time (start-up and model building included) the fastest configuration changes in: " +
                   "; ".join("%s at %g %%: %s" % (short(r["method"]), r["target_pct"], r["fastest_wall_case"]) for r in wall_swaps) + ".", ""]

        # ---- Pareto fronts ----
        prow, fronts = [], {}
        for xk in ("solve", "wall", "mem"):
            fronts[xk] = {mid: {p["case"] for p in pareto([q for q in cands if q["mid"] == mid], xk)} for mid in method_order(cands)}
            fronts[xk]["*"] = {p["case"] for p in pareto(cands, xk)}
        for p in sorted(cands, key=lambda p: (ORDER.index(p["mid"]) if p["mid"] in ORDER else 99, -p["h"], -(p["dt"] or 0))):
            prow.append({"case": p["case"], "method": p["mid"], "h_mm": p["h"], "dt_ns": p["dt"] if p["dt"] is not None else "",
                         "stepsize_ns": p["step"], "dof": int(p["dof"]) if p["dof"] else "", "diff_pct": "%.4g" % (p["err"] * 100),
                         "below_reference_resolution": "" if floor is None else int(p["err"] < FLOOR_FACTOR * floor),
                         "solve_s": "%.4g" % p["solve"], "wall_s": ("%.4g" % p["wall"]) if p["wall"] is not None else "",
                         "peak_ws_mib": ("%.5g" % p["mem"]) if p["mem"] is not None else "", "runs": p["n"],
                         "timing_note": "; ".join(x for x in (p.get("disturbed"), p.get("possibly_disturbed")) if x),
                         **{"front_%s_method" % xk: int(p["case"] in fronts[xk][p["mid"]]) for xk in ("solve", "wall", "mem")},
                         **{"front_%s_all" % xk: int(p["case"] in fronts[xk]["*"]) for xk in ("solve", "wall", "mem")}})
        write_csv(T("pareto_%s.csv" % set_name), prow)
        for xk, fname, xl in (("solve", "solve_time", "study run time [s] (median where a configuration was repeated)"),
                              ("wall", "wall_time", "wall time of the COMSOL batch process [s]"),
                              ("mem", "memory", "peak working set of the COMSOL process [MiB] (runtime and JVM included)")):
            fig, ax = plt.subplots(figsize=(8.8, 4.8))
            for mid in method_order(cands):
                col, mk, ls = look(mid)
                pts = [p for p in cands if p["mid"] == mid and p[xk] is not None]
                if not pts:
                    continue
                ax.plot([p[xk] for p in pts], [p["err"] for p in pts], ls="none", marker=mk, ms=5.5, mfc="white", mec=col, mew=1.0, zorder=2)
                fr = pareto(pts, xk)
                if fr:
                    ax.plot([p[xk] for p in fr], [p["err"] for p in fr], color=col, lw=1.4, ls=ls, marker=mk, ms=6.5, mec="white", mew=0.8,
                            drawstyle="steps-post", label=label(mid), zorder=3)
            ax.set_xscale("log")
            ax.set_yscale("log")
            style(ax, xl, "relative L2 difference from the reference (fraction)")
            nice_log(ax, "x")
            floor_band(ax, floor)
            ax.set_title("%s: difference from %s against %s\nopen: every configuration; stepped line: front of each method" % (
                title, ref_txt, {"solve": "study run time", "wall": "wall time", "mem": "memory"}[xk]), color=TEXT, fontsize=9)
            legend_outside(ax)
            fig.tight_layout()
            fig.savefig(T("fig_pareto_%s_%s.png" % (fname, set_name)))
            plt.close(fig)
        best_all = sorted((p for p in cands if p["case"] in fronts["solve"]["*"]), key=lambda p: p["solve"])
        near = []
        for a, b in zip(best_all, best_all[1:]):
            if b["solve"] <= a["solve"] * (1 + TIME_TIE):
                near.append("%s and %s" % (a["case"], b["case"]))
        print("overall front, difference against study run time: " + ", ".join("%s (%s, %.3g s)" % (p["case"], pct(p["err"]), p["solve"]) for p in best_all))
        md += ["### Pareto fronts", "",
               "fig_pareto_solve_time, fig_pareto_wall_time and fig_pareto_memory show every measured configuration and the "
               "non-dominated ones; differences within 0.1 % (relative) count as equal, and differences of 100 % or more are left out. "
               "Overall front for study run time: " + ", ".join("%s (%s, %.3g s)" % (p["case"], pct(p["err"]), p["solve"]) for p in best_all) + "." +
               ((" Neighbours on the front within 10 %% in time, so their order is not resolved by single runs: %s." % "; ".join(near)) if near else "") +
               ((" Points below %g x the reference's last change are not resolved by the reference." % FLOOR_FACTOR) if floor else ""), ""]
        if set_name.startswith("2d"):
            md += ["2D memory: the peak working set is dominated by COMSOL's baseline (the dG interface starts about 200 MiB lower than "
                   "Solid Mechanics), so the memory figure and the leanest column do not separate solvers in 2D.", ""]

        # ---- solve time against memory at a fixed accuracy ----
        fig, axes = plt.subplots(1, len(TARGETS), figsize=(12.5, 4.2), sharex=True, sharey=True)
        for ax, eps in zip(axes, TARGETS):
            ok = [p for p in cands if p["err"] <= eps and p["mem"] is not None]
            for mid in method_order(ok):
                col, mk, ls = look(mid)
                pts = [p for p in ok if p["mid"] == mid]
                ax.plot([p["solve"] for p in pts], [p["mem"] for p in pts], ls="none", marker=mk, ms=6.5, mfc=col, mec="white", mew=0.8,
                        label=label(mid), zorder=3)
            fr = pareto(ok, "solve", "mem", ymax=float("inf"), tie=0.0)
            if fr:
                ax.step([p["solve"] for p in fr], [p["mem"] for p in fr], where="post", color=NEUTRAL, lw=1.0, zorder=2)
            else:
                ax.text(0.5, 0.5, "no measured configuration\nmeets this target", transform=ax.transAxes, ha="center", va="center", fontsize=8, color=TEXT2)
            ax.set_xscale("log")
            ax.set_yscale("log")
            style(ax, "study run time [s]", "peak working set [MiB]" if ax is axes[0] else "")
            cert = ""
            if rstat == "not established":
                cert = "\n(reference not established)"
            elif rstat in ("self-consistent only", "unknown"):
                cert = "\n(reference not confirmed by another family)"
            elif floor is not None and eps < FLOOR_FACTOR * floor:
                cert = "\n(below the reference's resolution)"
            ax.set_title("difference <= %g %%: %d configuration%s%s" % (eps * 100, len(ok), "" if len(ok) == 1 else "s", cert), color=TEXT, fontsize=9)
        for ax in axes:
            nice_log(ax, "x")
            nice_log(ax, "y")
        handles, labels_ = [], []
        for ax in axes:
            for hh, ll in zip(*ax.get_legend_handles_labels()):
                if ll not in labels_:
                    handles.append(hh)
                    labels_.append(ll)
        if handles:
            fig.legend(handles, labels_, fontsize=7, frameon=False, loc="lower center", ncol=min(4, len(labels_)))
        fig.suptitle("%s: study run time against host memory among configurations that meet a target (grey: non-dominated; "
                     "cuDSS also uses GPU memory)" % title, color=TEXT, fontsize=10)
        fig.tight_layout(rect=(0, 0.10, 1, 0.95))
        fig.savefig(T("fig_time_vs_memory_at_accuracy_%s.png" % set_name))
        plt.close(fig)

        # ---- refinement ladders: what changed between levels is recorded ----
        conv = []
        fig, ax = plt.subplots(figsize=(8.8, 4.6))
        rep_imp = "direct" if any(p["mid"] == "direct" for p in cands) else next((m for m in method_order(cands) if m in IMPLICIT), None)
        for mid in method_order(cands):
            if mid in IMPLICIT and mid != rep_imp:
                continue                                  # the implicit solvers share one error; MUMPS stands for them
            lad = ladder(cands, mid)
            if len(lad) < 2:
                continue
            col, mk, ls = look(mid)
            lab = ("Implicit generalized-alpha, quadratic (all linear solvers)" if mid == rep_imp else label(mid))
            ax.plot([p["h"] for p in lad], [p["err"] for p in lad], color=col, lw=1.4, ls=ls, marker=mk, ms=6.5, mec="white", mew=0.8,
                    label=lab, zorder=3)
            for a, b in zip(lad, lad[1:]):
                conv.append({"study": "ladder: " + step_changed(a, b), "method": "implicit (MUMPS shown)" if mid == rep_imp else mid,
                             "from": a["case"], "to": b["case"], "diff_from_pct": "%.4g" % (a["err"] * 100), "diff_to_pct": "%.4g" % (b["err"] * 100),
                             "slope": round(math.log(a["err"] / b["err"]) / math.log(a["h"] / b["h"]), 3) if a["err"] > 0 and b["err"] > 0 else ""})
        ax.set_xscale("log")
        ax.set_yscale("log")
        plain_ticks(ax, [p["h"] for p in cands])
        ax.invert_xaxis()
        style(ax, "target element size along the plate h [mm]; through the thickness min(h, 0.5 mm) in 2D",
              "relative L2 difference from the reference (fraction)")
        floor_band(ax, floor)
        ax.set_title("%s: refinement ladder of each method\nimplicit: dt proportional to h; explicit linear: stable step proportional to h; "
                     "dG: one time step for every h >= 0.5 mm" % title, color=TEXT, fontsize=9)
        legend_outside(ax)
        fig.tight_layout()
        fig.savefig(T("fig_ladder_%s.png" % set_name))
        plt.close(fig)

        # implicit family: one difference per (h, dt); the linear solver does not change it
        imp = {}
        for p in cands:
            if p["mid"] in IMPLICIT:
                imp.setdefault((p["h"], p["dt"]), []).append(p)
        grid = {k: (next((p for p in v if p["mid"] == "direct"), v[0]), max(p["err"] for p in v) - min(p["err"] for p in v)) for k, v in imp.items()}
        tself = []
        if grid:
            write_csv(T("implicit_error_grid_%s.csv" % set_name),
                      [{"h_mm": h, "dt_ns": dt, "diff_pct": "%.4g" % (g["err"] * 100), "spread_between_linear_solvers_pct": "%.2g" % (sp * 100),
                        "solvers": ",".join(sorted(short(p["mid"]) for p in imp[(h, dt)]))} for (h, dt), (g, sp) in sorted(grid.items(), reverse=True)])
            refsig = read_signal(out, ref_txt) if ref else None
            for h in sorted({h for h, _ in grid}):
                ser = sorted(((dt, grid[(h, dt)][0]) for hh, dt in grid if hh == h), reverse=True)
                if len(ser) < 2:
                    continue
                finest = read_signal(out, ser[-1][1]["case"])
                for (dt0, p0), (dt1, p1) in zip(ser, ser[1:]):
                    conv.append({"study": "time step on one mesh (h = %g mm)" % h, "method": "implicit", "from": "dt %g ns" % dt0, "to": "dt %g ns" % dt1,
                                 "diff_from_pct": "%.4g" % (p0["err"] * 100), "diff_to_pct": "%.4g" % (p1["err"] * 100),
                                 "slope": round(math.log(p0["err"] / p1["err"]) / math.log(dt0 / dt1), 3) if p0["err"] > 0 and p1["err"] > 0 else ""})
                if finest is not None and refsig is not None:
                    dtm = ser[-1][0]
                    for dt0, p0 in ser[:-1]:
                        s0 = read_signal(out, p0["case"])
                        if s0 is not None and s0.shape == finest.shape:
                            d = float(np.sqrt(((s0[:, 1:] - finest[:, 1:]) ** 2).sum() / (refsig[:, 1:] ** 2).sum()))
                            tself.append({"h_mm": h, "dt_ns": dt0, "against": "dt %g ns on the same mesh" % dtm, "diff_pct": "%.4g" % (d * 100),
                                          "time_error_est_pct": "%.4g" % (d * dt0 ** 2 / (dt0 ** 2 - dtm ** 2) * 100)})
                    two = [t for t in tself if t["h_mm"] == h and abs(t["dt_ns"] - 2 * dtm) < 1e-9]
                    if two:
                        tself.append({"h_mm": h, "dt_ns": dtm, "against": "estimated from the dt %g ns pair" % (2 * dtm), "diff_pct": "",
                                      "time_error_est_pct": "%.4g" % (fl(two[0]["diff_pct"]) / 3.0)})
            for dt in sorted({dt for _, dt in grid}):
                ser = sorted(((h, grid[(h, dt)][0]) for h, d2 in grid if d2 == dt), reverse=True)
                for (h0, p0), (h1, p1) in zip(ser, ser[1:]):
                    conv.append({"study": "mesh pair at one time step (dt = %g ns)" % dt, "method": "implicit", "from": "h %g mm" % h0, "to": "h %g mm" % h1,
                                 "diff_from_pct": "%.4g" % (p0["err"] * 100), "diff_to_pct": "%.4g" % (p1["err"] * 100),
                                 "slope": round(math.log(p0["err"] / p1["err"]) / math.log(h0 / h1), 3) if p0["err"] > 0 and p1["err"] > 0 else ""})
            write_csv(T("temporal_self_%s.csv" % set_name), tself, ["h_mm", "dt_ns", "against", "diff_pct", "time_error_est_pct"])
            has_t = any(sum(1 for hh, _ in grid if hh == h) >= 2 for h in {h for h, _ in grid})
            has_s = any(sum(1 for _, d2 in grid if d2 == dt) >= 2 for dt in {dt for _, dt in grid})
            if has_t or has_s:
                fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.4))
                shades = ["#0b2f5e", "#1a58a6", "#257de0", "#5a9fe8", "#8fbdf0"]
                hs = sorted({h for h, _ in grid})
                for i, h in enumerate(hs):
                    pts = sorted((dt, grid[(h, dt)][0]["err"]) for hh, dt in grid if hh == h)
                    if len(pts) < 2:
                        continue
                    axes[0].plot([x for x, _ in pts], [y for _, y in pts], color=shades[i % len(shades)], lw=1.4, marker="o", ms=6, mec="white", mew=0.8,
                                 label="h %g mm: against the reference" % h, zorder=3)
                    ts = sorted((t["dt_ns"], fl(t["diff_pct"]) / 100) for t in tself if t["h_mm"] == h and fl(t["diff_pct"]) is not None)
                    if ts:
                        axes[0].plot([x for x, _ in ts], [y for _, y in ts], color=shades[i % len(shades)], lw=1.2, ls="--", marker="o", ms=5.5,
                                     mfc="white", mew=1.0, label="h %g mm: against its own smallest step" % h, zorder=3)
                axes[0].set_xscale("log")
                axes[0].set_yscale("log")
                plain_ticks(axes[0], [dt for _, dt in grid])
                axes[0].invert_xaxis()
                axes[0].margins(x=0.12)
                style(axes[0], "time step dt [ns]", "relative L2 difference (fraction)")
                axes[0].set_title("one mesh, time step varied\nsolid: also contains that mesh's error and the reference's; dashed: time error alone",
                                  color=TEXT, fontsize=9)
                if axes[0].get_legend_handles_labels()[0]:
                    axes[0].legend(fontsize=7, frameon=False)
                dts = sorted({dt for _, dt in grid})
                for i, dt in enumerate(dts):
                    pts = sorted(((h, grid[(h, dt)][0]["err"]) for h, d2 in grid if d2 == dt), reverse=True)
                    if len(pts) < 2:
                        continue
                    axes[1].plot([x for x, _ in pts], [y for _, y in pts], color=shades[i % len(shades)], lw=1.4, marker="s", ms=6, mec="white", mew=0.8,
                                 label="dt %g ns" % dt, zorder=3)
                axes[1].set_xscale("log")
                axes[1].set_yscale("log")
                plain_ticks(axes[1], [h for h, _ in grid])
                axes[1].invert_xaxis()
                axes[1].margins(x=0.14)
                style(axes[1], "element size h [mm]", "")
                axes[1].set_title("mesh pairs at one time step (two meshes each)\nthe time error of that step remains; the difference need not fall",
                                  color=TEXT, fontsize=9)
                if axes[1].get_legend_handles_labels()[0]:
                    axes[1].legend(fontsize=7, frameon=False)
                fig.suptitle("%s, implicit generalized-alpha with quadratic elements: time step and mesh varied one at a time" % title, color=TEXT, fontsize=10)
                fig.tight_layout(rect=(0, 0, 1, 0.93))
                fig.savefig(T("fig_time_and_mesh_%s.png" % set_name))
                plt.close(fig)
        write_csv(T("convergence_%s.csv" % set_name), conv, ["study", "method", "from", "to", "diff_from_pct", "diff_to_pct", "slope"])
        rising = [c for c in conv if isinstance(c["slope"], float) and c["slope"] < 0]
        md += ["### Convergence", "",
               "convergence_%s.csv lists ladder steps (with what changed: mesh only, or mesh and time step), time-step series on one mesh, "
               "and mesh pairs at one time step; the implicit linear solvers share one difference and are counted once. A ladder slope is "
               "not a spatial order: for dG with h >= 0.5 mm only the mesh along the plate changes. %s" % (
                   set_name, ("%d of %d rows have a negative slope (the difference grew under refinement):" % (len(rising), len(conv))) if rising
                   else "No row has a negative slope."), ""]
        md += ["- %s, %s to %s: %s %% to %s %%" % (c["study"], c["from"], c["to"], c["diff_from_pct"], c["diff_to_pct"]) for c in rising] + [""]
        if tself:
            md += ["Time step on one mesh (temporal_self_%s.csv): the difference to the same mesh at its smallest step, and the time "
                   "error extrapolated with order 2 (generalized-alpha), E_t(dt) = D dt^2 / (dt^2 - dt_min^2): %s." % (
                set_name, ", ".join("h %g mm, dt %g ns: %s%s %% time error" % (t["h_mm"], t["dt_ns"], ("difference %s %%, " % t["diff_pct"]) if t["diff_pct"] else "",
                                                                              t["time_error_est_pct"]) for t in tself)), ""]
        for c in rising:
            print("  difference grew: %s, %s -> %s: %s %% -> %s %%" % (c["study"], c["from"], c["to"], c["diff_from_pct"], c["diff_to_pct"]))

        if grid and rstat == "credible":
            pts = [(h, dt, g[0]["err"]) for (h, dt), g in grid.items() if floor is None or g[0]["err"] > FLOOR_FACTOR * floor]
            model = fit_error_model(pts)
            if model and model.get("rows"):
                write_csv(T("error_model_%s.csv" % set_name), model["rows"])
            if model and model["ok"]:
                txt = ("E = |a dt^2 - b h^p| reproduces the %d implicit points below %g %% with an rms relative residual of %.2g %% "
                       "(3 parameters for %d points; p = %.2f, %.2f to %.2f when one point is left out; time term %.3g %% at dt = 31.25 ns, "
                       "mesh term %.3g %% at h = 0.25 mm). Its leave-one-out prediction error is %.2g %%, against %.2g %% for the best model "
                       "without cancellation (%s). Fit residuals of the models without cancellation: %s." % (
                           model["n"], MODEL_MAX_ERR * 100, model["rms"] * 100, model["n"], model["p"], model["p_range"][0], model["p_range"][1],
                           model["a"] * 100, model["b"] * 100, model["loo_rms"] * 100, model["base_loo"][model["best_base"]] * 100, model["best_base"],
                           ", ".join("%s %.3g %%" % (k, v * 100) for k, v in model["base_rms"].items())))
                print("  error model: " + txt)
                md += ["Error-cancellation hypothesis: " + txt + " In this model the time integrator's lag and the mesh's lead have opposite "
                       "signs, so a finer mesh at a fixed step can move the solution away from the reference. Valid for h <= 0.5 mm; a "
                       "hypothesis until the fixed-step mesh series and the fixed-mesh step series are complete (error_model_%s.csv)." % set_name, ""]
            elif model:
                md += ["Two-term error model: not supported on this model, because %s; no conclusion drawn." % model["why"], ""]
        elif grid:
            md += ["Two-term error model: not fitted, because the reference of this model is %s." % rstat, ""]

        # ---- controlled pairs ----
        pairs = []
        byk = {}
        for p in cands:
            byk.setdefault((p["h"], p["dt"]), {})[p["mid"]] = p
        PAIRS = (("direct", "amg", "linear solver: sparse direct against CG with AMG, same assembled matrix"),
                 ("direct", "pardiso", "direct-solver library"),
                 ("direct", "cudss", "direct-solver implementation: library and device together, MUMPS on the CPU against cuDSS on the GPU"),
                 ("amg", "cg", "preconditioner: AMG against none, same assembled matrix and Krylov method"),
                 ("cg", "mf", "operator storage: assembled sparse matrix against matrix-free, same Krylov method, no preconditioner"),
                 ("amg", "mf", "CONFOUNDED: preconditioner and operator storage both differ"),
                 ("direct", "mf", "CONFOUNDED: linear solver, preconditioner and operator storage all differ"))
        for (h, dt), g in sorted(byk.items(), key=lambda kv: (-kv[0][0], -(kv[0][1] or 0))):
            for a, b, what in PAIRS:
                if a in g and b in g:
                    pa, pb = g[a], g[b]
                    pairs.append({"h_mm": h, "dt_ns": dt, "dof": int(pa["dof"]), "a": pa["case"], "b": pb["case"], "differs_in": what,
                                  "diff_a_pct": "%.4g" % (pa["err"] * 100), "diff_b_pct": "%.4g" % (pb["err"] * 100),
                                  "solve_a_s": "%.4g" % pa["solve"], "solve_b_s": "%.4g" % pb["solve"], "solve_ratio_b_over_a": round(pb["solve"] / pa["solve"], 2),
                                  "runs_a": pa["n"], "runs_b": pb["n"], "peak_ws_a_mib": pa["mem"], "peak_ws_b_mib": pb["mem"],
                                  "krylov_it_per_step_a": pa["linit"] if pa["linit"] is not None else "",
                                  "krylov_it_per_step_b": pb["linit"] if pb["linit"] is not None else ""})
        exp = {}
        for p in cands:
            if p["mid"] in ("cg1", "cg1c"):
                exp.setdefault(p["h"], {})[p["mid"]] = p
        for h, g in sorted(exp.items(), reverse=True):
            if len(g) == 2:
                pa, pb = g["cg1"], g["cg1c"]
                pairs.append({"h_mm": h, "dt_ns": "", "dof": int(pa["dof"]), "a": pa["case"], "b": pb["case"],
                              "differs_in": "CONFOUNDED: mass matrix and stable time step (%s against %s ns)" % tuple(
                                  ("%.4g" % x) if x is not None else "unknown" for x in (pa["step"], pb["step"])),
                              "diff_a_pct": "%.4g" % (pa["err"] * 100), "diff_b_pct": "%.4g" % (pb["err"] * 100),
                              "solve_a_s": "%.4g" % pa["solve"], "solve_b_s": "%.4g" % pb["solve"], "solve_ratio_b_over_a": round(pb["solve"] / pa["solve"], 2),
                              "runs_a": pa["n"], "runs_b": pb["n"], "peak_ws_a_mib": pa["mem"], "peak_ws_b_mib": pb["mem"],
                              "krylov_it_per_step_a": "", "krylov_it_per_step_b": ""})
        write_csv(T("controlled_pairs_%s.csv" % set_name), pairs, ["h_mm", "dt_ns", "dof", "a", "b", "differs_in", "diff_a_pct", "diff_b_pct", "solve_a_s",
                                                                    "solve_b_s", "solve_ratio_b_over_a", "runs_a", "runs_b", "peak_ws_a_mib", "peak_ws_b_mib",
                                                                    "krylov_it_per_step_a", "krylov_it_per_step_b"])
        single = [p for p in pairs if p["differs_in"].startswith(("linear solver", "direct-solver library", "preconditioner", "operator storage"))]
        kinds = sorted({p["differs_in"].split(":")[0].split(",")[0] for p in single})
        has_storage = any(p["differs_in"].startswith("operator storage") for p in pairs)
        has_pre = any(p["differs_in"].startswith("preconditioner") for p in pairs)
        md += ["### Controlled pairs", "",
               "%d pairs of runs on the same model and mesh (controlled_pairs_%s.csv): %d differ in one named ingredient (%s); the rest are "
               "confounded and marked so. %s%sNo pair compares explicit and implicit time integration on the same elements." % (
                   len(pairs), set_name, len(single), ", ".join(kinds) if kinds else "none",
                   "" if has_storage else "No pair isolates operator storage (assembled against matrix-free): that needs the assembled CG control without preconditioner. ",
                   "" if has_pre else "No pair isolates the preconditioner. "), ""]
        agree = [p["vs_direct"] for p in data if p["valid"] and p["set"] == set_name and p["kind"] == "benchmark" and p["vs_direct"] is not None]
        if agree:
            md += ["Linear-solver consistency: the largest signal difference between an implicit run and the MUMPS run with the same mesh and "
                   "step is %.2g (fraction, %.2g %%), over %d pairs." % (max(agree), max(agree) * 100, len(agree)), ""]
            print("  implicit linear solvers against MUMPS on the same mesh and step: largest difference %.2e over %d pairs" % (max(agree), len(agree)))

    # ---- Krylov iterations ----
    its = [p for p in data if p["valid"] and p["kind"] == "benchmark" and p["linit"] and p["dt"] and p["hmin"]]
    if its:
        for p in its:
            p["ratio"] = p["dt"] * 1e-9 * CL / (p["hmin"] * 1e-3)
        sets = [s for s in SETS if any(p["set"] == s[0] for p in its)]
        fig, axes = plt.subplots(1, len(sets), figsize=(5.3 * len(sets), 4.6), sharey=True, squeeze=False)
        for ax, (sname, stitle) in zip(axes[0], sets):
            for mid in method_order([p for p in its if p["set"] == sname]):
                col, mk, ls = look(mid)
                pts = sorted((p for p in its if p["set"] == sname and p["mid"] == mid), key=lambda p: (p["ratio"], p["dof"]))
                one = [p for p in pts if (p["lsps"] or 1) < 1.5]
                two = [p for p in pts if (p["lsps"] or 1) >= 1.5]
                if one:
                    ax.plot([p["ratio"] for p in one], [p["linit"] for p in one], ls="none", marker=mk, ms=6.5, mfc=col, mec="white", mew=0.8,
                            label=label(mid), zorder=3)
                if two:
                    ax.plot([p["ratio"] for p in two], [p["linit"] for p in two], ls="none", marker=mk, ms=7, mfc="white", mec=col, mew=1.4,
                            label=label(mid) + ", two linear solves per step", zorder=3)
                seen = {}
                for p in pts:
                    k = seen.get(round(p["ratio"], 3), 0)
                    seen[round(p["ratio"], 3)] = k + 1
                    ax.annotate("%.0fk" % (p["dof"] / 1e3), (p["ratio"], p["linit"]), xytext=(5 + 19 * k, 4), textcoords="offset points",
                                fontsize=6.5, color=TEXT2)
            ax.set_xscale("log")
            ax.set_yscale("log")
            plain_ticks(ax, [round(p["ratio"], 2) for p in its if p["set"] == sname])
            ax.margins(x=0.18)
            style(ax, "dt x cL / smallest element size through the thickness", "Krylov iterations per time step" if ax is axes[0][0] else "")
            ax.set_title(stitle + "  (numbers: DOF)", color=TEXT, fontsize=9)
            ax.legend(fontsize=6.5, frameon=False, loc="center right")
        fig.suptitle("Krylov iterations per time step of the implicit iterative solvers (summed over the linear solves of a step; "
                     "tolerance: COMSOL default, not recorded)", color=TEXT, fontsize=9.5)
        fig.tight_layout(rect=(0, 0, 1, 0.93))
        fig.savefig(T("fig_krylov_iterations.png"))
        plt.close(fig)
        write_csv(T("krylov_iterations.csv"), [{"case": p["case"], "set": p["set"], "method": p["mid"], "h_mm": p["h"], "dt_ns": p["dt"],
                                                "h_min_thickness_mm": p["hmin"], "ratio": round(p["ratio"], 4), "dof": int(p["dof"]),
                                                "it_per_step": p["linit"], "linear_solves_per_step": p["lsps"], "ms_per_step": p["tps"]}
                                               for p in sorted(its, key=lambda p: (p["set"], p["mid"], p["ratio"], p["dof"]))])
        two = sorted(p["case"] for p in its if (p["lsps"] or 1) >= 1.5)
        md += ["## Krylov iterations", "",
               "fig_krylov_iterations.png and krylov_iterations.csv, one panel per model. The horizontal axis uses the smallest element "
               "size through the thickness: min(h, 0.5 mm) in 2D, and in 3D the size from the swept layer counts (the 3D "
               "meshes below h = 1 mm have unequal layers; see layers_lower and layers_upper in summary.csv). Counts are per time step and "
               "summed over its linear solves. In %s, steps that need more than about 100 CG iterations are split into two linear solves "
               "(open markers); their total iterations per step follow the trend of the other runs, so the work is split, not doubled. "
               "The cause, an iteration limit or the nonlinear stopping test, both COMSOL defaults, is not established, and the Krylov "
               "tolerance was not recorded. Iteration counts measure linear-solver convergence only. They rise with the time-step ratio; "
               "at one ratio they also differ with the mesh and between 2D and 3D, so they are not independent of the problem size." % (
                   ", ".join(two) if two else "no run"), ""]

    # ---- thread scaling ----
    thr = [p for p in data if p["valid"] and p["kind"] == "thread" and p["solve"] and p["cores"]]
    if thr:
        trow = []
        fig, ax = plt.subplots(figsize=(8.8, 4.4))
        for mid in method_order(thr):
            for base in sorted({(p["set"], p["h"], p["dt"]) for p in thr if p["mid"] == mid}, key=lambda k: (k[0], k[1], k[2] or 0)):
                pts = sorted((p for p in thr if p["mid"] == mid and (p["set"], p["h"], p["dt"]) == base), key=lambda p: p["cores"])
                t1 = next((p["solve"] for p in pts if p["cores"] == 1), None)
                if not t1:
                    continue
                col, mk, ls = look(mid)
                ax.plot([p["cores"] for p in pts], [t1 / p["solve"] for p in pts], color=col, lw=1.4, ls=ls, marker=mk, ms=6.5, mec="white",
                        mew=0.8, label="%s, %.0fk DOF" % (label(mid), pts[0]["dof"] / 1e3), zorder=3)
                for p in pts:
                    trow.append({"set": base[0], "method": mid, "h_mm": base[1], "dt_ns": base[2] if base[2] is not None else "", "dof": int(p["dof"]),
                                 "threads": int(p["cores"]), "solve_s": "%.4g" % p["solve"], "speedup_over_1": round(t1 / p["solve"], 2), "case": p["case"]})
        ax.plot([1, 28], [1, 28], color="#bdbdbd", lw=1, ls="--", zorder=1)
        ax.annotate("ideal", (14, 14), xytext=(4, -10), textcoords="offset points", fontsize=8, color=TEXT2)
        ax.set_xscale("log", base=2)
        ax.set_yscale("log", base=2)
        plain_ticks(ax, [p["cores"] for p in thr])
        style(ax, "COMSOL threads (-np); the CPU has 8 P-cores with 2 threads each and 12 E-cores", "speedup of the study run over 1 thread")
        ax.set_title("2D notched plate: thread scaling of five small cases, one run per point, run from 28 threads down to 1\n"
                     "(differences under about 10 % are not resolved)", color=TEXT, fontsize=9)
        legend_outside(ax)
        fig.tight_layout()
        fig.savefig(T("fig_threads.png"))
        plt.close(fig)
        write_csv(T("thread_scaling.csv"), trow)
        best = {}
        for r in trow:
            if r["method"] not in best or r["speedup_over_1"] > best[r["method"]]["speedup_over_1"]:
                best[r["method"]] = r
        bases = {(r["set"], r["method"], r["h_mm"], r["dt_ns"]) for r in trow}
        dofs = [r["dof"] for r in trow]
        runs_per_point = max(sum(1 for p in thr if (p["set"], p["mid"], p["h"], p["dt"] if p["dt"] is not None else "", p["cores"]) ==
                                 (r["set"], r["method"], r["h_mm"], r["dt_ns"], r["threads"])) for r in trow)
        md += ["## Thread scaling", "",
               "fig_threads.png and thread_scaling.csv: %d cases (%s) of %.0fk to %.0fk DOF, %s per thread count. The existing sweep ran "
               "from 28 threads down to 1, so drift over its duration is mixed into the thread count. Speedups divide by the "
               "single-thread run. " % (len(bases), ", ".join(sorted({b[0] for b in bases})), min(dofs) / 1e3, max(dofs) / 1e3,
                                        "one run" if runs_per_point == 1 else "up to %d runs" % runs_per_point) +
               "Best speedups: " + ", ".join("%s %.2gx at %d threads" % (short(m), best[m]["speedup_over_1"], best[m]["threads"]) for m in method_order(thr) if m in best) +
               ". Points within about 10 % of each other are not ordered.", ""]

    # ---- memory against problem size ----
    stopped = [p for p in data if p["status"] in ("memory_limit", "timeout") and p["dof"] and p["mem"]]
    mem_pts = [p for p in data if p["valid"] and p["kind"] == "benchmark" and p["dof"] and p["mem"] and not p["is_ref_cfg"]
               and p["set"] in ("2d_pristine", "3d_pristine") and (p["dt"] is None or abs(p["dt"] - DIAG_DT.get(p["h"], -1.0)) < 1e-9)]
    if mem_pts:
        fig, axes = plt.subplots(1, 2, figsize=(12, 5.6))
        dropped = 0
        for ax, yk, yl in ((axes[0], "mem", "peak working set of the process [MiB]"),
                           (axes[1], "incr", "solve-phase peak minus level before the solver [MiB]")):
            for mid in method_order(mem_pts):
                col, mk, _ = look(mid)
                for sname, ls in (("2d_pristine", ":"), ("3d_pristine", "-")):
                    pts = sorted((p for p in mem_pts if p["mid"] == mid and p["set"] == sname and p[yk] is not None), key=lambda p: p["dof"])
                    if yk == "incr":
                        dropped += sum(1 for p in pts if p[yk] <= 0)
                    pts = [p for p in pts if p[yk] > 0]
                    if pts:
                        ax.plot([p["dof"] for p in pts], [p[yk] for p in pts], color=col, lw=1.4, ls=ls, marker=mk, ms=6, mec="white", mew=0.8,
                                label="%s, %s" % (label(mid), sname[:2].upper()), zorder=3)
            if yk == "mem":
                for p in stopped:
                    col, mk, _ = look(p["mid"])
                    ax.plot([p["dof"]], [p["mem"]], marker=mk, ms=8, mfc="white", mec=col, mew=1.4, ls="none", zorder=4)
                    ax.annotate("%s stopped: %s" % (short(p["mid"]), p["stop"][:20]), (p["dof"], p["mem"]), xytext=(-150, 6), textcoords="offset points",
                                fontsize=7, color=TEXT2)
            ax.set_xscale("log")
            ax.set_yscale("log")
            style(ax, "degrees of freedom reported by COMSOL (dG counts velocity and strain)", yl)
            nice_log(ax, "y")
        axes[0].set_title("absolute peak\n(COMSOL runtime, JVM, model, mesh and solver together)", color=TEXT, fontsize=9)
        axes[1].set_title("increment during the solve, from COMSOL's log%s\n(closer to solver memory, still not matrix storage)" %
                          (" (%d runs with no increase left out)" % dropped if dropped else ""), color=TEXT, fontsize=9)
        hh, ll = axes[0].get_legend_handles_labels()
        fig.legend(hh, ll, fontsize=7, frameon=False, loc="lower center", ncol=4)
        fig.suptitle("Memory against problem size on the refinement ladders (dotted 2D pristine, solid 3D; open: stopped by a cap)", color=TEXT, fontsize=10)
        fig.tight_layout(rect=(0, 0.16, 1, 0.94))
        fig.savefig(T("fig_memory_vs_dof.png"))
        plt.close(fig)
        md += ["## Memory against problem size", "",
               "fig_memory_vs_dof.png: absolute peak working set and the solve-phase increment from COMSOL's log, on the refinement ladders. "
               "In 2D the absolute peak is mostly COMSOL's baseline. In 3D the solver part dominates. Runs stopped by the runner's memory "
               "cap on private memory: " + (", ".join("%s (%.3g M DOF, working set %.0f MiB when stopped)" % (p["case"], p["dof"] / 1e6, p["mem"])
                                                      for p in stopped if p["status"] == "memory_limit") or "none") +
               ". Runs stopped by the time cap: " + (", ".join(p["case"] for p in stopped if p["status"] == "timeout") or "none") +
               ". The memory cap is checked every 0.2 s, so the commit charge can overshoot it before the run is stopped.", ""]

    # ---- direct solvers, repeats merged ----
    drow = []
    for set_name, _ in SETS:
        gs = {}
        for p in groups(data, set_name):
            if p["mid"] in ("direct", "pardiso", "cudss"):
                gs.setdefault((p["h"], p["dt"]), {})[p["mid"]] = p
        for (h, dt), g in sorted(gs.items()):
            if len(g) > 1 and "direct" in g:
                for mid in ("direct", "pardiso", "cudss"):
                    if mid in g:
                        p = g[mid]
                        drow.append({"set": set_name, "h_mm": h, "dt_ns": dt, "solver": label(mid), "case": p["case"], "runs": p["n"],
                                     "dof": int(p["dof"]), "solve_s_median": "%.4g" % p["solve"],
                                     "time_ratio_mumps_over_solver": "%.2f" % (g["direct"]["solve"] / p["solve"]),
                                     "peak_ws_mib": p["mem"], "incr_phys_mib": p["incr"] if p["incr"] is not None else "",
                                     "gpu_devicewide_added_mib_est": p["gpu"] if p["gpu"] is not None else "",
                                     "cudss_confirmed_in_log": ("yes" if p["cudss"] else "NO") if mid == "cudss" else ""})
    write_csv(T("direct_solvers.csv"), drow, ["set", "h_mm", "dt_ns", "solver", "case", "runs", "dof", "solve_s_median", "time_ratio_mumps_over_solver",
                                              "peak_ws_mib", "incr_phys_mib", "gpu_devicewide_added_mib_est", "cudss_confirmed_in_log"])
    if drow:
        md += ["## Direct solvers", "",
               "direct_solvers.csv: MUMPS, PARDISO and cuDSS on the same cases; MUMPS is the median of its runs where it was run twice. "
               "Ratios between 0.9 and 1.1 are within the measured spread. cuDSS needs more host memory than MUMPS as well as GPU memory "
               "(a device-wide estimate including the CUDA context). " + "; ".join(
                   "%s h %g mm dt %g ns: %s %s s (x%s)" % (r["set"], r["h_mm"], r["dt_ns"], r["solver"].split(", ")[-1], r["solve_s_median"], r["time_ratio_mumps_over_solver"])
                   for r in drow) + ".", ""]

    # ---- repeats ----
    rep = {}
    for p in data:
        if p["valid"] and p["kind"] in ("benchmark", "thread") and p["solve"]:
            rep.setdefault(p["config"], []).append(p)
    rrow = []
    for g in rep.values():
        if len(g) > 1:
            g = sorted(g, key=lambda p: p["start"])
            s = [p["solve"] for p in g]
            m = [p["mem"] for p in g if p["mem"] is not None]
            rrow.append({"method": g[0]["mid"], "set": g[0]["set"], "h_mm": g[0]["h"], "dt_ns": g[0]["dt"] if g[0]["dt"] is not None else "",
                         "threads": int(g[0]["cores"]) if g[0]["cores"] else "", "runs": len(g), "cases_in_time_order": " ".join(p["case"] for p in g),
                         "starts": " ".join(p["start"] for p in g), "solve_s_in_time_order": " ".join("%.4g" % x for x in s),
                         "solve_spread_pct": round(100 * (max(s) - min(s)) / float(np.median(s)), 1),
                         "peak_ws_min_mib": min(m) if m else "", "peak_ws_max_mib": max(m) if m else ""})
    rrow.sort(key=lambda r: -r["solve_spread_pct"])
    write_csv(T("timing_repeats.csv"), rrow, ["method", "set", "h_mm", "dt_ns", "threads", "runs", "cases_in_time_order", "starts",
                                              "solve_s_in_time_order", "solve_spread_pct", "peak_ws_min_mib", "peak_ws_max_mib"])
    if rrow:
        sp = [r["solve_spread_pct"] for r in rrow]
        first_slower = sum(1 for r in rrow if float(r["solve_s_in_time_order"].split()[0]) > float(r["solve_s_in_time_order"].split()[-1]))
        print("repeated configurations: %d, solve-time spread %.1f to %.1f %%; the earlier run is slower in %d of them" % (len(rrow), min(sp), max(sp), first_slower))
        kinds = sorted({"thread-scaling" if c.startswith("thr_") else "standard" for r in rrow for c in r["cases_in_time_order"].split()})
        md += ["## Timing repeatability", "",
               "%d configurations have more than one run (%s; kinds of run: %s; up to %d runs). Their study run times differ by %.1f %% to "
               "%.1f %% of the median, and the earlier run is the slower one in %d of %d: a systematic difference between sessions whose "
               "cause is not known (other work on the machine, the explicit thread setting, the machine's state), not only random scatter. "
               "Until three or more interleaved repeats exist, implicit runs closer than about 10 %% and explicit runs from different sessions "
               "closer than about 6 %% are treated as ties. Peak working sets of the pairs differ by %s MiB." % (
                   len(rrow), ", ".join(sorted({r["set"] for r in rrow})), " and ".join(kinds), max(r["runs"] for r in rrow), min(sp), max(sp),
                   first_slower, len(rrow),
                                                                    ", ".join("%.0f" % (r["peak_ws_max_mib"] - r["peak_ws_min_mib"]) for r in rrow if r["peak_ws_max_mib"] != "")), "",
               md_table(rrow, [("cases_in_time_order", "runs, in time order"), ("solve_s_in_time_order", "study run s"), ("solve_spread_pct", "spread %")]), ""]

    with open(T("ANALYSIS.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")

    # move into place; remove own outputs of earlier runs that were not written again
    made = sorted(os.listdir(tmp))
    mf = os.path.join(out, "analyze_manifest.txt")
    old = set(open(mf, encoding="utf-8").read().split()) if os.path.exists(mf) else set()
    for fn in made:
        os.replace(os.path.join(tmp, fn), os.path.join(out, fn))
    shutil.rmtree(tmp, ignore_errors=True)
    for fn in sorted(old - set(made)):
        path = os.path.join(out, fn)
        if os.path.isfile(path) and any(re.match(p, fn) for p in OWN_PATTERNS):
            os.remove(path)                          # written by this script last time and not this time
    with open(os.path.join(out, "analyze_manifest.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(made) + "\n")
    print("%d files written to %s" % (len(made), out))


if __name__ == "__main__":
    main()
