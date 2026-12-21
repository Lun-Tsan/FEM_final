"""Collect Lamb-plate runs into a summary table, signal CSVs and plots.

Usage (from the lamb_solver_compare folder):
    python -I collect.py [--ref CASE ...] [--plot CASE,CASE,...] [--plotname NAME]

For every runs/<case>/ folder it reads
  stdout.txt   META / HDR / SIG lines printed by the Java model
  batch.log    COMSOL's own log: DOFs, time steps, step size, Krylov iterations, memory, solution time
  runner.json  wall time, peak memory of the comsolbatch process, thread count, GPU memory (cuDSS)
and writes
  results/summary.csv         one row per case
  results/signals/<case>.csv  t and the four receiver channels (names from the HDR line)
--ref may be given several times (for example one 2D and one 3D reference). Each case is
compared with the reference of the same dimension and notch setting: relative L2 error of the
four receiver channels, on the reference's time grid (linear interpolation).
"""
import csv
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(HERE, "runs")
RES = os.path.join(HERE, "results")
SIGDIR = os.path.join(RES, "signals")


def read_text(path):
    if not os.path.exists(path):
        return ""
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-16", "cp950", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", "replace")


def to_mb(val, unit):
    v = float(val)
    return v * 1024 if unit.upper().startswith("G") else v


def parse_log(text):
    out = {}
    dofs = re.findall(r"Number of degrees of freedom solved for:\s*(\d+)", text)
    if dofs:
        out["dof"] = int(dofs[-1])
    m = re.search(r"Using \d+ sockets? with (\d+) cores", text)
    if m:
        out["cores"] = int(m.group(1))
    mem = re.findall(r"Memory:\s*(\d+)/(\d+)\s+(\d+)/(\d+)", text)
    peaks = [int(b) for a, b, c, d in mem]
    peaks += [to_mb(v, u) for v, u in re.findall(r"Physical memory:\s*([\d.]+)\s*(MB|GB)", text)]
    if peaks:
        out["log_peak_phys_mb"] = round(max(peaks), 1)
    vpeaks = [int(d) for a, b, c, d in mem]
    vpeaks += [to_mb(v, u) for v, u in re.findall(r"Virtual memory:\s*([\d.]+)\s*(MB|GB)", text)]
    if vpeaks:
        out["log_peak_virt_mb"] = round(max(vpeaks), 1)
    # the solver block that holds the step table: "<---- name ---- ... ----- name ---->"
    blocks = re.findall(r"<----(.*?)----->", text, re.S)
    stepped = [b for b in blocks if re.search(r"Step\s+Time\s+Stepsize", b)]
    sec = stepped[-1] if stepped else ""
    if sec:
        hdr = re.search(r"^\s*(Step\s+Time\s+Stepsize.*)$", sec, re.M).group(1).split()
        rows = [ln.split() for ln in sec.splitlines() if re.match(r"^\s*\d+\s+[0-9.eE+-]+\s+[0-9.eE+-]+\s", ln)]
        if rows:
            out["steps"] = max(int(r[0]) for r in rows)
            out["stepsize"] = float(rows[-1][2])
            if "LinIt" in hdr:
                # columns are right-aligned; rows may carry an extra flag ('out') after Stepsize
                k = len(hdr) - hdr.index("LinIt")
                try:
                    out["linit_total"] = int(rows[-1][-k])
                except (ValueError, IndexError):
                    pass
    sol_times = re.findall(r"Solution time:\s*([\d.]+)\s*s", sec)
    if sol_times:
        out["log_solution_s"] = float(sol_times[-1])
    return out


def parse_stdout(text):
    meta, sig, warns, hdr = {}, [], [], None
    for line in text.splitlines():
        if line.startswith("META,"):
            parts = line.split(",", 2)
            if len(parts) == 3:
                meta[parts[1]] = parts[2]
        elif line.startswith("SIG,"):
            sig.append([float(x) for x in line.split(",")[1:]])
        elif line.startswith("HDR,"):
            hdr = line.strip().split(",")[1:]
        elif line.startswith("WARN,"):
            warns.append(line[5:120])
    return meta, sig, warns, hdr or ["t", "R1vy", "R1vx", "R2vy", "R2vx"]


def interp(t_src, y_src, t):
    out, j = [], 0
    n = len(t_src)
    for tt in t:
        while j + 1 < n - 1 and t_src[j + 1] < tt:
            j += 1
        t0, t1 = t_src[j], t_src[min(j + 1, n - 1)]
        y0, y1 = y_src[j], y_src[min(j + 1, n - 1)]
        w = 0.0 if t1 == t0 else (tt - t0) / (t1 - t0)
        out.append(y0 + w * (y1 - y0))
    return out


def rel_l2(sig, ref):
    tr = [r[0] for r in ref]
    ts = [s[0] for s in sig]
    tmax = min(tr[-1], ts[-1])
    idx = [i for i, t in enumerate(tr) if t <= tmax + 1e-15]
    num = den = 0.0
    per = []
    for ch in range(1, 5):
        yr = [ref[i][ch] for i in idx]
        ys = interp(ts, [s[ch] for s in sig], [tr[i] for i in idx])
        n = sum((a - b) ** 2 for a, b in zip(ys, yr))
        d = sum(b * b for b in yr)
        per.append(math.sqrt(n / d) if d > 0 else float("nan"))
        num += n
        den += d
    return (math.sqrt(num / den) if den > 0 else float("nan")), per


def main():
    args = sys.argv[1:]
    refs = [args[i + 1] for i, a in enumerate(args) if a == "--ref" and i + 1 < len(args)]
    plot_cases = args[args.index("--plot") + 1].split(",") if "--plot" in args else []
    plot_name = args[args.index("--plotname") + 1] if "--plotname" in args else "signals"
    os.makedirs(SIGDIR, exist_ok=True)

    rows, sigs, groups = [], {}, {}
    for case in sorted(os.listdir(RUNS)):
        d = os.path.join(RUNS, case)
        if not os.path.isdir(d):
            continue
        meta, sig, warns, hdr = parse_stdout(read_text(os.path.join(d, "stdout.txt")))
        logi = parse_log(read_text(os.path.join(d, "batch.log")))
        runner = {}
        rj = os.path.join(d, "runner.json")
        if os.path.exists(rj):
            runner = json.loads(read_text(rj))
        dim = meta.get("dim", "2")
        notch = meta.get("notch", "1")
        groups[case] = (dim, notch)
        steps = logi.get("steps")
        gb, gp = runner.get("gpu_base_mb", -1), runner.get("gpu_peak_mb", -1)
        row = {
            "case": case,
            "dim": dim,
            "notch": notch,
            "method": meta.get("method", ""),
            "order": meta.get("order", ""),
            "h_mm": round(float(meta["h"]) * 1e3, 6) if "h" in meta else "",
            "dt_us": round(float(meta["dt"]) * 1e6, 6) if "dt" in meta else "",
            "linsolver": meta.get("linsolver", meta.get("timemethodexp", "")),
            "mass": meta.get("mass", ""),
            "killed": runner.get("killed", ""),
            "np": runner.get("np", ""),
            "num_elem": meta.get("num_elem", ""),
            "dof": logi.get("dof", ""),
            "steps": steps if steps is not None else "",
            "stepsize_ns": round(logi["stepsize"] * 1e9, 4) if "stepsize" in logi else "",
            "linit_per_step": round(logi["linit_total"] / steps, 2) if ("linit_total" in logi and steps) else "",
            "solve_s": round(float(meta["solve_s"]), 2) if "solve_s" in meta else "",
            "wall_s": runner.get("wall_s", ""),
            "peak_ws_mb": runner.get("peak_ws_mb", ""),
            "peak_private_mb": runner.get("peak_paged_mb", ""),
            "log_peak_phys_mb": logi.get("log_peak_phys_mb", ""),
            "log_peak_virt_mb": logi.get("log_peak_virt_mb", ""),
            "gpu_added_mb": round(gp - gb, 1) if (gb is not None and gp is not None and gb >= 0 and gp >= 0) else "",
            "cores": logi.get("cores", ""),
            "rows": len(sig),
            "failed": meta.get("solve_failed", ""),
            "warnings": " | ".join(warns),
        }
        rows.append(row)
        if sig:
            sigs[case] = sig
            with open(os.path.join(SIGDIR, case + ".csv"), "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(hdr)
                w.writerows(sig)

    ref_of = {groups[r]: r for r in refs if r in sigs}
    for row in rows:
        ref = ref_of.get(groups[row["case"]])
        if ref and row["case"] in sigs:
            tot, per = rel_l2(sigs[row["case"]], sigs[ref])
            row["ref"] = ref
            row["err_rel_l2"] = f"{tot:.4e}"
            row["err_R1_vert"], row["err_R1_x"], row["err_R2_vert"], row["err_R2_x"] = (f"{e:.3e}" for e in per)

    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(os.path.join(RES, "summary.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    show = ("case", "dof", "steps", "linit_per_step", "solve_s", "peak_ws_mb", "gpu_added_mb", "err_rel_l2", "failed")
    for r in rows:
        print(", ".join(f"{k}={r[k]}" for k in show if r.get(k) not in ("", None)))

    if plot_cases:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, axes = plt.subplots(2, 1, figsize=(9, 6), sharex=True)
        for case in plot_cases:
            if case not in sigs:
                continue
            s = sigs[case]
            t = [r[0] * 1e6 for r in s]
            axes[0].plot(t, [r[1] * 1e3 for r in s], lw=1, label=case)
            axes[1].plot(t, [r[3] * 1e3 for r in s], lw=1, label=case)
        axes[0].set_ylabel("R1 vertical velocity [mm/s]")
        axes[1].set_ylabel("R2 vertical velocity [mm/s]")
        axes[1].set_xlabel("t [µs]")
        axes[0].legend(fontsize=8)
        for ax in axes:
            ax.grid(alpha=0.3)
        fig.tight_layout()
        out = os.path.join(RES, plot_name + ".png")
        fig.savefig(out, dpi=130)
        print("plot:", out)


if __name__ == "__main__":
    main()
