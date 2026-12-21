# Rerun session of 2026-12-22

Produced by `session_1222/summarize.py` from `results_v4`. The batch is `session_1222/run.ps1`.

- 21 runs in this session, 21 valid, 7 configurations, from 2026-12-22T06:29:43 to 2026-12-22T06:46:45.
- Three rounds; each round ran every configuration once, in a different order. 14 cores, 2D pristine plate, 100 us.
- Total CPU load just before each run: 4.7 to 18.3 %. Other COMSOL processes before a run: 0.

## Same-session times

Solve time is the study.run() time. Error is against the dG reference p_dg4_h250. The mesh part and the time part are from `error_split_2d_pristine.csv`, matched by method, mesh and step; their sum bounds the error without counting on cancellation.

| configuration | runs | solve s, median | min to max | spread % | error % | mesh part % | time part % | sum % | linear iterations per step | peak MiB |
|---|---|---|---|---|---|---|---|---|---|---|
| plain CG, h 0.25 mm, dt 31.25 ns | 3 | 22.32 | 21.51 to 22.49 | 4.4 | 0.3519 | 0.3626 | 0.6966 | 1.059 | 17.97 | 1015 |
| plain CG, h 0.25 mm, dt 15.625 ns | 3 | 42.72 | 42.62 to 42.88 | 0.6 | 0.1963 | 0.3626 | 0.1742 | 0.5368 | 16.76 | 960 |
| plain CG, h 0.5 mm, dt 62.5 ns | 3 | 5.213 | 5.194 to 5.288 | 1.8 | 2.953 | 5.609 | 2.786 | 8.395 | 18.56 | 966 |
| dG p = 4, h 2 mm | 3 | 34.82 | 34.81 to 34.95 | 0.4 | 0.07045 |  |  |  |  | 747 |
| MUMPS, h 0.25 mm, dt 31.25 ns | 3 | 33.98 | 33.49 to 34.83 | 3.9 | 0.3517 | 0.3626 | 0.6965 | 1.059 |  | 1040 |
| MUMPS, h 0.25 mm, dt 15.625 ns | 3 | 63.24 | 63.23 to 63.93 | 1.1 | 0.1963 | 0.3626 | 0.1741 | 0.5367 |  | 990 |
| MUMPS, h 0.5 mm, dt 62.5 ns | 3 | 5.309 | 5.079 to 5.323 | 4.6 | 2.953 | 5.609 | 2.786 | 8.394 |  | 942 |

The error of repeated runs of one configuration differs by at most 0.0e+00 relative.

## Against the earlier runs of the same configurations

| configuration | earlier run | date | earlier solve s | this session, median s | ratio |
|---|---|---|---|---|---|
| plain CG, h 0.25 mm, dt 31.25 ns | p_cg_h250_dt31p25 | 2026-12-21 | 22.34 | 22.32 | 0.999 |
| plain CG, h 0.25 mm, dt 15.625 ns | none, new in this session | | | 42.72 | |
| plain CG, h 0.5 mm, dt 62.5 ns | none, new in this session | | | 5.213 | |
| dG p = 4, h 2 mm | p_dg4_h2000 | 2026-12-20 | 37.82 | 34.82 | 0.921 |
| MUMPS, h 0.25 mm, dt 31.25 ns | p_direct_h250_dt31p25 | 2026-12-20 | 37.65 | 33.98 | 0.903 |
| MUMPS, h 0.25 mm, dt 15.625 ns | p_direct_h250_dt15p625 | 2026-12-21 | 64.63 | 63.24 | 0.979 |
| MUMPS, h 0.5 mm, dt 62.5 ns | p_direct_h500_dt62p5 | 2026-12-21 | 5.655 | 5.309 | 0.939 |

## Fastest in this session at each target

Only the configurations rerun here compete. Others, such as CG + AMG, matrix-free CG and the explicit linear elements, were not rerun, so this is not the full comparison. The gap is the runner-up's median over the winner's; the spread is the larger of the two configurations' spreads in this session.

| target | criterion | fastest | solve s | runner-up | solve s | gap | spread |
|---|---|---|---|---|---|---|---|
| 10 % | measured error | plain CG, h 0.5 mm, dt 62.5 ns | 5.213 | MUMPS, h 0.5 mm, dt 62.5 ns | 5.309 | 1.02 | 4.6 % |
| 10 % | sum of parts | plain CG, h 0.5 mm, dt 62.5 ns | 5.213 | MUMPS, h 0.5 mm, dt 62.5 ns | 5.309 | 1.02 | 4.6 % |
| 5 % | measured error | plain CG, h 0.5 mm, dt 62.5 ns | 5.213 | MUMPS, h 0.5 mm, dt 62.5 ns | 5.309 | 1.02 | 4.6 % |
| 5 % | sum of parts | plain CG, h 0.25 mm, dt 31.25 ns | 22.32 | MUMPS, h 0.25 mm, dt 31.25 ns | 33.98 | 1.52 | 4.4 % |
| 1 % | measured error | plain CG, h 0.25 mm, dt 31.25 ns | 22.32 | MUMPS, h 0.25 mm, dt 31.25 ns | 33.98 | 1.52 | 4.4 % |
| 1 % | sum of parts | dG p = 4, h 2 mm | 34.82 | plain CG, h 0.25 mm, dt 15.625 ns | 42.72 | 1.23 | 0.6 % |
| 0.1 % | measured error | dG p = 4, h 2 mm | 34.82 | only one | | | |
| 0.1 % | sum of parts | dG p = 4, h 2 mm | 34.82 | only one | | | |

For dG the measured error is used under both criteria; the split applies to the implicit runs only.
