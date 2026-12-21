"""Figures and tables for experiments 1-7, from results/summary.csv (run collect.py first).

Usage (from the lamb_solver_compare folder):
    python -I analyze.py [--set pristine|notched]

Case-name prefixes: p_ = 2D pristine plate, none = 2D notched plate, d3_ = 3D half model
(pristine), thr_ = thread scaling. The accuracy figures use one 2D set: pristine by default
once its reference exists. On the notched plate every method converges slowly near the
notch's re-entrant corners, so that set measures the corners more than the solvers.
Files of the notched set get the suffix _notched.

Works on whatever runs exist; missing cases are skipped. Writes into results/:
  fig_exp1_convergence.png    error against element size, 2D
  fig_exp3_time.png           error against solve time (the main Pareto figure)
  fig_exp3_memory.png         error against peak memory
  fig_exp2_dt.png             implicit, h = 0.25 mm: error against time step
  fig_exp2_iterations.png     CG iterations per step against dt * cL / h_min
  fig_exp4_threads.png        speedup against thread count
  fig_exp5_scaling.png        peak memory against DOF, 2D and 3D
  fig_exp5_3d_pareto.png      3D: error against solve time and against memory
  exp3_cost_at_error.csv      solve time and memory each method needs for 10 %, 5 %, 1 % error
  exp6_direct_solvers.csv     MUMPS, PARDISO and cuDSS on the same cases
"""
import csv
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results")
CL = 5856.0                      # longitudinal wave speed of the steel [m/s]
LAYER = 0.5                      # the plate is meshed as two 0.5 mm layers (the notch depth)

# entity -> (label, colour, marker, line style). Colours: the reference categorical palette in
# fixed order; cg1c is a variant of cg1, so it keeps cg1's hue with a dashed line.
METHODS = {
    "direct":  ("Implicit, direct (MUMPS)", "#257de0", "o", "-"),
    "amg":     ("Implicit, CG + AMG", "#f47230", "s", "-"),
    "mf":      ("Implicit, matrix-free CG", "#00b894", "^", "-"),
    "cg1":     ("Explicit, linear + lumped mass", "#f2a600", "D", "-"),
    "cg1c":    ("Explicit, linear + consistent mass", "#f2a600", "d", "--"),
    "dg4":     ("Explicit, quartic dG + RK4", "#ee7fac", "v", "-"),
    "pardiso": ("Implicit, direct (PARDISO)", "#008a17", "P", "-"),
    "cudss":   ("Implicit, direct (cuDSS, GPU)", "#6a4ce2", "X", "-"),
}
CORE = ("direct", "amg", "mf", "cg1", "cg1c", "dg4")
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
PREFIX_SET = {"": "notched", "p_": "pristine", "d3_": "3d"}
DIAG_DT = {2.0: 500, 1.0: 250, 0.5: 125, 0.25: 62.5, 0.125: 31.25}   # implicit ladder: h [mm] -> dt [ns]


def num(s):
    return float(s.replace("p", "."))


def load():
    path = os.path.join(RES, "summary.csv")
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    out = []
    for r in rows:
        c = r["case"]
        info = None
        m = re.match(r"^(p_|d3_)?(direct|amg|mf|pardiso|cudss)_h([\dp]+)_dt([\dp]+)$", c)
        if m:
            info = {"set": PREFIX_SET[m.group(1) or ""], "m": m.group(2), "h": num(m.group(3)) / 1000,
                    "dt": num(m.group(4))}
        else:
            m = re.match(r"^(p_|d3_)?(cg1c|cg1|dg4)_h([\dp]+)$", c)
            if m:
                info = {"set": PREFIX_SET[m.group(1) or ""], "m": m.group(2), "h": num(m.group(3)) / 1000, "dt": None}
        mt = re.match(r"^thr_(.+)_np(\d+)$", c)
        if mt:
            info = {"set": "thr", "m": "thr", "base": mt.group(1), "np": int(mt.group(2))}
        if info is None:
            continue

        def f(k):
            v = r.get(k, "")
            return float(v) if v not in ("", None) else None
        info.update(case=c, dim=3 if info["set"] == "3d" else 2, err=f("err_rel_l2"), solve=f("solve_s"),
                    mem=f("peak_ws_mb"), dof=f("dof"), linit=f("linit_per_step"), rows=f("rows"),
                    failed=r.get("failed", "") == "1", killed=r.get("killed", ""), ref=r.get("ref", ""),
                    gpu=f("gpu_added_mb"))
        out.append(info)
    return out


def style(ax, xlabel, ylabel):
    ax.set_xlabel(xlabel, color=TEXT)
    ax.set_ylabel(ylabel, color=TEXT)
    ax.grid(True, which="major", color=GRID, lw=0.8)
    ax.grid(True, which="minor", color=GRID, lw=0.4, alpha=0.6)
    for s in ax.spines.values():
        s.set_color("#bdbdbd")
    ax.tick_params(colors=TEXT2, which="both")


def series(ax, pts, key, xk, yk, label_end=True, suffix=""):
    lab, col, mk, ls = METHODS[key]
    pts = [p for p in pts if p.get(xk) is not None and p.get(yk) is not None and p[yk] > 0]
    if not pts:
        return
    ax.plot([p[xk] for p in pts], [p[yk] for p in pts], color=col, lw=1.4, ls=ls, marker=mk, ms=6.5,
            mec="white", mew=0.8, label=lab + suffix, zorder=3)
    if label_end:
        p = pts[-1]
        ax.annotate(key, (p[xk], p[yk]), xytext=(5, -2), textcoords="offset points", fontsize=8, color=TEXT)


def ok(p):
    return not p["failed"] and not p["killed"] and p["rows"]


def ladder(data, key, set_name):
    pts = [p for p in data if p["set"] == set_name and p["m"] == key and ok(p)
           and p["err"] is not None and p["err"] > 1e-12]
    if key in ("direct", "amg", "mf", "pardiso", "cudss"):
        pts = [p for p in pts if abs(p["dt"] - DIAG_DT.get(p["h"], -1)) < 1e-9]
    return sorted(pts, key=lambda p: -p["h"])


def cost_at_error(data, set_name, keys, targets=(0.10, 0.05, 0.01)):
    rows = []
    for key in keys:
        pts = ladder(data, key, set_name)
        if not pts:
            continue
        row = {"method": METHODS[key][0]}
        for tg in targets:
            hit = None
            for a, b in zip(pts, pts[1:]):
                if (a["err"] - tg) * (b["err"] - tg) <= 0 and a["err"] != b["err"]:
                    w = math.log(tg / a["err"]) / math.log(b["err"] / a["err"])
                    hit = {k: math.exp(math.log(a[k]) + w * (math.log(b[k]) - math.log(a[k]))) for k in ("solve", "mem")}
                    break
            row[f"solve_s_at_{int(tg * 100)}pct"] = f"{hit['solve']:.3g}" if hit else ""
            row[f"mem_mb_at_{int(tg * 100)}pct"] = f"{hit['mem']:.0f}" if hit else ""
        rows.append(row)
    return rows, targets


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "axes.titlesize": 10, "figure.dpi": 130})
    data = load()

    have_pristine = any(p["set"] == "pristine" and p["err"] and p["err"] > 1e-12 for p in data)
    set_name = sys.argv[sys.argv.index("--set") + 1] if "--set" in sys.argv else ("pristine" if have_pristine else "notched")
    sfx = "" if set_name == "pristine" else "_" + set_name
    refs = sorted({p["ref"] for p in data if p["set"] == set_name and p["ref"]})
    ref_txt = ", ".join(refs) if refs else "none yet"
    plate = "pristine plate" if set_name == "pristine" else "notched plate"
    print(f"2D accuracy set: {set_name} (reference {ref_txt})")
    d2 = [p for p in data if p["set"] == set_name and ok(p)]

    # Experiment 1: error against element size
    fig, ax = plt.subplots(figsize=(6.4, 4.4))
    for key in CORE:
        series(ax, ladder(data, key, set_name), key, "h", "err")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.invert_xaxis()
    style(ax, "element size h [mm]  (implicit: dt shrinks with h)", "relative L2 error of the receiver signals")
    ax.set_title(f"2D {plate}: error against mesh size, reference {ref_txt}", color=TEXT)
    ax.legend(fontsize=7.5, frameon=False)
    fig.tight_layout()
    fig.savefig(os.path.join(RES, f"fig_exp1_convergence{sfx}.png"))
    plt.close(fig)
    print("observed order, last two levels of each ladder (error ~ h^p):")
    for key in CORE:
        pts = ladder(data, key, set_name)
        if len(pts) >= 2:
            a, b = pts[-2], pts[-1]
            p_ord = math.log(a["err"] / b["err"]) / math.log(a["h"] / b["h"])
            print(f"  {key:<7} h {a['h']:.4g} -> {b['h']:.4g} mm: error {a['err']:.3g} -> {b['err']:.3g}, order {p_ord:.2f}")

    # Experiment 3: Pareto against solve time and memory
    for xk, fname, xl in (("solve", "fig_exp3_time", "solve time [s]  (COMSOL start-up excluded)"),
                          ("mem", "fig_exp3_memory", "peak working set of COMSOL [MB]")):
        fig, ax = plt.subplots(figsize=(6.4, 4.4))
        for key in CORE:
            series(ax, ladder(data, key, set_name), key, xk, "err")
        ax.set_xscale("log")
        ax.set_yscale("log")
        style(ax, xl, "relative L2 error")
        ax.set_title(f"2D {plate}: error against " + ("solve time" if xk == "solve" else "memory")
                     + ", lower left is better", color=TEXT)
        ax.legend(fontsize=7.5, frameon=False)
        fig.tight_layout()
        fig.savefig(os.path.join(RES, f"{fname}{sfx}.png"))
        plt.close(fig)

    rows, targets = cost_at_error(data, set_name, CORE)
    if rows:
        with open(os.path.join(RES, f"exp3_cost_at_error{sfx}.csv"), "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print("cost at target error (solve s / peak MB; - = ladder does not reach it):")
        for r in rows:
            print("  " + r["method"].ljust(36) + "  ".join(
                f"{int(t * 100)}%: {r[f'solve_s_at_{int(t * 100)}pct'] or '-'} s / {r[f'mem_mb_at_{int(t * 100)}pct'] or '-'} MB"
                for t in targets))

    # Experiment 7: lumped against consistent mass, same meshes
    pairs = [(a, b) for a in d2 if a["m"] == "cg1" for b in d2 if b["m"] == "cg1c" and abs(a["h"] - b["h"]) < 1e-12]
    if pairs:
        print("explicit linear elements, lumped against consistent mass:")
        for a, b in sorted(pairs, key=lambda ab: -ab[0]["h"]):
            print(f"  h {a['h']:.4g} mm: error {a['err'] or 0:.3g} -> {b['err'] or 0:.3g},"
                  f" solve {a['solve']:.3g} -> {b['solve']:.3g} s, memory {a['mem']:.0f} -> {b['mem']:.0f} MB")

    # Experiment 2: time step on the h = 0.25 mm mesh
    fig, ax = plt.subplots(figsize=(6.4, 4.2))
    for key in ("direct", "amg", "mf"):
        pts = sorted([p for p in d2 if p["m"] == key and abs(p["h"] - 0.25) < 1e-9 and p["err"]], key=lambda p: -p["dt"])
        series(ax, pts, key, "dt", "err")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.invert_xaxis()
    style(ax, "time step dt [ns], h = 0.25 mm", "relative L2 error")
    ax.set_title(f"2D implicit, {plate}: error against time step on a fixed mesh", color=TEXT)
    ax.legend(fontsize=7.5, frameon=False)
    fig.tight_layout()
    fig.savefig(os.path.join(RES, f"fig_exp2_dt{sfx}.png"))
    plt.close(fig)

    # iterations: every 2D implicit run, both plates (the notch does not change the iteration count)
    fig, ax = plt.subplots(figsize=(6.4, 4.2))
    for key in ("amg", "mf"):
        pts = [p for p in data if p["dim"] == 2 and p["m"] == key and p["linit"] and ok(p)]
        for p in pts:
            p["ratio"] = p["dt"] * 1e-9 * CL / (min(p["h"], LAYER) * 1e-3)
        series(ax, sorted(pts, key=lambda p: p["ratio"]), key, "ratio", "linit")
        p3 = [p for p in data if p["dim"] == 3 and p["m"] == key and p["linit"] and ok(p)]
        for p in p3:
            p["ratio"] = p["dt"] * 1e-9 * CL / (min(p["h"], LAYER) * 1e-3)
        if p3:
            lab, col, mk, _ = METHODS[key]
            p3 = sorted(p3, key=lambda p: p["ratio"])
            ax.plot([p["ratio"] for p in p3], [p["linit"] for p in p3], color=col, lw=1.2, ls="--", marker=mk,
                    ms=6.5, mfc="white", mew=1.2, label=lab + ", 3D", zorder=3)
    ax.set_xscale("log")
    ax.set_yscale("log")
    style(ax, "dt x cL / smallest element size  (about dt / explicit stable step)", "CG iterations per time step")
    ax.set_title("Implicit: Krylov iterations follow the time-step ratio, not the DOF count", color=TEXT)
    ax.legend(fontsize=7.5, frameon=False)
    fig.tight_layout()
    fig.savefig(os.path.join(RES, "fig_exp2_iterations.png"))
    plt.close(fig)

    # Experiment 4: thread scaling
    thr = [p for p in data if p["m"] == "thr" and p["solve"] and ok(p)]
    if thr:
        fig, ax = plt.subplots(figsize=(6.4, 4.2))
        for base in sorted({p["base"] for p in thr}):
            key = base.split("_")[0]
            pts = sorted([p for p in thr if p["base"] == base], key=lambda p: p["np"])
            t1 = next((p["solve"] for p in pts if p["np"] == 1), None)
            if not t1:
                continue
            for p in pts:
                p["speedup"] = t1 / p["solve"]
            series(ax, pts, key, "np", "speedup")
            best = max(pts, key=lambda p: p["speedup"])
            print(f"threads {base}: 1 thread {t1:.3g} s, best {best['speedup']:.2f}x at np {best['np']}")
        ax.plot([1, 28], [1, 28], color="#bdbdbd", lw=1, ls="--", zorder=1)
        ax.annotate("ideal", (14, 14), xytext=(4, -10), textcoords="offset points", fontsize=8, color=TEXT2)
        ax.set_xscale("log", base=2)
        ax.set_yscale("log", base=2)
        style(ax, "COMSOL threads (-np); 8 P-cores x 2 threads + 12 E-cores", "speedup over 1 thread")
        ax.set_title("2D: thread scaling of the solve", color=TEXT)
        ax.legend(fontsize=7.5, frameon=False)
        fig.tight_layout()
        fig.savefig(os.path.join(RES, "fig_exp4_threads.png"))
        plt.close(fig)

    # Experiment 5: memory against DOF, 2D (the accuracy set) and 3D
    fig, ax = plt.subplots(figsize=(6.4, 4.4))
    any3 = False
    for key in ("direct", "amg", "mf", "cg1", "dg4", "cudss"):
        for dim, ls, sname in ((2, ":", set_name), (3, "-", "3d")):
            pts = sorted([p for p in data if p["set"] == sname and p["m"] == key and p["dof"] and p["mem"]
                          and ok(p) and (p["dt"] is None or abs(p["dt"] - DIAG_DT.get(p["h"], -1)) < 1e-9)],
                         key=lambda p: p["dof"])
            if key == "cudss" and dim == 2:
                pts = []
            lab, col, mk, _ = METHODS[key]
            if pts:
                any3 |= dim == 3
                ax.plot([p["dof"] for p in pts], [p["mem"] for p in pts], color=col, lw=1.4, ls=ls, marker=mk, ms=6,
                        mec="white", mew=0.8, label=f"{lab}, {dim}D", zorder=3)
            killed = [p for p in data if p["set"] == sname and p["m"] == key and p["killed"] and p["dof"] and p["mem"]]
            for p in killed:
                ax.plot([p["dof"]], [p["mem"]], marker=mk, ms=8, mfc="white", mec=col, mew=1.4, ls="none", zorder=4)
                ax.annotate("stopped: " + p["killed"], (p["dof"], p["mem"]), xytext=(6, 4), textcoords="offset points",
                            fontsize=7, color=TEXT2)
    ax.set_xscale("log")
    ax.set_yscale("log")
    style(ax, "degrees of freedom", "peak working set [MB]")
    ax.set_title("Memory against problem size (dotted 2D, solid 3D)" if any3 else "Memory against problem size, 2D", color=TEXT)
    ax.legend(fontsize=6.5, frameon=False, ncol=2)
    fig.tight_layout()
    fig.savefig(os.path.join(RES, "fig_exp5_scaling.png"))
    plt.close(fig)

    # Experiment 5, 3D accuracy against cost
    if any(p["set"] == "3d" and p["err"] and p["err"] > 1e-12 for p in data):
        fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.2))
        for ax, xk, xl in ((axes[0], "solve", "solve time [s]"), (axes[1], "mem", "peak working set [MB]")):
            for key in ("direct", "amg", "mf", "cg1", "dg4"):
                series(ax, ladder(data, key, "3d"), key, xk, "err")
            ax.set_xscale("log")
            ax.set_yscale("log")
            style(ax, xl, "relative L2 error")
        ref3 = sorted({p["ref"] for p in data if p["set"] == "3d" and p["ref"]})
        axes[0].legend(fontsize=7.5, frameon=False)
        fig.suptitle(f"3D half model, pristine plate: error against cost, reference {', '.join(ref3)}", color=TEXT, fontsize=10)
        fig.tight_layout()
        fig.savefig(os.path.join(RES, "fig_exp5_3d_pareto.png"))
        plt.close(fig)
        rows3, _ = cost_at_error(data, "3d", ("direct", "amg", "mf", "cg1", "dg4"))
        if rows3:
            print("3D cost at target error:")
            for r in rows3:
                print("  " + r["method"].ljust(36) + "  ".join(
                    f"{int(t * 100)}%: {r[f'solve_s_at_{int(t * 100)}pct'] or '-'} s / {r[f'mem_mb_at_{int(t * 100)}pct'] or '-'} MB"
                    for t in targets))

    # Experiment 6: direct solvers on the same cases
    groups = {}
    for p in data:
        if p["m"] in ("direct", "pardiso", "cudss") and ok(p) and p["set"] in ("notched", "pristine", "3d"):
            groups.setdefault((p["dim"], p["set"], p["h"], p["dt"]), {})[p["m"]] = p
    out6 = []
    for (dim, sname, h, dt), g in sorted(groups.items()):
        if len(g) < 2 or "direct" not in g:
            continue
        for key in ("direct", "pardiso", "cudss"):
            if key in g:
                p = g[key]
                out6.append({"dim": dim, "plate": sname, "h_mm": h, "dt_ns": dt, "solver": METHODS[key][0],
                             "dof": p["dof"], "solve_s": p["solve"], "peak_ws_mb": p["mem"],
                             "gpu_added_mb": p["gpu"] if p["gpu"] is not None else "",
                             "speedup_vs_mumps": round(g["direct"]["solve"] / p["solve"], 2)})
    if out6:
        with open(os.path.join(RES, "exp6_direct_solvers.csv"), "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(out6[0]))
            w.writeheader()
            w.writerows(out6)
        print("direct solvers on the same cases (solve s, peak MB, GPU MB, speedup over MUMPS):")
        for r in out6:
            print(f"  {r['dim']}D h {r['h_mm']:.4g} dt {r['dt_ns']:.4g}: {r['solver']:<34} {r['solve_s']:8.2f} s"
                  f"  {r['peak_ws_mb']:7.0f} MB  GPU {r['gpu_added_mb'] if r['gpu_added_mb'] != '' else '-':>5}"
                  f"  x{r['speedup_vs_mumps']}")
    print("figures written to", RES)


if __name__ == "__main__":
    main()
