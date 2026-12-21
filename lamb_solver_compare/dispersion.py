"""Experiment 0: Rayleigh-Lamb dispersion of the steel plate, checked against the model.

Usage (from the lamb_solver_compare folder):
    python -I dispersion.py [--case CASE]        default: the finest pristine dG run (p_dg4_h250, else p_dg4_h500)

Theory: the plane-strain Rayleigh-Lamb equations for a free plate, which is exactly
what the 2D plane-strain model represents. Written in a real-valued form
(the symmetric equation divided by q, the antisymmetric one by p) so it has no poles
and stays real when p or q is imaginary.

Check against the model, using the receiver signals of a pristine plate:
  1. arrival times: Hilbert-envelope peaks. The loaded strip (0-5 mm) touches the free left
     end, so every packet is a direct copy plus an end-reflected copy about 2 x_src / cg later;
     their sum peaks near t0 + x_receiver / cg, i.e. the distance counted from the plate end.
     Both predictions are listed. The A0 envelope is further delayed because the 5 mm strip
     filters wavenumbers (it favours the lower half of the band, where A0 is slower), so the
     envelope is not the right A0 check; the frequency-resolved one below is.
  2. A0 phase and group velocity over the burst's band, from the phase difference of the
     A0 packet between R1 and R2 (100 mm apart, no notch in between on a pristine plate).
     The band is where both windowed spectra are within 20 dB of their peak.

What the theory is used for in check 2, and what it is not. The phase difference between two
receivers 100 mm apart is known only up to a whole number of cycles (about 15 wavelengths fit in
between). That whole number is chosen as the one closest to the theory at 200 kHz. One cycle more or
less would move the phase velocity by about wavelength / spacing = 6.5 %, far more than the
agreement found, so the agreement is not produced by the choice; but the absolute level of the
phase velocity is a theory-ASSISTED check, not an independent measurement. Two things do not
depend on the whole number: k(f) - k(200 kHz) across the band and the group velocity from the
phase slope. Both are reported separately. A receiver pair closer than half a wavelength (3 mm)
would make the absolute check independent; the existing runs do not have one.
The group velocity from the phase slope and the envelope-peak speed are different measurements
and are listed separately.

Writes results_v2/exp0_arrivals.csv, results_v2/exp0_phase_velocity.csv, results_v2/fig_exp0_dispersion.png
"""
import csv
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "results_v2")      # the older results/ folder is left as it was

E, NU, RHO, D = 200e9, 0.3, 7850.0, 1e-3
F0, NC = 200e3, 5
X_SRC = 2.5e-3                       # centre of the 5 mm loaded strip at the free left end
X_R1, X_R2, X_NOTCH, L = 0.05, 0.15, 0.10, 0.25
T0 = NC / (2 * F0)                   # time of the burst's envelope peak

CL = math.sqrt(E * (1 - NU) / (RHO * (1 + NU) * (1 - 2 * NU)))
CT = math.sqrt(E / (2 * RHO * (1 + NU)))
CPLATE = math.sqrt(E / (RHO * (1 - NU ** 2)))


def _cos(P, b):
    """cos(s b) with s^2 = P, for either sign of P."""
    s = np.sqrt(np.abs(P))
    return np.where(P >= 0, np.cos(s * b), np.cosh(s * b))


def _sinc(P, b):
    """sin(s b) / s with s^2 = P."""
    s = np.sqrt(np.abs(P))
    safe = np.where(s > 0, s, 1.0)
    return np.where(s == 0, b, np.where(P >= 0, np.sin(s * b), np.sinh(s * b)) / safe)


def _ssin(P, b):
    """s sin(s b) with s^2 = P."""
    s = np.sqrt(np.abs(P))
    return np.where(P >= 0, s * np.sin(s * b), -s * np.sinh(s * b))


def rayleigh_lamb(c, f, sym):
    w = 2 * np.pi * f
    k = w / c
    P = (w / CL) ** 2 - k ** 2
    Q = (w / CT) ** 2 - k ** 2
    b = D / 2
    A = (k ** 2 - Q) ** 2
    if sym:
        return A * _cos(P, b) * _sinc(Q, b) + 4 * k ** 2 * _ssin(P, b) * _cos(Q, b)
    return A * _sinc(P, b) * _cos(Q, b) + 4 * k ** 2 * _cos(P, b) * _ssin(Q, b)


def solve_modes(f):
    """Phase and group velocity of A0 and S0 on the frequency grid f."""
    out = {}
    for name, sym, cmin, cmax, pick in (("A0", False, 30.0, 0.999 * CT, 0), ("S0", True, 0.9 * CT, 0.999 * CL, -1)):
        cs = np.linspace(cmin, cmax, 6000)
        cp = np.full(f.shape, np.nan)
        for i, fi in enumerate(f):
            v = rayleigh_lamb(cs, fi, sym)
            s = np.where(np.sign(v[:-1]) * np.sign(v[1:]) < 0)[0]
            if len(s) == 0:
                continue
            j = s[pick]
            lo, hi = cs[j], cs[j + 1]
            flo = rayleigh_lamb(np.array([lo]), fi, sym)[0]
            for _ in range(60):
                mid = 0.5 * (lo + hi)
                fm = rayleigh_lamb(np.array([mid]), fi, sym)[0]
                if np.sign(fm) == np.sign(flo):
                    lo, flo = mid, fm
                else:
                    hi = mid
            cp[i] = 0.5 * (lo + hi)
        k = 2 * np.pi * f / cp
        cg = np.gradient(2 * np.pi * f, k)
        out[name] = (cp, cg)
    return out


def envelope(x):
    n = len(x)
    h = np.zeros(n)
    h[0] = 1
    if n % 2 == 0:
        h[n // 2] = 1
        h[1:n // 2] = 2
    else:
        h[1:(n + 1) // 2] = 2
    return np.abs(np.fft.ifft(np.fft.fft(x) * h))


def peak_time(t, y, lo, hi):
    env = envelope(y)
    idx = np.where((t >= lo) & (t <= hi))[0]
    j = idx[np.argmax(env[idx])]
    if 0 < j < len(t) - 1:
        a, b, c = env[j - 1], env[j], env[j + 1]
        den = a - 2 * b + c
        if den != 0:
            return t[j] + 0.5 * (a - c) / den * (t[1] - t[0])
    return t[j]


def tukey(t, a, b, frac=0.25):
    w = np.zeros_like(t)
    m = (t >= a) & (t <= b)
    span = b - a
    r = frac * span / 2
    x = t[m] - a
    wm = np.ones_like(x)
    lo, hi = x < r, x > span - r
    wm[lo] = 0.5 * (1 - np.cos(np.pi * x[lo] / r))
    wm[hi] = 0.5 * (1 - np.cos(np.pi * (span - x[hi]) / r))
    w[m] = wm
    return w


def load_signal(case):
    path = os.path.join(HERE, "runs", case, "stdout.txt")
    if not os.path.exists(path):
        return None
    rows = [[float(v) for v in line.strip().split(",")[1:]]
            for line in open(path, encoding="utf-8", errors="replace") if line.startswith("SIG,")]
    return np.array(rows) if rows else None


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "--case" in sys.argv:
        case = sys.argv[sys.argv.index("--case") + 1]
    else:
        case = next((c for c in ("p_dg4_h250", "p_dg4_h500") if load_signal(c) is not None), "p_dg4_h500")
    print("model case:", case)
    os.makedirs(RES, exist_ok=True)

    f = np.arange(10e3, 600e3 + 1, 1e3)
    modes = solve_modes(f)
    i0 = int(np.argmin(np.abs(f - F0)))
    cpA, cgA = modes["A0"][0][i0], modes["A0"][1][i0]
    cpS, cgS = modes["S0"][0][i0], modes["S0"][1][i0]
    print(f"bulk: cL {CL:.0f}  cT {CT:.0f}  plate {CPLATE:.0f} m/s")
    print(f"200 kHz: A0 phase {cpA:.0f} group {cgA:.0f};  S0 phase {cpS:.0f} group {cgS:.0f} m/s;"
          f"  A0 wavelength {cpA / F0 * 1e3:.2f} mm")

    paths = [
        ("S0 direct", "R1", X_R1 - X_SRC, "S0"),
        ("A0 direct", "R1", X_R1 - X_SRC, "A0"),
        ("S0 direct", "R2", X_R2 - X_SRC, "S0"),
        ("A0 direct", "R2", X_R2 - X_SRC, "A0"),
        ("S0 notch echo", "R1", 2 * X_NOTCH - X_SRC - X_R1, "S0"),
        ("A0 notch echo", "R1", 2 * X_NOTCH - X_SRC - X_R1, "A0"),
        ("S0 right-end echo", "R2", 2 * L - X_SRC - X_R2, "S0"),
    ]
    cg = {"A0": cgA, "S0": cgS}
    sig = load_signal(case)
    arrivals = []
    for name, rcv, dist, mode in paths:
        tp = T0 + dist / cg[mode]
        tpe = tp + X_SRC / cg[mode] if "direct" in name else tp    # direct + end-reflected copy
        row = {"path": name, "receiver": rcv, "distance_mm": round(dist * 1e3, 2),
               "pred_us": round(tp * 1e6, 2), "pred_end_us": round(tpe * 1e6, 2),
               "meas_us": "", "diff_us": "", "diff_end_us": ""}
        # measured only for direct arrivals on a pristine plate, where packets are clean:
        # S0 at R1 overlaps the A0 packet, so S0 is read at R2 only
        if sig is not None and "direct" in name and not (mode == "S0" and rcv == "R1"):
            t = sig[:, 0]
            col = {"R1": 1, "R2": 3}[rcv] + (1 if mode == "S0" else 0)   # A0 from vy, S0 from vx
            tm = peak_time(t, sig[:, col], tp - 12e-6, tp + 12e-6)
            row["meas_us"] = round(tm * 1e6, 2)
            row["diff_us"] = round((tm - tp) * 1e6, 2)
            row["diff_end_us"] = round((tm - tpe) * 1e6, 2)
        arrivals.append(row)
    with open(os.path.join(RES, "exp0_arrivals.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(arrivals[0]))
        w.writeheader()
        w.writerows(arrivals)
    for r in arrivals:
        print(f"  {r['path']:<18} {r['receiver']}  {r['distance_mm']:7.1f} mm  pred {r['pred_us']:7.2f} us"
              + (f"  with end copy {r['pred_end_us']:7.2f}  meas {r['meas_us']:7.2f}"
                 f"  diff {r['diff_us']:+.2f} / {r['diff_end_us']:+.2f}" if r["meas_us"] != "" else ""))

    band, cp_meas, cg_meas, cg_meas_A0 = None, None, None, None
    if sig is not None:
        t = sig[:, 0]
        dt = t[1] - t[0]
        tA1 = T0 + (X_R1 - X_SRC) / cgA
        tA2 = T0 + (X_R2 - X_SRC) / cgA
        tm1 = peak_time(t, sig[:, 1], tA1 - 12e-6, tA1 + 12e-6)
        tm2 = peak_time(t, sig[:, 3], tA2 - 12e-6, tA2 + 12e-6)
        cg_meas_A0 = (X_R2 - X_R1) / (tm2 - tm1)
        print(f"A0 envelope-peak speed R1->R2: {cg_meas_A0:.0f} m/s; theory group velocity at 200 kHz {cgA:.0f} m/s"
              f" ({(cg_meas_A0 / cgA - 1) * 100:+.2f} %). Not the group-velocity check: see the phase-slope value below")
        y1 = sig[:, 1] * tukey(t, tm1 - 18e-6, tm1 + 18e-6)
        y2 = sig[:, 3] * tukey(t, tm2 - 22e-6, min(tm2 + 22e-6, t[-1]))
        n = 16 * len(t)
        fr = np.fft.rfftfreq(n, dt)
        Y1, Y2 = np.fft.rfft(y1, n), np.fft.rfft(y2, n)
        cross = Y1 * np.conj(Y2)
        win = (fr >= 50e3) & (fr <= 400e3)
        strong = win & (np.abs(Y1) >= 0.1 * np.abs(Y1[win]).max()) & (np.abs(Y2) >= 0.1 * np.abs(Y2[win]).max())
        idx = np.where(strong)[0]
        j0 = int(np.argmin(np.abs(fr - F0)))
        lo_i, hi_i = j0, j0                     # the contiguous strong band around 200 kHz
        while lo_i - 1 in set(idx):
            lo_i -= 1
        while hi_i + 1 in set(idx):
            hi_i += 1
        sel = np.zeros_like(strong)
        sel[lo_i:hi_i + 1] = True
        band = fr[sel]
        dphi = np.unwrap(np.angle(cross[sel]))
        cp_th = np.interp(band, f, modes["A0"][0])
        cg_th = np.interp(band, f, modes["A0"][1])
        k_th = 2 * np.pi * band / cp_th
        j = int(np.argmin(np.abs(band - F0)))
        nwrap = np.round((k_th[j] * (X_R2 - X_R1) - dphi[j]) / (2 * np.pi))
        k_meas = (dphi + 2 * np.pi * nwrap) / (X_R2 - X_R1)
        cp_meas = 2 * np.pi * band / k_meas
        cg_meas = np.gradient(2 * np.pi * band, k_meas)
        # the part that the theory decides (the whole number of cycles) and the parts it does not
        cycles_th = k_th[j] * (X_R2 - X_R1) / (2 * np.pi)
        off_branch = (k_th[j] * (X_R2 - X_R1) - dphi[j]) / (2 * np.pi) - nwrap
        one_cycle = (cpA / F0) / (X_R2 - X_R1)
        core = (band >= 160e3) & (band <= 225e3)
        dk_free = float(np.abs((k_meas - k_meas[j]) - (k_th - k_th[j]))[core].max() / k_th[j])
        dk_band = float(np.abs((k_meas - k_meas[j]) - (k_th - k_th[j])).max() / k_th[j])
        err = cp_meas / cp_th - 1
        errg = cg_meas / cg_th - 1
        p1 = np.abs(Y1[sel]) ** 2
        fc = float((band * p1).sum() / p1.sum())
        cg_fc = float(np.interp(fc, f, modes["A0"][1]))
        print(f"A0 band within 20 dB at both receivers: {band[0] / 1e3:.0f}-{band[-1] / 1e3:.0f} kHz")
        print(f"cycles between the receivers at 200 kHz: theory {cycles_th:.2f}; the measured phase fixes the fraction, the theory"
              f" picks the whole number (it lands {off_branch:+.3f} cycle from the chosen branch)")
        print(f"  one cycle more or less would move the phase velocity by {one_cycle * 100:.1f} %: the level below is theory-assisted")
        print(f"  independent of the whole number: k(f) - k(200 kHz) agrees with theory within {dk_free * 100:.3f} % of k over 160-225 kHz"
              f" and within {dk_band * 100:.2f} % over the whole 20 dB band; the first figure depends on the time windows"
              f" (an external check found 0.014 to 0.065 % for window half-widths of 15 to 30 us)")
        print(f"A0 phase velocity: max |error| {np.max(np.abs(err)) * 100:.3f} %,"
              f" at 200 kHz {np.interp(F0, band, cp_meas):.1f} m/s against {cpA:.1f}")
        print(f"A0 group velocity from the phase slope: max |error| {np.max(np.abs(errg)) * 100:.2f} %,"
              f" at 200 kHz {np.interp(F0, band, cg_meas):.0f} m/s against {cgA:.0f}")
        print(f"A0 spectral centroid at R1: {fc / 1e3:.0f} kHz, theory group velocity there {cg_fc:.0f} m/s"
              f" (the envelope delay gave {cg_meas_A0:.0f})")
        with open(os.path.join(RES, "exp0_phase_velocity.csv"), "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["f_kHz", "cp_sim", "cp_theory", "rel_err_cp", "cg_sim", "cg_theory", "rel_err_cg"])
            for row in zip(band, cp_meas, cp_th, err, cg_meas, cg_th, errg):
                w.writerow([f"{row[0] / 1e3:.2f}", f"{row[1]:.2f}", f"{row[2]:.2f}", f"{row[3]:.5f}",
                            f"{row[4]:.1f}", f"{row[5]:.1f}", f"{row[6]:.4f}"])
    else:
        print(f"no signal for {case} yet: theory only")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    fk = f / 1e3
    for ax, idx, label in ((axes[0], 0, "phase velocity [m/s]"), (axes[1], 1, "group velocity [m/s]")):
        ax.plot(fk, modes["A0"][idx], color="#257de0", lw=1.6, label="A0 theory")
        ax.plot(fk, modes["S0"][idx], color="#f47230", lw=1.6, label="S0 theory")
        ax.axvspan(120, 280, color="0.92", zorder=0)
        ax.set_xlabel("frequency [kHz]")
        ax.set_ylabel(label)
        ax.set_xlim(0, 600)
        ax.set_ylim(0, 6000)
        ax.grid(alpha=0.3)
    if cp_meas is not None:
        axes[0].plot(band / 1e3, cp_meas, ".", ms=3, color="#191919", label="A0 from model, R1 to R2 (whole cycles from theory)")
    if cg_meas is not None:
        axes[1].plot(band / 1e3, cg_meas, ".", ms=3, color="#191919", label="A0 from model, phase slope")
    axes[0].legend(fontsize=8, loc="lower right")
    axes[1].legend(fontsize=8, loc="lower right")
    fig.suptitle("Steel plate, 1 mm, plane strain: Rayleigh-Lamb theory and the 2D model (shaded: burst band)", fontsize=10)
    fig.tight_layout()
    out = os.path.join(RES, "fig_exp0_dispersion.png")
    fig.savefig(out, dpi=130)
    print("figure:", out)


if __name__ == "__main__":
    main()
