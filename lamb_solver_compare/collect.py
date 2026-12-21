"""Collect the Lamb-plate runs: validate every run, tabulate it, compare it with a numerical reference.

Usage (from the lamb_solver_compare folder):
    python -I collect.py [--out DIR] [--ref CASE ...] [--runs DIR ...] [--list]

Reads   runs/<case>/stdout.txt, batch.log, runner.json, compile.txt and file times, and the same files in every
        extra run folder given with --runs (for example final_project/runs). A case name may appear in only one
        folder. Nothing in a run folder is written, and the old results/ folder is never written either.
Writes  into DIR (default results_v2/):
  summary.csv            one row per run folder, valid or not
  validity.csv           case, kind, status, valid, reasons: the audit trail of what was excluded and why
  reference_report.csv   every reference: its refinement ladder and the closest run of every other family
  references_used.json   which reference served which model
  signals/<case>.csv     receiver signals of every VALID run (files of runs that are no longer valid are removed)
  METRICS.md             definition of every column and what cannot be recovered from existing runs

Status of a run: completed, running, failed, timeout, memory_limit, deferred, incomplete. It is derived from
the evidence in the folder; a status word in runner.json is used only for placeholders that hold no output.
A run is VALID only if it is completed and passes every data check (METRICS.md). Only valid runs get an
error, and only against a valid reference of the same model, on the identical output time grid.

The error is the relative L2 difference from a NUMERICAL reference (the finest dG run of the same model),
pooled over the four receiver channels. It is not an error against an exact solution. How far each
reference can be trusted is in reference_report.csv; analyze.py turns that into a statement per model.

References: the defaults below are always used, so regenerating the summary cannot drop a model's
reference by accident. --ref CASE adds a reference or replaces the default for that case's model.
Exit code: 0, or 2 when a reference named with --ref is missing or not valid, 3 when runs/ is empty or a
--runs folder does not exist, 4 when a case name appears in two run folders.
"""
import argparse
import csv
import json
import math
import os
import re
import sys
import time
from datetime import datetime
from fractions import Fraction

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(HERE, "runs")
OLD_RESULTS = os.path.join(HERE, "results")
DEFAULT_OUT = os.path.join(HERE, "results_v2")
DEFAULT_REFS = ("p_dg4_h250", "dg4_h250", "d3_dg4_h1000")
STATUSES = ("completed", "running", "failed", "timeout", "memory_limit", "deferred", "incomplete")
# cfg keys of the standard sweeps; any other key makes a run non-standard (it changes the method or the model)
STANDARD_KEYS = {"method", "h", "dt", "tend", "notch", "mass", "direct", "order"}
HARMLESS_WARN = {"num_elem", "clear", "save"}        # warnings that cannot change the computed signals
RUNNING_GRACE_S = 20 * 60                            # no runner.json and files touched this recently: running
EARLY_FRACTION = 0.4                                 # window split for err_early / err_late (40 us in 2D)
WEAK_CHANNEL = 1e-6                                  # a channel with less energy than this x the strongest is "weak"
KNOWN_RENAMES = {("dg4_h500_pristine", "p_dg4_h500")}   # folder renamed by hand on 2026-12-20; runner.json keeps the old name
MONTHS = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}
TAG = r"\d+(?:p\d+)?"
NAME = re.compile(r"^(p_|d3_)?(direct|amg|mf|cg|pardiso|cudss|cg1c|cg1|dg\d)_h(" + TAG + r")(?:_dt(" + TAG + r"))?(?:_r(\d+))?$")
THREAD = re.compile(r"^thr_(.+)_np(\d+)$")
SMOKE = ("smoke_", "t2_", "t3_")
IMPLICIT_KEYS = ("direct", "pardiso", "cudss", "amg", "cg", "mf")
GRID3D_X = (0.0, 7.5, 12.5, 25.0, 39.5, 40.5, 55.0)   # 3D template block edges along the plate [mm]; the last edge is lx
GRID3D_Y = (0.0, 2.5, 5.0)                            # across the plate [mm]; the last edge is w


def family(key):
    """Discretisation family: the implicit linear solvers share one discretisation."""
    return "implicit" if key in IMPLICIT_KEYS else key


def inplane_count_3d(h_mm, lx_mm=70.0, w_mm=30.0):
    """Elements of the mapped mesh on the bottom face of the 3D model: each block edge is cut into ceil(length / h)."""
    def count(edges):
        return sum(int(math.ceil(round((b - a) / h_mm, 9))) for a, b in zip(edges, edges[1:]))
    return count(GRID3D_X + (lx_mm,)) * count(GRID3D_Y + (w_mm,))


def read_text(path):
    """UTF-16 only with a byte-order mark; otherwise UTF-8, then cp950. A UTF-8 file cut inside a
    character (a killed run) is decoded with replacement instead of being misread."""
    if not os.path.exists(path):
        return ""
    raw = open(path, "rb").read()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        if e.start >= len(raw) - 4:
            return raw.decode("utf-8-sig", "replace")
    try:
        return raw.decode("cp950")
    except UnicodeDecodeError:
        return raw.decode("utf-8", "replace")


def tag_num(s):
    return float(s.replace("p", "."))


def fnum(v):
    """Canonical text of a number-like value, so 250e-6 and 0.00025 compare equal."""
    try:
        return "%.12g" % float(v)
    except (TypeError, ValueError):
        return str(v)


def parse_cfg(text):
    out = {}
    for kv in (text or "").split(";"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            out[k.strip()] = v.strip()
    out.pop("outdir", None)
    return out


def parse_stdout(text):
    meta, phases, warns, hdr, rows, bad = {}, [], [], None, [], 0
    for line in text.splitlines():
        if line.startswith("META,"):
            parts = line.split(",", 2)
            if len(parts) == 3:
                if parts[1] == "phase":
                    phases.append(parts[2].strip())
                meta[parts[1]] = parts[2].strip()
        elif line.startswith("SIG,"):
            try:
                vals = [float(x) for x in line.split(",")[1:]]
            except ValueError:
                bad += 1
                continue
            if len(vals) != 5:
                bad += 1
                continue
            rows.append(vals)
        elif line.startswith("HDR,"):
            hdr = line.strip().split(",")[1:]
        elif line.startswith("WARN,"):
            parts = line.split(",", 2)
            warns.append((parts[1] if len(parts) > 1 else "?", (parts[2] if len(parts) > 2 else "")[:160]))
    sig = np.array(rows, dtype=float) if rows else None
    return {"meta": meta, "phases": phases, "warns": warns, "hdr": hdr, "sig": sig, "bad_sig": bad}


def _clock(text):
    """Seconds between the log's first time stamp and the first 'Started at' stamp (1 s resolution)."""
    # Java prints a narrow no-break space before AM/PM, hence \s everywhere
    a = re.search(r"^\w{3}\s+(\w{3})\s+(\d{1,2})\s+(\d\d):(\d\d):(\d\d)\s+\S+\s+(\d{4})\s*$", text, re.M)
    b = re.search(r"Started at\s+(\w{3})\s+(\d{1,2}),\s*(\d{4}),\s*(\d{1,2}):(\d\d):(\d\d)\s*(AM|PM)", text)
    if not (a and b) or a.group(1) not in MONTHS or b.group(1) not in MONTHS:
        return None
    t0 = datetime(int(a.group(6)), MONTHS[a.group(1)], int(a.group(2)), int(a.group(3)), int(a.group(4)), int(a.group(5)))
    hh = int(b.group(4)) % 12 + (12 if b.group(7) == "PM" else 0)
    t1 = datetime(int(b.group(3)), MONTHS[b.group(1)], int(b.group(2)), hh, int(b.group(5)), int(b.group(6)))
    dt = (t1 - t0).total_seconds()
    return dt if 0 <= dt < 86400 else None


def _summary_mb(value, unit):
    """COMSOL block summaries: 'MB' values are exact MiB; 'x.xx GB' is the MiB value / 1000, rounded.
    For GB the lower end of the rounding interval is returned, so a summary never inflates a peak."""
    v = float(value)
    if unit == "GB":
        decimals = len(value.split(".")[1]) if "." in value else 0
        return 1000.0 * (v - 0.5 * 10 ** (-decimals))
    return v


def parse_log(text):
    """Everything taken from COMSOL's own log. Memory in MiB ('MB' in the log equals MiB; 'virtual' is
    the commit charge, the same quantity as the OS pagefile counter)."""
    out = {}
    lines = text.splitlines()
    dofs = re.findall(r"Number of degrees of freedom solved for:\s*(\d+)", text)
    if dofs:
        out["dof"] = int(dofs[-1])
    m = re.search(r"Using \d+ sockets? with (\d+) cores? in total", text)
    if m:
        out["cores"] = int(m.group(1))
    m = re.search(r"Geometry shape function:\s*(.+)", text)
    if m:
        out["geom_shape"] = m.group(1).strip()
    m = re.search(r"^(Time-[\w-]+ solver \(.*?\))", text, re.M)
    if m:
        out["time_method"] = m.group(1)
    out["sym_matrix_msgs"] = len(re.findall(r"Symmetric matrices found", text))
    out["cudss_used"] = 1 if re.search(r"^Using cuDSS", text, re.M) else 0
    m = re.search(r"^(GPU device \d+: .+)$", text, re.M)
    if m:
        out["gpu_device"] = m.group(1).strip()
    out["elem_counts"] = [int(x) for x in re.findall(r"^Number of elements:\s*(\d+)", text, re.M)]

    # the time-dependent solver block: from the last '<----' header before the step table to its '---->' end
    block_start, table_at, block_end, hdr = None, None, None, None
    for i, ln in enumerate(lines):
        if ln.startswith("<----"):
            block_start = i
        elif re.match(r"^Step\s+Time\s+Stepsize", ln):
            table_at, hdr = i, ln.split()
            break
    if table_at is not None:
        last = None
        for j in range(table_at + 1, len(lines)):
            ln = lines[j]
            if re.match(r"^\s*\d+\s+[0-9.eE+-]+\s+[0-9.eE+-]+(\s|$)", ln):
                last = ln.split()
            elif ln.startswith("-----") and ln.rstrip().endswith("---->"):
                block_end = j
                break
        if last:
            try:
                out["steps"] = int(last[0])
                out["last_time"] = float(last[1])
                out["stepsize"] = float(last[2])
            except ValueError:
                pass
            for name, key in (("Res", "res_evals"), ("Sol", "linsolves"), ("LinIt", "linit_total")):
                if name in hdr:
                    k = len(hdr) - hdr.index(name)     # columns are right-aligned; an 'out' flag may sit after Stepsize
                    try:
                        out[key] = int(last[-k])
                    except (ValueError, IndexError):
                        pass
        tail = "\n".join(lines[table_at:block_end if block_end is not None else len(lines)])
        sol = re.findall(r"Solution time:\s*([\d.]+)\s*s", tail)
        if sol:
            out["solver_s"] = float(sol[-1])
    if block_start is None or table_at is None:
        block_start = None

    mem, summ = [], []        # (line, cur_phys, peak_phys, cur_virt, peak_virt); (line, kind, MiB)
    for i, ln in enumerate(lines):
        m = re.match(r"^Memory:\s*(\d+)/(\d+)\s+(\d+)/(\d+)", ln)
        if m:
            mem.append((i, int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))))
            continue
        m = re.match(r"^(Physical|Virtual) memory:\s*([\d.]+)\s*(MB|GB)", ln)
        if m:
            summ.append((i, m.group(1), _summary_mb(m.group(2), m.group(3)), m.group(3)))
    for kind, col, key in (("Physical", 2, "phys"), ("Virtual", 4, "virt")):
        vals = [r[col] for r in mem] + [s[2] for s in summ if s[1] == kind]
        if vals:
            out["peak_" + key] = round(max(vals), 1)
        if any(s[1] == kind and s[3] == "GB" for s in summ):
            out["rounded_gb_summary"] = 1
    if block_start is not None and mem:
        before = [r for r in mem if r[0] < block_start]
        end = block_end if block_end is not None else len(lines)
        inside = [r for r in mem if block_start <= r[0] <= end]
        block_summ = [s for s in summ if block_start <= s[0] <= end]
        if before:
            b = before[-1]
            for key, cur_col, peak_col, kind in (("phys", 1, 2, "Physical"), ("virt", 3, 4, "Virtual")):
                out["base_" + key] = b[cur_col]                    # level just before the solver block
                base_peak = b[peak_col]
                cand = [r[cur_col] for r in inside] + [r[peak_col] for r in inside if r[peak_col] > base_peak]
                cand += [s[2] for s in block_summ if s[1] == kind]  # the block summary is the block's own peak
                if cand:
                    out["solve_peak_" + key] = round(max(cand), 1)
    m = re.search(r"^Time:\s*([\d.]+)\s*s", text, re.M)
    if m:
        out["compile_eq_s"] = float(m.group(1))
    m = re.search(r"Class run time:\s*([\d.]+)\s*s", text)
    if m:
        out["class_run_s"] = float(m.group(1))
    pre = _clock(text)
    if pre is not None:
        out["prep_s"] = pre
    return out


def kind_of(case):
    if THREAD.match(case):
        return "thread"
    if case.startswith(SMOKE):
        return "smoke"
    if NAME.match(case):
        return "benchmark"
    return "other"


def method_id(meta, cfg):
    """Method key from what the run reports (not from its name), plus every non-standard option."""
    m, ls = meta.get("method", ""), meta.get("linsolver", "")
    order = meta.get("order", "")
    if m == "imp_direct":
        key = ls if ls in ("pardiso", "cudss") else ("direct" if ls == "mumps" else "direct:" + ls)
    elif m == "imp_amg":
        key = "amg" if ls == "cg+amg" else "amg:" + ls
    elif m == "imp_mf":
        key = "mf" if ls == "cg+none,matrixfree" else "mf:" + ls
    elif m == "imp_cg":
        key = "cg" if ls in ("cg+none,sparse", "cg+none") else "cg:" + ls
    elif m == "exp_cg":
        key = "cg1c" if meta.get("mass", "lumped") == "consistent" else "cg1"
    elif m == "exp_dg":
        key = "dg" + (order or "?")
    else:
        key = m or "unknown"
    extra = []
    if m.startswith("imp_") and order not in ("", "2s"):
        extra.append("order=" + order)
    for k in sorted(cfg):
        if k not in STANDARD_KEYS:
            extra.append("%s=%s" % (k, cfg[k]))
    return key, ";".join(extra)


def run_status(d, runner, so, now):
    """Derived from the evidence in the folder. A status word written in runner.json is honoured only
    for a placeholder (no output and no exit code) and never as 'completed'."""
    if runner is None:
        cls = [f for f in os.listdir(d) if f.endswith(".class")]
        if not cls and read_text(os.path.join(d, "compile.txt")).strip():
            return "failed"                                   # compile failure: run_case.ps1 stops before runner.json
        newest = max((os.path.getmtime(os.path.join(d, f)) for f in os.listdir(d)), default=0)
        return "running" if now - newest < RUNNING_GRACE_S else "incomplete"
    if not isinstance(runner, dict) or runner.get("_unreadable"):
        return "incomplete"
    killed = str(runner.get("killed") or "").strip().lower()
    word = str(runner.get("status") or "").strip().lower()
    if not so["meta"] and runner.get("exit") is None:
        if word == "deferred" or killed.startswith("deferred"):
            return "deferred"
        cls = [f for f in os.listdir(d) if f.endswith(".class")]
        if word == "failed" or (not cls and read_text(os.path.join(d, "compile.txt")).strip()):
            return "failed"
        return "incomplete"
    if killed.startswith("memory cap") or word == "memory_limit":
        return "memory_limit"
    if killed.startswith("time cap") or word == "timeout":
        return "timeout"
    if killed:
        return "deferred" if killed.startswith("deferred") else "failed"
    if runner.get("exit") != 0:
        return "failed"
    if so["meta"].get("solve_failed") or any(p in ("failed", "config_error") for p in so["phases"]):
        return "failed"
    if "done" not in so["phases"]:
        return "incomplete"
    return "completed"


def load_run(case, d, now, source="runs"):
    so = parse_stdout(read_text(os.path.join(d, "stdout.txt")))
    lg = parse_log(read_text(os.path.join(d, "batch.log")))
    rj = os.path.join(d, "runner.json")
    runner = None
    if os.path.exists(rj):
        try:
            runner = json.loads(read_text(rj))
        except ValueError:
            runner = {"_unreadable": True}
        if not isinstance(runner, dict):
            runner = {"_unreadable": True}
    meta, sig = so["meta"], so["sig"]
    kind = kind_of(case)
    status = run_status(d, runner, so, now)
    runner = runner or {}
    cfg = parse_cfg(runner.get("cfg", ""))
    reasons, notes = [], []
    named = NAME.match(THREAD.match(case).group(1) if THREAD.match(case) else case)
    template = runner.get("template") or ("LambPlate3D" if (meta.get("dim") == "3" or (named and named.group(1) == "d3_")) else "LambPlate2D")

    def num(key):
        if key not in meta:
            return None
        try:
            return float(meta[key])
        except ValueError:
            reasons.append("bad_meta_value:" + key)
            return None

    try:
        dim = int(meta.get("dim", "3" if template == "LambPlate3D" else "2"))
    except ValueError:
        dim = 3 if template == "LambPlate3D" else 2
        reasons.append("bad_meta_value:dim")
    notch = int(meta["notch"]) if meta.get("notch") in ("0", "1") else None
    set_name = ("%dd_%s" % (dim, "notched" if notch == 1 else "pristine")) if notch is not None else ""
    if not meta and named:
        dim, guess = {None: (2, 1), "p_": (2, 0), "d3_": (3, 0)}[named.group(1)]
        set_name = "%dd_%s (from the folder name)" % (dim, "notched" if guess == 1 else "pristine")
    h, dt, tend, dtout, study_run = num("h"), num("dt"), num("tend"), num("dtout"), num("solve_s")
    key, variant = method_id(meta, cfg) if meta else ("unknown", "")
    np_explicit = False
    if status == "completed":
        for k in ("method", "h", "tend", "dtout", "notch", "solve_s", "rows"):
            if k not in meta:
                reasons.append("missing_meta:" + k)
        if (template == "LambPlate3D") != (dim == 3):
            reasons.append("template_dim_mismatch")
        for wkey, _ in so["warns"]:
            if wkey not in HARMLESS_WARN:
                reasons.append("warn:" + wkey)
        for s in ("sel_src", "sel_rcv1", "sel_rcv2"):
            if meta.get(s) != "1":
                reasons.append("selection_count:%s=%s" % (s, meta.get(s, "missing")))
        if meta.get("store") != "selection":
            reasons.append("store_not_selection")
        if meta.get("runmode") != "study":
            reasons.append("runmode_not_study")
        if "dof" not in lg:
            reasons.append("no_dof_in_log")
        if str(runner.get("status") or "").strip().lower() not in ("", "completed"):
            reasons.append("runner_status_contradicted:" + str(runner.get("status")))
        rcase = runner.get("case")
        if rcase and rcase != case:
            if (rcase, case) in KNOWN_RENAMES:
                notes.append("folder renamed from " + rcase)
            else:
                reasons.append("runner_case_mismatch:" + str(rcase))
        if cfg.get("method") and cfg.get("method") != meta.get("method"):
            reasons.append("runner_cfg_mismatch")
        if so["hdr"] is None or len(so["hdr"]) != 5 or so["hdr"][0] != "t":
            reasons.append("bad_signal_header")
        if so["bad_sig"]:
            reasons.append("unparsable_signal_lines:%d" % so["bad_sig"])
        if sig is None:
            reasons.append("no_signal")
        else:
            n = sig.shape[0]
            if meta.get("rows") not in (None, str(n)):
                reasons.append("rows_meta_mismatch:%s_vs_%d" % (meta.get("rows"), n))
            if not np.isfinite(sig).all():
                reasons.append("nonfinite_values")
            t = sig[:, 0]
            if n > 1 and not (np.diff(t) > 0).all():
                reasons.append("time_not_increasing")
            if tend and dtout:
                tol = 1e-3 * dtout
                n_exp = int(round(tend / dtout)) + 1
                if n != n_exp:
                    reasons.append("sample_count:%d_expected_%d" % (n, n_exp))
                if abs(t[0]) > tol:
                    reasons.append("time_start_not_zero")
                if abs(t[-1] - tend) > tol:
                    reasons.append("end_time:%.6g_expected_%.6g" % (t[-1], tend))
                if n == n_exp and np.abs(t - np.arange(n) * dtout).max() > tol:
                    reasons.append("nonuniform_time_grid")
            else:
                reasons.append("no_time_grid_to_check")
            if np.isfinite(sig).all():
                energy = (sig[:, 1:] ** 2).sum(axis=0)
                for j in range(4):
                    if energy[j] <= WEAK_CHANNEL * energy.max():
                        reasons.append("weak_channel:" + (so["hdr"][j + 1] if so["hdr"] and len(so["hdr"]) == 5 else str(j + 1)))
        req = str(runner.get("np") or "")
        mt = THREAD.match(case)
        if mt and not NAME.match(mt.group(1)):
            reasons.append("name_unparsed")
        if (req or mt) and lg.get("cores") is None:
            reasons.append("cores_unverified")
        if req and lg.get("cores") is not None and req.isdigit() and int(req) != lg["cores"]:
            reasons.append("cores_mismatch:%s_requested_%d_used" % (req, lg["cores"]))
        np_explicit = kind == "benchmark" and bool(req)    # judged in main() against the sweeps, which name no count
        if mt and lg.get("cores") is not None and int(mt.group(2)) != lg["cores"]:
            reasons.append("name_np_mismatch")
        if key == "cudss" and not lg.get("cudss_used"):
            reasons.append("cudss_not_used")
        if meta.get("method", "").startswith("imp_") and dt and lg.get("stepsize") and abs(lg["stepsize"] - dt) > 1e-6 * dt:
            reasons.append("stepsize_differs_from_dt")
        if not (isinstance(runner.get("peak_ws_mb"), (int, float)) and runner["peak_ws_mb"] > 0):
            reasons.append("no_memory_measured")
        if not (study_run and study_run > 0 and isinstance(runner.get("wall_s"), (int, float)) and runner["wall_s"] > 0):
            reasons.append("no_time_measured")
        if named and kind in ("benchmark", "thread"):
            prefix, tagm, tagh, tagdt, _ = named.groups()
            want = {None: (2, 1), "p_": (2, 0), "d3_": (3, 0)}[prefix]
            if (dim, notch) != want:
                reasons.append("name_model_mismatch")
            if tagm != key:
                reasons.append("name_method_mismatch:%s_is_%s" % (tagm, key))
            if variant:
                reasons.append("nonstandard_option:" + variant)
            if h is None or abs(h * 1e6 - tag_num(tagh)) > 1e-6:
                reasons.append("name_h_mismatch")
            if tagdt is not None and (dt is None or abs(dt * 1e9 - tag_num(tagdt)) > 1e-6):
                reasons.append("name_dt_mismatch")
            if tagdt is None and meta.get("method", "").startswith("imp_"):
                reasons.append("name_dt_missing")
    else:
        reasons.append("status:" + status)
    valid = status == "completed" and not reasons

    steps = lg.get("steps")
    java = [f for f in os.listdir(d) if f.endswith(".java")]
    jcomp = None
    if java:
        cls = os.path.join(d, java[0][:-5] + ".class")
        if os.path.exists(cls):
            jd = os.path.getmtime(cls) - os.path.getmtime(os.path.join(d, java[0]))
            jcomp = round(jd, 2) if 0 < jd < 600 else None
    gb, gp = runner.get("gpu_base_mb", -1), runner.get("gpu_peak_mb", -1)
    geometry = tuple(sorted((k, fnum(v)) for k, v in cfg.items() if k not in STANDARD_KEYS and k not in ("dtout",)))
    model = (template, dim, notch, fnum(tend), fnum(dtout), tuple(so["hdr"] or ()), geometry)
    cores = lg.get("cores")
    config = "|".join(str(x) for x in (template, key, variant, "h=" + fnum(h), "dt=" + fnum(dt), "notch=%s" % notch,
                                      "tend=" + fnum(tend), "cores=%s" % cores))
    hmin = None
    elems = lg.get("elem_counts") or []
    if dim == 3 and h and len(elems) >= 2 and elems[-1] > elems[0]:
        # the lower 0.5 mm layer is swept first, then the upper one, on the same in-plane mesh
        try:
            nxy = inplane_count_3d(h * 1e3, float(cfg.get("lx", 0.07)) * 1e3, float(cfg.get("w", 0.03)) * 1e3)
        except ValueError:
            nxy = 0
        if nxy and elems[0] % nxy == 0 and (elems[-1] - elems[0]) % nxy == 0:
            lg["layers_lower"], lg["layers_upper"] = elems[0] // nxy, (elems[-1] - elems[0]) // nxy
        else:
            f = Fraction(elems[0], elems[-1] - elems[0]).limit_denominator(32)   # fallback: the ratio only
            lg["layers_lower"], lg["layers_upper"] = f.numerator, f.denominator
            notes.append("layer counts from their ratio only")
    if h:
        hmin = min(h * 1e3, 0.5)
        if dim == 3 and lg.get("layers_lower"):
            hmin = min(h * 1e3, 0.5 / max(lg["layers_lower"], lg["layers_upper"]))
    mass_reported = "mass" in meta

    def r(v, nd=3):
        return "" if v is None else round(v, nd)

    row = {
        "case": case, "source": source, "kind": kind, "status": status, "valid": int(valid), "invalid_reasons": ";".join(reasons),
        "notes": ";".join(notes), "set": set_name, "is_reference": 0, "is_reference_config": 0, "dim": dim,
        "notch": "" if notch is None else notch, "template": template,
        "method": meta.get("method", ""), "method_key": key, "variant": variant, "order": meta.get("order", ""),
        "mass": meta.get("mass", "lumped" if meta.get("method") == "exp_cg" else ""),
        "mass_reported": int(mass_reported) if meta.get("method") == "exp_cg" else "",
        "linsolver": meta.get("linsolver", ""), "precond": meta.get("precond", ""),
        "time_integrator": meta.get("timemethodexp", "genalpha" if meta.get("method", "").startswith("imp_") else ""),
        "h_mm": r(h * 1e3, 6) if h else "", "h_min_thickness_mm": r(hmin, 6),
        "layers_lower": lg.get("layers_lower", ""), "layers_upper": lg.get("layers_upper", ""),
        "dt_ns": r(dt * 1e9, 6) if dt else "", "stepsize_ns": r(lg["stepsize"] * 1e9, 5) if "stepsize" in lg else "",
        "tend_us": r(tend * 1e6, 6) if tend else "", "dtout_ns": r(dtout * 1e9, 6) if dtout else "",
        "np_requested": runner.get("np", ""), "cores_used": "" if cores is None else cores,
        "num_elem": meta.get("num_elem", ""), "dof": lg.get("dof", ""), "steps": "" if steps is None else steps,
        "res_evals": lg.get("res_evals", ""), "linsolves": lg.get("linsolves", ""), "linit_total": lg.get("linit_total", ""),
        "linit_per_step": round(lg["linit_total"] / steps, 3) if ("linit_total" in lg and steps) else "",
        "linsolves_per_step": round(lg["linsolves"] / steps, 3) if ("linsolves" in lg and steps) else "",
        "study_run_s": r(study_run, 6), "solver_s_log": lg.get("solver_s", ""), "compile_eq_s_log": lg.get("compile_eq_s", ""),
        "class_run_s_log": lg.get("class_run_s", ""), "prep_s_log": lg.get("prep_s", ""),
        "java_compile_s_est": "" if jcomp is None else jcomp, "mesh_s": "unavailable",
        "wall_s": runner.get("wall_s", ""),
        "time_per_step_ms": round(1e3 * study_run / steps, 4) if (study_run and steps) else "",
        "peak_ws_mib": runner.get("peak_ws_mb", ""), "peak_pagefile_mib": runner.get("peak_paged_mb", ""),
        "child_peak_ws_mib": runner.get("child_peak_mb", ""),
        "log_peak_phys_mib": lg.get("peak_phys", ""), "log_peak_commit_mib": lg.get("peak_virt", ""),
        "log_base_phys_mib": lg.get("base_phys", ""), "log_solve_peak_phys_mib": lg.get("solve_peak_phys", ""),
        "incr_phys_mib": round(lg["solve_peak_phys"] - lg["base_phys"], 1) if ("solve_peak_phys" in lg and "base_phys" in lg) else "",
        "log_base_commit_mib": lg.get("base_virt", ""), "log_solve_peak_commit_mib": lg.get("solve_peak_virt", ""),
        "incr_commit_mib": round(lg["solve_peak_virt"] - lg["base_virt"], 1) if ("solve_peak_virt" in lg and "base_virt" in lg) else "",
        "log_rounded_gb_summary": lg.get("rounded_gb_summary", 0),
        "gpu_devicewide_added_mib_est": round(gp - gb, 1) if (isinstance(gb, (int, float)) and isinstance(gp, (int, float)) and gb >= 0 and gp >= 0) else "",
        "cudss_used": lg.get("cudss_used", ""), "gpu_device": lg.get("gpu_device", ""),
        "sym_matrix_msgs": lg.get("sym_matrix_msgs", ""), "log_time_method": lg.get("time_method", ""),
        "geom_shape": lg.get("geom_shape", ""), "rows": "" if sig is None else sig.shape[0],
        "ref": "", "err_rel_l2": "", "err_samples": "", "err_ch1": "", "err_ch2": "", "err_ch3": "", "err_ch4": "",
        "err_early": "", "err_late": "", "late_share_of_sqdiff": "", "ref_last_change": "", "err_note": "",
        "vs_direct_l2": "", "vs_direct_case": "",
        "warnings": " | ".join("%s: %s" % w for w in so["warns"]), "stop_note": str(runner.get("killed") or ""),
        "config_id": config, "start": runner.get("start", ""), "cfg": runner.get("cfg", ""),
    }
    clean = valid and sig is not None and sig.ndim == 2 and sig.shape[1] == 5
    return {"row": row, "sig": sig if clean else None, "hdr": so["hdr"], "model": model, "valid": valid,
            "key": key, "variant": variant, "h": h, "dt": dt, "tend": tend, "step": lg.get("stepsize"),
            "config": config, "kind": kind, "np_explicit": np_explicit}


def broken_run(case, err, source="runs"):
    named = NAME.match(case)
    return {"row": {"case": case, "source": source, "kind": kind_of(case), "status": "incomplete", "valid": 0,
                    "invalid_reasons": "collect_error:%s:%s" % (type(err).__name__, str(err)[:120]),
                    "set": "", "method_key": "unknown", "stop_note": "", "config_id": "broken:" + case},
            "sig": None, "hdr": None, "model": None, "valid": False, "key": "unknown", "variant": "", "h": None,
            "dt": None, "tend": None, "step": None, "config": "broken:" + case, "kind": kind_of(case), "named": bool(named)}


def same_grid(a, b):
    return a.shape == b.shape and np.abs(a[:, 0] - b[:, 0]).max() <= 1e-3 * (b[1, 0] - b[0, 0])


def rel_l2(a, ref):
    """Pooled relative L2 difference over the four channels, plus per-channel values (None for a channel
    whose reference energy is below 1e-3 of the strongest channel: a relative error of nearly nothing)."""
    d2 = (a[:, 1:] - ref[:, 1:]) ** 2
    r2 = ref[:, 1:] ** 2
    tot = math.sqrt(d2.sum() / r2.sum())
    e = r2.sum(axis=0)
    per = [math.sqrt(d2[:, j].sum() / e[j]) if e[j] >= 1e-3 * e.max() else None for j in range(4)]
    return tot, per, d2, r2


METRICS = """# Columns of summary.csv

Written by collect.py. One row per folder in runs/. Units are in the column names. A blank cell means not
applicable or not available; `unavailable` means the existing runs do not record it.

## Which rows may be used
- kind: benchmark (standard sweep names), thread (thr_*), smoke (smoke_*, t2_*, t3_*), other.
- status: completed, running, failed, timeout, memory_limit, deferred, incomplete. Derived from the files:
  runner.json, exit code, killed note, META solve_failed, META phase lines, compile.txt, file times.
  deferred = a hand-written placeholder that makes a sweep skip the case; it is neither a timeout nor out of memory.
  memory_limit and timeout = stopped by the runner's caps. An out-of-memory error inside COMSOL shows as failed.
- valid = 1 only if status is completed and every check passed: runner.json readable and consistent with the
  folder, exit code 0, no solve_failed, META phase done, required META keys present and numeric, no warning that
  can change the result, one source and one entity per receiver selected, fields stored at the receivers only,
  study run mode, DOF found in the log, 5-column signal header, every SIG line parsable, sample count =
  tend/dtout + 1, time starts at 0, increases strictly, ends at tend and sits on the uniform output grid, all
  values finite, no channel with almost no signal, thread count read from the log and as requested, cuDSS
  confirmed by the log for cuDSS runs, implicit step size in the log equal to the requested dt, time and memory
  measured, no non-standard cfg option, and the folder name agrees with the reported model, method, h and dt.
  A benchmark run that names its thread count (np) is valid only if that count equals the core count the
  sweeps used without naming one; notes then says so.
  invalid_reasons lists every failed check. Analyses use valid rows only.
- source: the run folder the case came from: runs, or an extra folder given with --runs.
- is_reference: the run is a reference. is_reference_config: the run has the same configuration as a reference
  (a repeat of it); neither gets an error.

## Error
- err_rel_l2: sqrt(sum (u - u_ref)^2 / sum u_ref^2) over the four receiver channels and the whole record.
  Pooled means the channels count by their energy: the vertical channels carry most of it.
  u_ref is a NUMERICAL reference (column ref), not an exact solution. Computed only when the run and the
  reference are both valid, describe the same model (template, dimension, notch, end time, output step,
  channels, model keys of the cfg) and share the identical time grid (err_samples samples). Otherwise empty,
  with err_note saying why.
- err_ch1..4: each channel alone (order of the signal header); blank for a channel whose reference energy is
  below 1e-3 of the strongest channel.
- err_early, err_late: over t <= 40 % of the record and over the rest, each normalised by the reference in its
  own window. late_share_of_sqdiff: fraction of the squared difference in the late window.
- ref_last_change: difference between the reference and the next coarser run of its family (fraction of the
  reference norm). It is the size of the last refinement step, not a bound on the reference's error; see
  reference_report.csv for the whole ladder and for the closest run of every other family.
- vs_direct_l2: for implicit runs with another linear solver, the difference from the MUMPS run with the same
  model, mesh and time step. It measures linear-solver consistency, not accuracy.

## Time (all for a fixed simulated time span; none is a convergence measure by itself)
- study_run_s: wall time of study.run() measured in the Java model with System.nanoTime: equation compilation
  (about 1 s), assembly, time stepping, storing output. Excludes geometry, meshing and reading the signals.
  The timer is precise; the run is not repeatable to better than about 10 % (see timing_repeats.csv).
- solver_s_log: COMSOL's 'Solution time' of the time-dependent solver block. Whole seconds.
- compile_eq_s_log: COMSOL's 'Time' of the Compile Equations block. Whole seconds.
- class_run_s_log: COMSOL's 'Class run time': the whole Java model run. Whole seconds.
- prep_s_log: from the log's first time stamp to the start of equation compilation: start-up, model building,
  geometry and meshing together, 1 s resolution. mesh_s alone is unavailable for existing runs.
- java_compile_s_est: estimate of the Java compile time from file times (class file minus java file).
- wall_s: whole comsolbatch process measured by the runner: start-up, model, mesh, solve, signal read-out.
  It does not include the Java compile. It carries a model-build time that differs between physics interfaces.
- steps, stepsize_ns: last row of the solver's step table. time_per_step_ms = study_run_s / steps.
- res_evals, linsolves, linit_total: cumulative counters of the step table (columns Res, Sol, LinIt).
  linsolves_per_step is 1 for most implicit runs and 2 where the nonlinear solver took a second iteration
  (seen in matrix-free runs with many Krylov iterations). linit_per_step = linit_total / steps: Krylov
  iterations per time step, summed over the linear solves of that step. It measures linear-solver
  convergence, not the accuracy of the solution, and exists only for iterative solvers. The Krylov
  tolerance is COMSOL's default and is not recorded.

## Memory (MiB = 1024^2 bytes; the runner's and COMSOL's 'MB' are both MiB)
- peak_ws_mib: peak working set of the comsolbatch process (OS counter PeakWorkingSet64). It contains the
  COMSOL runtime, the JVM, the model and the mesh. It is NOT the size of the matrices. Repeats of one
  configuration differ by up to about 80 MiB, and runs on one mesh and solver by up to about 170 MiB.
- peak_pagefile_mib: OS counter PeakPagedMemorySize64: the peak commit charge (private memory).
- child_peak_ws_mib: largest working-set sum of child processes seen while polling (comsolmethodexec, about
  60 MiB); not included in the two columns above.
- log_peak_phys_mib / log_peak_commit_mib: largest value in COMSOL's log: detailed 'Memory: cur/peak cur/peak'
  lines and block summaries ('x MB' exact, 'x.xx GB' = MiB / 1000 rounded; the lower end of the rounding
  interval is used). COMSOL's 'virtual memory' is the commit charge. A cross-check only: the log is written at
  progress updates and falls 5 MiB or more below the OS peak in about a quarter of the runs (up to about
  55 MiB), so peak_ws_mib is the primary peak.
- log_base_*_mib: the current level just before the time-dependent solver block starts.
  log_solve_peak_*_mib: the highest level inside that block (its summary line or its detailed lines).
- incr_phys_mib / incr_commit_mib: solve peak minus base level: what the solve phase added. Limits: the OS
  and Java garbage collection move the working set, the base differs by tens of MiB between identical runs,
  and the increment contains solver work space and stored output as well as matrices. Increments below about
  150 MiB do not separate methods.
- gpu_devicewide_added_mib_est: for cuDSS runs, highest minus first 'memory.used' of the whole card, sampled
  with nvidia-smi about every 1.3 s. An estimate: it includes the CUDA context, other programs on the GPU change
  it, and short peaks can be missed.
- cudss_used: 1 if the log says 'Using cuDSS'.

## Evidence of the configuration actually used
- cores_used ('Using 1 socket with N cores'), geom_shape, log_time_method, sym_matrix_msgs (count of
  'Symmetric matrices found'; it is printed when a matrix is assembled, so it is 0 for matrix-free and for dG
  runs), linsolver and precond (the requested values echoed by the model, not read back), time_integrator, mass
  (mass_reported = 0: the run did not print it and the Explicit Dynamics default, lumped, is assumed).
- h_min_thickness_mm: smallest element size through the thickness: min(h, 0.5 mm) in 2D (consistent with the
  element counts); in 3D from the element counts of the two swept layers (layers_lower, layers_upper), divided by
  the in-plane element count of the mapped bottom face. The 3D meshes below h = 1 mm have unequal layers.
- config_id: identical for runs with the same template, method, options, h, dt, model and thread count: repeats.
- notes: facts about the folder that do not affect validity (a folder renamed by hand).
"""


def main():
    ap = argparse.ArgumentParser(description="Collect and validate the Lamb-plate runs.")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--ref", action="append", default=[])
    ap.add_argument("--runs", action="append", default=[], help="extra run folder read after runs/ (repeatable)")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    out = os.path.realpath(os.path.abspath(args.out))

    def inside(path, folder):
        a, b = os.path.normcase(os.path.realpath(path)), os.path.normcase(os.path.realpath(folder))
        try:
            return os.path.commonpath([a, b]) == b
        except ValueError:
            return False

    run_dirs = [RUNS] + [os.path.realpath(os.path.abspath(p)) for p in args.runs]
    if any(inside(out, d) for d in run_dirs) or inside(out, OLD_RESULTS):
        sys.exit("refusing to write into a run folder or into results/")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if not os.path.isdir(RUNS) or not any(os.path.isdir(os.path.join(RUNS, c)) for c in os.listdir(RUNS)):
        print("no run folders in", RUNS)
        sys.exit(3)
    for d in run_dirs[1:]:
        if not os.path.isdir(d):
            print("no such run folder:", d)
            sys.exit(3)
    sigdir = os.path.join(out, "signals")
    os.makedirs(sigdir, exist_ok=True)
    now = time.time()

    runs, where = {}, {}
    for folder in run_dirs:
        source = os.path.relpath(folder, HERE).replace(os.sep, "/")
        for case in sorted(os.listdir(folder)):
            d = os.path.join(folder, case)
            if not os.path.isdir(d):
                continue
            if case in runs:
                print("case %s is in both %s and %s" % (case, where[case], source))
                sys.exit(4)
            where[case] = source
            try:
                runs[case] = load_run(case, d, now, source)
            except Exception as e:                       # one odd folder must not stop the collection
                runs[case] = broken_run(case, e, source)

    # A benchmark run that names its thread count is comparable with the sweeps only if the count equals the one
    # the sweeps used without naming it (COMSOL's default on this machine); otherwise it is excluded.
    default_cores = {rec["row"]["cores_used"] for rec in runs.values()
                     if rec["valid"] and rec["kind"] == "benchmark" and not rec.get("np_explicit")}
    for case, rec in runs.items():
        if not rec.get("np_explicit"):
            continue
        row = rec["row"]
        req = str(row.get("np_requested", ""))
        if req.isdigit() and row.get("cores_used") not in ("", None) and int(req) == row["cores_used"] and row["cores_used"] in default_cores:
            row["notes"] = ";".join(x for x in (row["notes"], "np %s named, the core count the sweeps used by default" % req) if x)
        else:
            row["invalid_reasons"] = ";".join(x for x in (row["invalid_reasons"], "np_set_on_benchmark_name") if x)
            rec["valid"], rec["sig"], row["valid"] = False, None, 0

    # references: defaults first, then --ref; a later one replaces an earlier one for the same model
    notes, ref_of_model, bad_cli = [], {}, []
    for name in list(DEFAULT_REFS) + args.ref:
        rec = runs.get(name)
        if rec is None or not rec["valid"]:
            notes.append("reference %s: %s" % (name, "no such run folder" if rec is None else "not valid (%s)" % rec["row"]["invalid_reasons"]))
            if name in args.ref:
                bad_cli.append(name)
            continue
        if ref_of_model.get(rec["model"]) not in (None, name):
            notes.append("reference %s replaces %s for its model" % (name, ref_of_model[rec["model"]]))
        ref_of_model[rec["model"]] = name
    ref_configs = {runs[n]["config"]: n for n in ref_of_model.values()}
    for case, rec in runs.items():
        if case in ref_of_model.values():
            rec["row"]["is_reference"] = 1
        elif rec["config"] in ref_configs:
            rec["row"]["is_reference_config"] = 1

    def diff(a, b, norm):
        return math.sqrt(((a[:, 1:] - b[:, 1:]) ** 2).sum() / (norm[:, 1:] ** 2).sum())

    # reference ladders: one run per h of the same family, finest first; and the closest run of every other family
    ref_rows, last_change = [], {}
    for model, name in ref_of_model.items():
        ref = runs[name]
        fam = {}
        for c, x in runs.items():
            if (x["valid"] and x["model"] == model and x["key"] == ref["key"] and x["variant"] == ref["variant"]
                    and x["kind"] == "benchmark" and x["h"] > ref["h"] * (1 + 1e-9) and same_grid(x["sig"], ref["sig"])
                    and (ref["dt"] is None or (x["dt"] is not None and abs(x["dt"] / x["h"] - ref["dt"] / ref["h"]) < 1e-9 * ref["dt"] / ref["h"]))):
                if x["h"] not in fam or (re.search(r"_r\d+$", fam[x["h"]][0]) and not re.search(r"_r\d+$", c)):
                    fam[x["h"]] = (c, x)
        levels = [(name, ref)] + [fam[h] for h in sorted(fam)]
        steps_txt, ladder = [], []
        for (c0, x0), (c1, x1) in zip(levels, levels[1:]):
            dd = diff(x1["sig"], x0["sig"], ref["sig"])
            changed = "mesh and time step" if (x0["step"] and x1["step"] and abs(x0["step"] - x1["step"]) > 1e-6 * x0["step"]) else "mesh only"
            ladder.append("%s -> %s: %.3e (%s)" % (c1, c0, dd, changed))
            steps_txt.append((dd, changed))
        others = {}
        for c, x in runs.items():
            if (x["valid"] and x["model"] == model and family(x["key"]) != family(ref["key"]) and x["kind"] == "benchmark"
                    and same_grid(x["sig"], ref["sig"])):
                dd = diff(x["sig"], ref["sig"], ref["sig"])
                fam_x = family(x["key"])
                if fam_x not in others or dd < others[fam_x][1]:
                    others[fam_x] = (c, dd)
        closest = sorted(others.values(), key=lambda cd: cd[1])
        rr = {"reference": name, "set": ref["row"]["set"], "h_mm": ref["row"]["h_mm"], "step_ns": ref["row"]["stepsize_ns"],
              "dof": ref["row"]["dof"], "levels_below": len(levels) - 1,
              "last_change": "%.4e" % steps_txt[0][0] if steps_txt else "",
              "last_change_kind": steps_txt[0][1] if steps_txt else "",
              "ladder": " | ".join(ladder),
              "closest_other_family": " | ".join("%s %.3e" % cd for cd in closest),
              "closest_other_family_diff": "%.4e" % closest[0][1] if closest else ""}
        if steps_txt:
            last_change[name] = steps_txt[0][0]
            rr["statement"] = ("last refinement step changed the reference by %.2e (%s); this is the size of that step, "
                               "not a bound on the reference's error" % steps_txt[0])
        else:
            rr["statement"] = "no coarser run of the same family: the convergence of this reference is unknown"
        if closest:
            rr["statement"] += "; closest run of another family: %s at %.2e" % closest[0]
        ref_rows.append(rr)

    # errors against the reference of the same model
    for case, rec in runs.items():
        row = rec["row"]
        if not rec["valid"]:
            continue
        name = ref_of_model.get(rec["model"])
        if name is None:
            row["err_note"] = "no valid reference for this model"
            continue
        if case == name:
            row["err_note"] = "reference"
            continue
        if row["is_reference_config"]:
            row["err_note"] = "same configuration as the reference " + name
            continue
        ref = runs[name]
        row["ref"] = name
        row["ref_last_change"] = "%.4e" % last_change[name] if name in last_change else ""
        if not same_grid(rec["sig"], ref["sig"]):
            row["err_note"] = "time grid differs from the reference"
            continue
        tot, per, d2, r2 = rel_l2(rec["sig"], ref["sig"])
        row["err_rel_l2"] = "%.6e" % tot
        row["err_samples"] = rec["sig"].shape[0]
        for j in range(4):
            row["err_ch%d" % (j + 1)] = "" if per[j] is None else "%.4e" % per[j]
        early = ref["sig"][:, 0] <= EARLY_FRACTION * rec["tend"] * (1 + 1e-12)
        if r2[early].sum() > 0 and r2[~early].sum() > 0:
            row["err_early"] = "%.4e" % math.sqrt(d2[early].sum() / r2[early].sum())
            row["err_late"] = "%.4e" % math.sqrt(d2[~early].sum() / r2[~early].sum())
            row["late_share_of_sqdiff"] = "%.5f" % (d2[~early].sum() / d2.sum()) if d2.sum() > 0 else ""

    # linear-solver consistency: implicit runs against the MUMPS run of the same model, mesh and step
    # (same thread count when such a run exists, otherwise any)
    direct = {}
    for case, rec in runs.items():
        if rec["valid"] and rec["key"] == "direct" and not rec["variant"]:
            k = (rec["model"], fnum(rec["h"]), fnum(rec["dt"]))
            direct.setdefault(k + (rec["row"]["cores_used"],), case)
            if rec["kind"] == "benchmark":
                direct.setdefault(k, case)
    for case, rec in runs.items():
        if rec["valid"] and rec["row"]["method"].startswith("imp_") and rec["key"] != "direct":
            k = (rec["model"], fnum(rec["h"]), fnum(rec["dt"]))
            other = direct.get(k + (rec["row"]["cores_used"],)) or direct.get(k)
            if other and same_grid(rec["sig"], runs[other]["sig"]):
                rec["row"]["vs_direct_l2"] = "%.3e" % rel_l2(rec["sig"], runs[other]["sig"])[0]
                rec["row"]["vs_direct_case"] = other

    rows = [rec["row"] for rec in runs.values()]
    fields = []
    for r in rows:
        for k in r:
            if k not in fields:
                fields.append(k)
    written = set()
    for case, rec in runs.items():
        if rec["sig"] is not None:
            fn = case + ".csv"
            tmp = os.path.join(sigdir, fn + ".tmp")
            with open(tmp, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(rec["hdr"])
                w.writerows(("%.9e" % v for v in r) for r in rec["sig"])
            os.replace(tmp, os.path.join(sigdir, fn))
            written.add(fn)
    for fn in os.listdir(sigdir):
        if fn.endswith(".csv") and fn not in written:
            os.remove(os.path.join(sigdir, fn))          # a run that is no longer valid keeps no signal file

    def dump(name, data, cols):
        tmp = os.path.join(out, name + ".tmp")
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(data)
        os.replace(tmp, os.path.join(out, name))

    dump("summary.csv", rows, fields)
    dump("validity.csv", rows, ["case", "kind", "status", "valid", "invalid_reasons", "notes", "set", "method_key", "stop_note"])
    dump("reference_report.csv", ref_rows, ["reference", "set", "h_mm", "step_ns", "dof", "levels_below", "last_change",
                                            "last_change_kind", "ladder", "closest_other_family", "closest_other_family_diff", "statement"])
    with open(os.path.join(out, "references_used.json"), "w", encoding="utf-8") as f:
        json.dump({"defaults": list(DEFAULT_REFS), "from_command_line": args.ref, "notes": notes,
                   "used": [{"reference": n, "set": runs[n]["row"]["set"], "last_change": last_change.get(n)} for n in ref_of_model.values()]},
                  f, indent=2)
    with open(os.path.join(out, "METRICS.md"), "w", encoding="utf-8") as f:
        f.write(METRICS)

    count = {}
    for r in rows:
        k = (r["kind"], r["status"], "valid" if r["valid"] else "not valid")
        count[k] = count.get(k, 0) + 1
    print("runs: %d folders -> %s" % (len(rows), out))
    for k in sorted(count):
        print("  %-10s %-13s %-10s %d" % (k + (count[k],)))
    for r in rows:
        if not r["valid"] and r["kind"] in ("benchmark", "thread"):
            print("  excluded %-28s %s%s" % (r["case"], r["invalid_reasons"], ("  [" + r["stop_note"][:60] + "]") if r["stop_note"] else ""))
    for n in notes:
        print("  note: " + n)
    for rr in ref_rows:
        print("  reference %-14s %s" % (rr["reference"], rr["statement"]))
    if args.list:
        show = ("case", "status", "dof", "steps", "linit_per_step", "study_run_s", "peak_ws_mib", "err_rel_l2")
        for r in rows:
            print(", ".join("%s=%s" % (k, r[k]) for k in show if r.get(k) not in ("", None)))
    if bad_cli:
        print("reference given with --ref is missing or not valid: " + ", ".join(bad_cli))
        sys.exit(2)


if __name__ == "__main__":
    main()
