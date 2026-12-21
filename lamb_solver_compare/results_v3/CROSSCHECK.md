# Cross-check of Codex's final_project numbers

Written by crosscheck_codex.py from results_v3. Each number in Codex's tables was recomputed from the same raw run folders with collect.py and analyze.py of this project, which Codex's evaluate.py does not use. Agreement shows that the two pipelines read and compute alike; it repeats no measurement.

| section | compared | match | differ |
| --- | --- | --- | --- |
| runs | 369 | 369 | 0 |
| fastest | 39 | 39 | 0 |
| cg pairs | 12 | 12 | 0 |
| time order | 5 | 5 | 0 |

No compared number differs beyond its tolerance (relative 1e-5 for differences, 1e-3 for ratios and the worst channel, 1e-5 s for times, exact for counts).

## Timing drift between the two sessions

Codex's 11 runs were made on 2026-12-21, the rest on 2026-12-19 and 12-20. No configuration was run in both sessions, so the drift is estimated from MUMPS, whose cost per step on one mesh does not depend on the step size.

- p_direct_h250_dt15p625, 6400 steps: measured against the older session's line: 64.63 s measured, 74.31 s predicted (11.4 ms per step + 1.04 s, 3 runs), -13.0 %
- p_direct_h500_dt62p5 against p_direct_h500_dt125: time per step, start-up included: 3.532 against 4.654 ms, -24.1 %
- p_direct_h125_dt62p5 against p_direct_h125_dt31p25: time per step, start-up included: 27.16 against 28.1 ms, -3.3 %

The cleanest estimate is the first line: on the 0.25 mm mesh, with the start-up separated by the straight line, the new session ran 13 % faster. The two other lines do not separate the start-up, which weighs more in the run with fewer steps, so they only bracket the drift. A comparison between a new run and an old one therefore carries roughly 5 to 15 % in favour of the new run, on top of the about 10 % run-to-run scatter (timing_repeats.csv). Pairs from one session, such as the three CG variants at h 0.25 mm and dt 31.25 ns, do not carry it.

## Entries that rest on cancelling errors

From analyze.py (cost_at_error_2d_pristine.csv, error_split_2d_pristine.csv). An implicit run's difference is split into a mesh part and a time part with the time-converged solution of its mesh. `relies on cancellation` means one part alone is provably above the target; `if the errors added` asks that the two parts together stay within it, which holds whatever their signs. Codex's ranking uses the measured difference only.

- direct, 10 %: fastest p_direct_h500_dt125: yes: at the same dt the finer mesh of p_direct_h250_dt125 misses the target (10.76 %)
- direct, 10 %: fastest without cancellation: p_direct_h500_dt62p5, 5.655 s
- direct, 10 %: fastest if the errors added (fastest: mesh part 5.609 %, time part 11.14 %): p_direct_h500_dt62p5, sum 8.394 %, 5.655 s
- direct, 5 %: fastest p_direct_h500_dt62p5: yes: without its time error this mesh would differ by at least 5.345 % (at dt 125 ns its time error, about 11.14 %, exceeds its difference, 5.797 %, by that much)
- direct, 5 %: fastest without cancellation: p_direct_h250_dt62p5, 19.44 s
- direct, 5 %: fastest if the errors added (fastest: mesh part 5.609 %, time part 2.786 %): p_direct_h250_dt62p5, sum 3.148 %, 19.44 s
- direct, 1 %: fastest p_direct_h250_dt31p25: no
- direct, 1 %: fastest if the errors added (fastest: mesh part 0.3626 %, time part 0.6965 %): p_direct_h250_dt15p625, sum 0.5367 %, 64.63 s
- amg, 10 %: fastest p_amg_h500_dt125: yes: at the same dt the finer mesh of p_direct_h250_dt125 misses the target (10.76 %)
- amg, 10 %: fastest without cancellation: p_amg_h500_dt62p5, 9.68 s
- amg, 10 %: fastest if the errors added (fastest: mesh part 5.609 %, time part 11.14 %): p_amg_h500_dt62p5, sum 8.394 %, 9.68 s
- amg, 5 %: fastest p_amg_h500_dt62p5: yes: without its time error this mesh would differ by at least 5.345 % (at dt 125 ns its time error, about 11.14 %, exceeds its difference, 5.797 %, by that much)
- amg, 5 %: fastest without cancellation: p_amg_h250_dt62p5, 37.36 s
- amg, 5 %: fastest if the errors added (fastest: mesh part 5.609 %, time part 2.785 %): p_amg_h250_dt62p5, sum 3.148 %, 37.36 s
- amg, 1 %: fastest p_amg_h250_dt31p25: no
- amg, 1 %: fastest if the errors added (fastest: mesh part 0.3626 %, time part 0.6965 %): p_amg_h125_dt31p25, sum 0.7237 %, 265.6 s
- cg, 10 %: fastest p_cg_h500_dt125: yes: at the same dt the finer mesh of p_direct_h250_dt125 misses the target (10.76 %)
- cg, 10 %: fastest without cancellation: p_cg_h250_dt62p5, 12.93 s
- cg, 10 %: fastest if the errors added (fastest: mesh part 5.609 %, time part 11.14 %): p_cg_h250_dt62p5, sum 3.148 %, 12.93 s
- cg, 5 %: fastest p_cg_h250_dt62p5: no
- cg, 1 %: fastest p_cg_h250_dt31p25: no
- cg, 1 %: fastest if the errors added (fastest: mesh part 0.3626 %, time part 0.6966 %): none of the configurations that meet it
- mf, 10 %: fastest p_mf_h500_dt125: yes: at the same dt the finer mesh of p_direct_h250_dt125 misses the target (10.76 %)
- mf, 10 %: fastest without cancellation: p_mf_h500_dt62p5, 26.78 s
- mf, 10 %: fastest if the errors added (fastest: mesh part 5.609 %, time part 11.14 %): p_mf_h500_dt62p5, sum 8.395 %, 26.78 s
- mf, 5 %: fastest p_mf_h500_dt62p5: yes: without its time error this mesh would differ by at least 5.345 % (at dt 125 ns its time error, about 11.14 %, exceeds its difference, 5.797 %, by that much)
- mf, 5 %: fastest without cancellation: p_mf_h250_dt62p5, 78.82 s
- mf, 5 %: fastest if the errors added (fastest: mesh part 5.609 %, time part 2.786 %): p_mf_h250_dt62p5, sum 3.148 %, 78.82 s
- mf, 1 %: fastest p_mf_h250_dt31p25: no
- mf, 1 %: fastest if the errors added (fastest: mesh part 0.3626 %, time part 0.6965 %): none of the configurations that meet it

Borderline at 1 %: the fastest implicit entry, p_cg_h250_dt31p25, has a mesh part of 0.3626 % and a time part of 0.6966 %, each within the target but 1.059 % together, so it stays in the ranking unless the errors are required to add. If they are, no run of cg, mf meets it; the fastest entry overall becomes dg4, p_dg4_h2000, 37.82 s (explicit entries are taken as measured, their step being fixed by stability).
