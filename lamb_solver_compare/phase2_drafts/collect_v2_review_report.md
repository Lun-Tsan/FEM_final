# Hostile review of collect.py (new version, 683 lines)

Reviewed file: `C:/Users/<user>/OneDrive/Desktop/tmp/lamb_solver_compare/collect.py` (dated 2026-12-20 03:35).
The project folder was only read. Everything below was produced in
`<scratch>/phase1b/review-collect/`.
COMSOL was not started. Python ran only through the low-priority wrapper.

## What was run

| step | script (in the scratch folder) | data | output |
| --- | --- | --- | --- |
| 1 | `build_bed.py`, then the copied `bed1/collect.py` | `bed1/runs`: 20 copies of real run folders, 77 mutated copies, 2 empty folders, 1 stray file | `bed1_run1.txt`, `bed1_table1.txt`, `bed1_table.md`, `bed1/results_v2/` |
| 2 | `crash_tests.py` | 15 one-hazard beds in `beds/` (odd META, odd names, odd runner.json, empty runs, output guard) | `crash_tests_out.txt` |
| 3 | `ref_tests.py` | reference selection with `--ref`, invalid default reference, stale output, cp950 and cut-log decoding | `ref_tests_out.txt` |
| 4 | `more_tests.py` | reference report with a missing level and with a repeat, compile failure, stale signals, cut table row | `more_tests_out.txt` |
| 5 | `kill_tests.py`, `placeholder_tests.py`, `mem_tests.py` | killed 3D runs with cut logs, command-line typos, placeholder spellings, memory fallback path | `kill_tests_out.txt` and console |
| 6 | the REAL `collect.py --out <scratch>/real_out` | the real `runs/` (129 folders, one still running) | `real_run.txt`, `real_out/` |
| 7 | `compare_checked.py` | `real_out/summary.csv` against `review/checked.csv` | 113 = 113, see below |
| 8 | `log_crosscheck.py`, `mem_scan.py`, `mem_scan2.py`, `scan_logs.py`, `java_versions.py` | all 127 completed real logs, independent parse | console output quoted below |

The real run printed: 129 folders; benchmark completed valid 78, deferred 1, running 1; smoke completed valid 8, not valid 6
(missing META notch, old template); thread completed valid 35. `validity.csv`, `reference_report.csv` and `METRICS.md` are identical
to the delivered `results_v2/`. After the run the project folder had no new file (no `__pycache__`), and `results/summary.csv`
(00:47:39) and `results_v2/summary.csv` (03:35:06) kept their times.

## Findings

Severity: medium = a required property fails with plausible input, or a delivered number is wrong. low = narrow trigger or cosmetic.
None of the findings changes the 113 valid runs or their errors: those agree with the external check.

### F1 (medium) `--out` can write into the old results/ folder; the runs/ guard is case-sensitive
Where: `main()`, lines 534-540.
The only guard is `os.path.commonpath([out, RUNS]) == RUNS`. Nothing protects `results/`.
- `collect.py --out <bed>/results` on a bed whose `results/summary.csv` held the line `OLD RESULTS, MUST STAY`: exit 0, the file now starts with
  `case,kind,status,valid,...`, `results/signals/p_direct_h2000_dt500.csv` was replaced too, and METRICS.md, reference_report.csv,
  references_used.json and validity.csv were added.
- `collect.py --out <bed>/RUNS/sub` (other letter case, same folder on Windows): not refused. `runs/sub/` now holds summary.csv, validity.csv, signals/ ...
  `ntpath.commonpath` returns the spelling of its first argument, so the string comparison with `RUNS` fails. The next ordinary collect lists
  `sub` as a run: `kind=other, status=running`.
- Same-case paths, also with `..`, are refused as intended.
Related: unknown options are ignored. `--outt DIR` and `--out=DIR` both wrote silently into the default `results_v2/`; `--out` as the last word
raises IndexError; `--ref` as the last word is dropped without a note.
Fix: compare `os.path.normcase(os.path.realpath(...))`; refuse any path inside `runs/` or inside (or equal to) `results/`; use argparse so that an
unknown option is an error.

### F2 (medium) A `status` key in runner.json switches off four mandatory checks
Where: `run_status()`, lines 257-259; consequence in `load_run()`, line 313.
`explicit = runner.get("status")` is returned whenever it is one of the seven words, including `completed`. Exit code, `killed`,
META solve_failed and META phase done are tested only further down in `run_status`, so they are skipped. No script writes this key and
METRICS.md does not mention it.
- `p_direct_h2000_dt500_r166`: runner.json `{"status":"completed","exit":1,"killed":"time cap 150 min",...}`, stdout without `META,phase,done`
  -> `status=completed, valid=1, err_rel_l2=4.205882e-01`, while `stop_note` still says `time cap 150 min`.
- `p_direct_h2000_dt500_r167`: `"status":"completed"` and `META,solve_failed,1` in stdout -> `valid=1`, error computed.
The same statement in METRICS.md ("valid = 1 only if ... exit code 0, no solve_failed, META phase done") is therefore not true.
Fix: accept an explicit status only for placeholders (no stdout, no exit code) and never `completed`; evaluate exit / killed / solve_failed / done
for every run and record each failure in `invalid_reasons`.

### F3 (medium) Log memory: the peak is not the absolute peak and the "increment" is biased, zero in one valid benchmark run
Where: `parse_log()`, lines 187-204; row fields at 432-435; METRICS.md "Memory".
(a) As soon as one `Memory: cur/peak cur/peak` line exists, every block summary is thrown away, including the exact ones in MB.
The block summary is the block's own peak and agrees with the OS counter where the detailed lines fall short. Real data, 121 valid runs:
the solver block's own summary is certainly above the largest detailed peak in 17 runs (virtual) and 2 runs (physical).

| run (real) | detailed max = log_peak_virt_mib | COMSOL block summary | OS PeakPagedMemorySize64 | incr_virt_mib delivered | with the summary |
| --- | --- | --- | --- | --- | --- |
| amg_h1000_dt250 | 1045 | Virtual memory: 1085 MB | 1085.0 | 39 | 79 |
| p_amg_h2000_dt500 | 959 | 995 MB | 995.6 | 11 | 47 |
| p_direct_h500_dt125 | 994 | 1025 MB | 1025.3 | 62 | 93 |
| p_amg_h1000_dt250 | 1061 | 1079 MB | 1079.1 | 33 | 51 |
| t2_cg1c | 872 | 889 MB | 889.6 | 0 | 17 |

`mem_tests.py` shows the paradox on one log: with the detailed lines `parse_log` gives 907 / 959 for p_amg_h2000_dt500, with those lines removed
(fallback path) it gives 913 / 995.
(b) The base is the peak-so-far column, not the level, of the last line before the solver block. METRICS.md calls the difference
"what the solve phase added". When the process peak was set earlier (equation compilation), the increment is zero:
p_cg1_h500 has `Memory: 739/804` before the solver, 789 inside it (block summary `Physical memory: 789 MB`) and gets
`incr_phys_mib = 0, incr_virt_mib = 0` in the delivered `results_v2/summary.csv`. The solver block raised the working set by 50 MiB.
analyze.py plots `incr_phys_mib` on a log axis with `p[yk] > 0`, so this run silently drops out of the right panel of fig_memory_vs_dof.png.
Over the 78 valid benchmark runs: median delivered increment 74 MiB against 82 MiB for "solver-block peak minus level before the solver";
for the 47 runs below 1000 MiB it is 36 against 49. p_amg_h2000_dt500: 13 against 28 (physical), 11 against 61 (virtual).
(c) `mem_from_rounded_summary` is set in `parse_log` and never reaches the CSV (one occurrence in the file). It is also set when the summary was in exact MB.
(d) "virtual" is not explained. COMSOL's figure follows the OS pagefile counter (|log - PeakPagedMemorySize64| median 0.7 MiB, 110 of 121 runs within
6 MiB), so `log_*_virt_mib` is committed memory, the same quantity as `peak_pagefile_mib`, not address space.
What is right: units. COMSOL "MB" is MiB (log peak / OS peak working set: median 0.9992; 5832 against 5832.8), the GB summary is MB/1000, the old
1177.6 is gone (1148), and the OS peaks `peak_ws_mib` / `peak_pagefile_mib` are kept unchanged.
Fix: peak = max(detailed peaks, MB summaries, GB summary minus half its last digit when that is still larger); solve-phase peak = summary of the
Time-Dependent Solver block (or the largest value inside it); base = current value (first number) before the block, keep the peak-so-far as a second
column; export the rounded flag; say in METRICS.md that COMSOL's virtual memory is the commit charge.

### F4 (medium) One odd folder aborts the whole collection; nothing is written and the old summary stays
Where: `load_run()` lines 302, 362, 381-383; `run_status()` line 255; `main()` lines 534, 548-551, 652. No per-folder exception handling.

| input (one folder among good ones) | result |
| --- | --- |
| stdout has `META,dim,` or `META,dim,3x` | ValueError at `dim = int(meta.get("dim", ...))` |
| completed run in a folder named `p_direct_h2p0p0_dt500` or `p_direct_hp_dt500` (NAME allows `[\dp]+`) | ValueError in `tag_num` |
| runner.json is `[]`, `5` or `"killed"` | AttributeError at `runner.get("_unreadable")` |
| runner.json `"np": "auto"` | ValueError at `int(req)` |
| runs/ empty or holding only files | IndexError at `rows[0]`, after `results_v2/signals/` was already created |
| runs/ missing | FileNotFoundError, output folder already created |
| `--out` as the last word | IndexError |

runner.json containing `null` does not crash but is treated as "no runner.json": `status=running` while the files are fresh.
Also argued from the code: `read_text` tests `os.path.exists` and then opens; `run_status` lists the folder and then stats each file. run_case.ps1
deletes and recreates the folder of a case it restarts, so a collect during the queue can hit FileNotFoundError or PermissionError in that window.
Consequence: overnight.ps1 and sweep_2d.ps1 call `collect.py ... | Out-Null` and go on to analyze.py without looking at the exit code, so a crash
leaves the previous summary.csv in place and it is analysed as if new. The exit code is also 0 when a default reference is unusable.
Fix: wrap `load_run` per folder and turn an exception into a row `status=incomplete, invalid_reasons=collect_error:<type>`; check that runner.json is an
object; guarded int/float conversion; handle zero rows; return a non-zero exit code when a reference in use is missing or invalid.

### F5 (medium) reference_report.csv: wrong statement with a repeat run, wrong Richardson estimate with a missing level
Where: `main()`, lines 572-598.
The family is every valid benchmark run of the same method with larger h, sorted by h. It is neither reduced to one run per h nor checked for a
constant refinement ratio, yet `est = d1 / (ratio - 1)` and "shrink by x per level" assume both.
- Repeat (the `_rN` suffix is part of NAME and analyze.py merges repeats): with p_dg4_h250, p_dg4_h500, p_dg4_h500_r2, p_dg4_h1000 the report says
  `coarser_1=p_dg4_h500, coarser_2=p_dg4_h500_r2, diff_2=0.0000e+00`, "three levels, but the differences do not shrink (0.00e+00 then 4.13e-07):
  not in the asymptotic range, no estimate". Without the repeat: ratio 30.89, order 4.95, estimate 1.38e-08.
- Missing level: with p_dg4_h250, p_dg4_h500, p_dg4_h2000 (h1000 absent or invalid) the report says "successive differences shrink by 1706.47 per
  level; estimated remaining difference of the reference about 2.42e-10". The full family gives 1.38e-08, so the estimate of the reference's own
  error is 57 times too small. For levels h, 2h, 8h the ratio is 2^p (2^p + 1), not 2^p. With h500 absent it gives 2.51e-07 (18 times larger).
Fix: one run per h (name the one used); apply the two-ratio formula only when h1/h0 = h2/h1 within tolerance, otherwise solve for p with the actual
ratios or print "levels not evenly spaced: no estimate".

### F6 (low) `read_text` guesses UTF-16 before cp950
Where: `read_text()`, lines 55-64.
A file that is not valid UTF-8 and has an even number of bytes usually decodes as UTF-16 without error and becomes CJK noise.
- stdout.txt of a failed run with a Windows message in Traditional Chinese (`WARN,solve,java.io.IOException: 磁碟空間不足。`, cp950):
  487 bytes -> `status=failed`, warning text shown; 488 bytes (one blank added) -> every META line lost, `status=incomplete`,
  set "from the folder name". The status depends on the parity of the file size.
- batch.log of a killed run cut inside the 3-byte character before AM/PM: 3201 bytes -> cores 14, peak 887 read; 3202 bytes -> nothing read
  (no cores, no memory, no geometry shape).
Fix: UTF-16 only when the file starts with FF FE or FE FF; otherwise utf-8-sig, then cp950; for a cut tail decode with `errors="replace"`.

### F7 (low) Thread count: accepted when it cannot be read, and the kind comes from the name alone
Where: `load_run()`, lines 361-363 and 369; `kind_of()`.
- `thr_direct_h250_dt62p5_np7` (copy of the np1 run, `Using 1 socket with 1 core` line removed, runner np 7): `valid=1`, `cores_used` empty.
  Both checks are skipped when the log gives no number, which is what the old regular-expression bug would have produced.
- `direct_h250_dt62p5_r2` (the np1 run under a plain repeat name): `kind=benchmark, valid=1, cores_used=1, np_requested=1`.
Fix: reason `cores_unverified` when np was requested or the name carries `_npN` and the log has no core count; reason or kind change when a
benchmark name has a non-empty np.

### F8 (low) Solver options that change the result or the timing never reach `variant` or `config_id`
Where: `SOLVER_KEYS` line 44, `method_id()` lines 227-248, `config` line 404.
`rhoinf`, `save`, `diag` are removed from the model keys and looked at nowhere else. `p_direct_h2000_dt500_r168` with
`...;rhoinf=0.5` in the cfg: `valid=1, variant='', config_id` identical to the standard run. analyze.py merges equal `config_id` as repeats.
The template applies `rhoinf` to the generalized-alpha solver and does not print it.
Fix: every cfg key outside the standard list goes into `variant` (and so into `config_id`); for benchmark names that is a `nonstandard_option`.

### F9 (low) Model identity is the template name, not the model source
Where: `load_run()`, lines 293 and 401-402.
Geometry, receiver positions, load and material are constants of the template. The comparison key holds only the template name, dim, notch,
tend, dtout, channel names and non-solver cfg keys. `java_versions.py` hashed the generated Java of every run (class name and CFG line removed):
valid 2D runs come from two template versions (45 runs and 64 runs; p_dg4_h500, p_direct_h125_dt31p25 and p_direct_h250_dt62p5 are compared with a
reference built from the other one, and all thr_ runs with dg4_h250 likewise), 3D runs from two. The differences found are harmless (mass option,
removal of the default iterative solver), but a change of a receiver or of the load would pass unnoticed.
Fix: store a hash of the normalised source per run and require the model part to be equal to the reference's, or at least report the hash.

### F10 (low) Evidence recorded as a column but not used for validity
Where: `load_run()`, the `status == "completed"` block.
All of these are `valid=1` in bed1:
- cuDSS not confirmed: `cudss_h250_dt62p5_r2` (log without `Using cuDSS.`) -> `method_key=cudss, cudss_used=0`.
- time step: `..._r172`, log step 250 ns, META dt 500 ns -> `stepsize_ns=250.0, dt_ns=500.0`. `last_time` is parsed and never used.
- no measurement: `..._r170` (`peak_ws_mb=0, wall_s=0`), `..._r174` (`solve_s=0`).
- dead channel: `..._r161`, channel 3 zero except one sample of 1e-300 -> passes "no channel identically zero", error 0.68 instead of 0.42.
- garbled META: `..._r171` (`META,tend,abc`): `num()` returns None, the key is present, so the sample count, end time and grid checks are skipped.
- runner `case` and cfg not compared with the folder or META: `..._r173`, `..._r175`.
Fix: one reason each (`cudss_not_used`, `stepsize_differs_from_dt`, `no_memory_measured`, `no_time_measured`, `weak_channel` relative to the
strongest channel, `bad_meta_value`).

### F11 (low) Status edge cases
Where: `run_status()`, lines 252-275.
- Compile failure: run_case.ps1 throws before runner.json exists. Folder with the java file and a non-empty compile.txt: `running` when 1 min old,
  `incomplete` when 30 min old, never `failed`.
- The 20 minute rule decides alone: queue aborted 10 min ago -> `running` (`..._r130`); files 25 min old -> `incomplete` (`..._r129`).
- Placeholder spelling: `"killed": "Deferred: ..."`, `" deferred: ..."`, `"postponed: ..."`, `{"note": "deferred ..."}`, `"status": "skipped"`,
  `"status": "Deferred"` are all `failed`. Only the exact lower-case prefix works.
- A COMSOL out-of-memory error (`META,solve_failed,1`, `WARN,solve,...Out of memory during LU factorization`) is `failed`; `memory_limit` is
  reserved for the runner's cap. The text is kept in `warnings`.
Fix: compile.txt non-empty and no class file -> failed; compare case-insensitively after strip; placeholder without exit code -> incomplete or
deferred; optionally map an out-of-memory message to `memory_limit` or to `stop_note`.

### F12 (low) signals/ is not limited to valid runs and keeps stale files
Where: `load_run()` line 446, `main()` lines 639-644; docstring line 12.
`clean` means five columns and finite values, not complete. bed1 wrote signal files for a 1301-row table, an 800-row cut table, wrong end time,
repeated time stamp, zero channel, failed, timeout and incomplete runs. Nothing in a file says so. In the delivered `results_v2/signals/` the six
non-valid smoke runs (smoke_amg, smoke_cg, smoke_dg, smoke_imp, smoke_mf, smoke_pardiso; 481 rows each) have signal files.
Files are never removed: after `runs/p_direct_h2000_dt500` was deleted, the second collect has one row in summary.csv and still two signal files.
Fix: write only valid runs (or a separate folder for the rest) and delete signal files that this collection did not write.

### F13 (low) Rows built from defaults
- Placeholder and killed-at-start rows: the real `d3_amg_h250_dt62p5` has `dim=3` but `template=LambPlate2D`,
  `config_id=LambPlate2D|unknown||h=None|dt=None|...`, `method_key=unknown`. This is the rest of the mislabelling named in REVIEW.md item 5.
- `mass`: six early explicit-CG runs (cg1_h31p25, cg1_h62p5, cg1_h125, cg1_h250, cg1_h500, smoke_cg) have no `META,mass`; the row says `lumped` exactly like runs that reported it.
- Blank means three things: not applicable, not measured, not parsed. Only `mesh_s` says `unavailable`.
Fix: derive the template from the name prefix or leave it blank; mark assumed values; use distinct words for not applicable and not measured.

### F14 (low) The reference is identified by its folder name only
Where: `main()`, lines 565-566 and 602-624.
- Reference rows carry `err_rel_l2=0.000000e+00, err_early=0, err_late=0` against themselves (delivered p_dg4_h250 and dg4_h250). They are flagged
  `is_reference=1`, so analyze.py skips them, but the zero is a trap for any other reader.
- A repeat of the reference configuration is not flagged. `p_dg4_h250_r2` (copy of the reference under a repeat name): `kind=benchmark, valid=1,
  is_reference=0, err_rel_l2=0.000000e+00`, same `config_id` as the reference. analyze.py `candidates()` drops only `is_ref` rows, so this row
  would enter the cost tables as a dG configuration with zero error.
Fix: blank the error of the reference with `err_note=reference`; flag every run whose configuration equals the reference's
(`is_reference_config=1`) and give it no error either.

## Tested and found correct

Real data
- The set of valid benchmark and thread runs is exactly the 113 of `review/checked.csv`. Cores, DOF, steps, step size, wall time and peak working
  set are identical; study time agrees to 3e-7 relative, the relative L2 error to 4e-7 relative (print precision), the solver-consistency value to
  5e-4 relative (three printed digits). For thread runs collect.py pairs AMG and matrix-free with the 14-core MUMPS benchmark run instead of the
  thread run with the same np; the values agree. (The code comment at line 626 says "and threads"; the key does not contain them.)
- `log_crosscheck.py`: for all 127 completed runs steps, stepsize_ns, res_evals, linsolves, linit_total, linit_per_step, solver_s_log,
  class_run_s_log, compile_eq_s_log, prep_s_log, dof, cores_used, wall_s, study_run_s, time_per_step_ms, peak_ws_mib, peak_pagefile_mib and
  child_peak_ws_mib equal an independent parse of batch.log, stdout.txt and runner.json (differences only in the fourth decimal of time_per_step_ms).
- Spot checks by eye on p_amg_h2000_dt500, amg_h1000_dt250, d3_direct_h500_dt125, p_dg4_h250, thr_direct_h250_dt62p5_np1, cudss_h250_dt62p5,
  p_cg1c_h62p5: first-line date to "Started at" = prep_s_log; class minus java file time = java_compile_s_est; last table row = steps and counters;
  GPU 2216 - 1953 = 263.
- Review numbers reproduced: direct_h125_dt31p25 early 0.3112 %, late 9.5393 %, late share 0.99908; p_direct_h125_dt31p25 log peak 1148 (not 1177.6);
  dg4_h500 against dg4_h250 2.2523 %; p_dg4_h500 against p_dg4_h250 4.1273e-07.
- "1 core": the five np1 runs have cores_used = 1 and pass the name check.
- Units: COMSOL "MB" is MiB; GB summary = MB / 1000.
- No non-valid row has any value in ref, err_*, vs_direct_l2. The 15 valid rows without a reference (3D, smoke) say "no valid reference for this model".
- t2_cg1c (10 us) gets no error against the 100 us reference.
- The running case is `running`, the hand-written placeholder is `deferred`, neither timeout nor memory_limit.
- The real script with `--out` wrote only into the output folder. A second collection differs from the delivered `results_v2/summary.csv` only in
  the row of the running case (steps 211 -> 306), so the output is deterministic.

Synthetic bed (bed1 and the small beds)
- Status: exit 1 / null / missing -> failed; META solve_failed -> failed; killed "memory cap 24 GB" -> memory_limit; "time cap 150 min" -> timeout,
  also when the output is complete; "user abort" -> failed; real placeholder and `"status":"deferred"` -> deferred; missing done marker -> incomplete;
  file cut inside the SIG table -> incomplete; runner.json missing and old -> incomplete, fresh -> running; runner.json garbage or empty -> incomplete;
  stdout missing or empty -> incomplete; empty folder -> incomplete; stray file in runs/ ignored; killed 3D runs with cut logs parse without error and
  keep DOF, steps so far, base and peak.
- Data checks fire one at a time: rows removed at the end (rows_meta_mismatch, sample_count, end_time), with META rows edited (sample_count, end_time),
  one row removed, NaN, Infinity, text in a number, last time stamp changed, time axis shifted, time axis scaled, repeated time stamp, swapped rows,
  table printed twice, four columns, zero channel, selection count, store, runmode, missing batch.log.
- WARN: `warn:order`, `warn:precond` invalidate; `WARN,num_elem` does not.
- Name checks: method, h, dt, model (notch), dimension, missing dt tag, np in the name, np in runner.json against the log.
- Model matching: other tend, other dtout, other channel names, extra geometry key -> valid but no error, with a note.
- References: defaults are used without any option; `--ref` adds or replaces and leaves a note in references_used.json; unknown case -> note;
  invalid default reference -> every run of that model has no error, no fallback to another run, reference_report.csv empty.
- Encodings: runner.json with UTF-8 BOM, runner.json and stdout.txt in UTF-16 with BOM are read.
- Output guard: `--out runs/sub`, `--out runs`, `--out runs/../runs/sub` are refused.

## Not a defect, but worth knowing
- `--ref` may replace a default reference with any valid run (a coarser dG run, a thread run, a coarse MUMPS run). It is announced only by a note
  and by the `ref` column.
- A valid run under a non-standard name is `kind=other`: it keeps `valid=1` and an error, and analyze.py leaves it out. sweep_2d.ps1 still creates
  `dg4_h500_pristine`, which would be such a row.
- A completed run in which a SIG number was altered but stays a number cannot be detected (`..._r106`).

## Outcome of every synthetic case in bed1

| synthetic case | what was changed | status | valid | invalid_reasons / error |
| --- | --- | --- | --- | --- |
| cudss_h250_dt62p5 | unchanged copy of the real run | completed | 1 | err 7.933998e-02 vs dg4_h250 |
| cudss_h250_dt62p5_r2 | BYPASS? cuDSS run whose log lacks 'Using cuDSS.' | completed | 1 | err 7.933998e-02 vs dg4_h250 |
| d3_amg_h1000_dt250 | unchanged copy of the real run | completed | 1 | no valid reference for this model |
| d3_amg_h250_dt62p5 | unchanged copy of the real run | deferred | 0 | status:deferred |
| d3_direct_h1000_dt250 | unchanged copy of the real run | completed | 1 | no valid reference for this model |
| d3_direct_h2000_dt500_r205 | 2D content under a 3D name | completed | 0 | name_model_mismatch |
| d3_direct_h250_dt62p5 | placeholder with status key deferred, no killed | deferred | 0 | status:deferred |
| d3_mf_h500_dt125 | unchanged copy of the real run | running | 0 | status:running |
| dg4_h250 | unchanged copy of the real run | completed | 1 | err 0.000000e+00 vs dg4_h250 |
| dg4_h500_pristine | old pristine name dg4_h500_pristine (kind other) | completed | 1 | err 4.127302e-07 vs p_dg4_h250 |
| direct_h2000_dt500_r204 | pristine content under a notched name | completed | 0 | name_model_mismatch |
| direct_h250_dt62p5 | unchanged copy of the real run | completed | 1 | err 7.933998e-02 vs dg4_h250 |
| direct_h250_dt62p5_r2 | 1-core run under a plain benchmark repeat name | completed | 1 | err 7.933998e-02 vs dg4_h250 |
| p_amg_h2000_dt500 | unchanged copy of the real run | completed | 1 | err 4.205888e-01 vs p_dg4_h250 |
| p_amg_h2000_dt500_r201 | pristine MUMPS content under an AMG name | completed | 0 | name_method_mismatch:amg_is_direct |
| p_amg_h62p5_dt15p625 | copy of the real deferred placeholder, 2D name | deferred | 0 | status:deferred |
| p_cg1_h500 | unchanged copy of the real run | completed | 1 | err 1.530231e+00 vs p_dg4_h250 |
| p_cg1c_h250 | unchanged copy of the real run | completed | 1 | err 9.194800e-01 vs p_dg4_h250 |
| p_dg4_h1000 | unchanged copy of the real run | completed | 1 | err 1.306788e-05 vs p_dg4_h250 |
| p_dg4_h250 | unchanged copy of the real run | completed | 1 | err 0.000000e+00 vs p_dg4_h250 |
| p_dg4_h500 | unchanged copy of the real run | completed | 1 | err 4.127302e-07 vs p_dg4_h250 |
| p_dg4_h500_r2 | repeat of p_dg4_h500 (same h as coarser_1) | completed | 1 | err 4.127302e-07 vs p_dg4_h250 |
| p_direct_h1000_dt500_r202 | h 2000 content under h1000 name | completed | 0 | name_h_mismatch |
| p_direct_h2000_dt250_r203 | dt 500 content under dt250 name | completed | 0 | name_dt_mismatch |
| p_direct_h2000_dt500 | unchanged copy of the real run | completed | 1 | err 4.205882e-01 vs p_dg4_h250 |
| p_direct_h2000_dt500_copy | non-standard name (kind other) | completed | 1 | err 4.205882e-01 vs p_dg4_h250 |
| p_direct_h2000_dt500_r101 | control: plain copy with repeat suffix | completed | 1 | err 4.205882e-01 vs p_dg4_h250 |
| p_direct_h2000_dt500_r102 | last 300 SIG rows removed, META rows and done kept | completed | 0 | rows_meta_mismatch:1601_vs_1301;sample_count:1301_expected_1601;end_time:8.125e-05_expected_0.0001 |
| p_direct_h2000_dt500_r103 | last 300 SIG rows removed AND META,rows edited to 1301 | completed | 0 | sample_count:1301_expected_1601;end_time:8.125e-05_expected_0.0001 |
| p_direct_h2000_dt500_r104 | file cut in the middle of the SIG table (no done marker) | incomplete | 0 | status:incomplete |
| p_direct_h2000_dt500_r105 | one SIG row removed from the middle | completed | 0 | rows_meta_mismatch:1601_vs_1600;sample_count:1600_expected_1601 |
| p_direct_h2000_dt500_r106 | last SIG line cut mid-number but still 5 fields, done kept | completed | 1 | err 2.060715e+01 vs p_dg4_h250 |
| p_direct_h2000_dt500_r107 | one value replaced by NaN | completed | 0 | nonfinite_values |
| p_direct_h2000_dt500_r108 | one value replaced by Infinity | completed | 0 | nonfinite_values |
| p_direct_h2000_dt500_r109 | one value replaced by text 'abc' | completed | 0 | unparsable_signal_lines:1;rows_meta_mismatch:1601_vs_1600;sample_count:1600_expected_1601 |
| p_direct_h2000_dt500_r110 | last time stamp 1.0e-4 -> 1.5e-4 | completed | 0 | end_time:0.00015_expected_0.0001;nonuniform_time_grid |
| p_direct_h2000_dt500_r111 | all time stamps shifted by +1e-6 | completed | 0 | time_start_not_zero;end_time:0.000101_expected_0.0001;nonuniform_time_grid |
| p_direct_h2000_dt500_r112 | all time stamps scaled by 0.5 (ends at 50 us, META tend 100 us) | completed | 0 | end_time:5e-05_expected_0.0001;nonuniform_time_grid |
| p_direct_h2000_dt500_r113 | time stamp of row 700 repeated in row 701 | completed | 0 | time_not_increasing;nonuniform_time_grid |
| p_direct_h2000_dt500_r114 | rows 700 and 701 swapped | completed | 0 | time_not_increasing;nonuniform_time_grid |
| p_direct_h2000_dt500_r115 | META,phase,done removed (table complete) | incomplete | 0 | status:incomplete |
| p_direct_h2000_dt500_r116 | META,solve_failed,1 added (no WARN) | failed | 0 | status:failed |
| p_direct_h2000_dt500_r117 | solve_failed + WARN,solve Out of memory + stack trace, no SIG | failed | 0 | status:failed |
| p_direct_h2000_dt500_r118 | runner exit = 1 | failed | 0 | status:failed |
| p_direct_h2000_dt500_r119 | runner exit = null | failed | 0 | status:failed |
| p_direct_h2000_dt500_r120 | runner exit key missing | failed | 0 | status:failed |
| p_direct_h2000_dt500_r121 | killed = 'memory cap 24 GB', exit 1, stdout cut after solve_start | memory_limit | 0 | status:memory_limit |
| p_direct_h2000_dt500_r122 | killed = 'time cap 150 min', exit 1, stdout cut after solve_start | timeout | 0 | status:timeout |
| p_direct_h2000_dt500_r123 | killed = 'time cap 150 min' but output complete and exit 0 | timeout | 0 | status:timeout |
| p_direct_h2000_dt500_r124 | killed = 'user abort' | failed | 0 | status:failed |
| p_direct_h2000_dt500_r127 | runner.json deleted, all files 3 h old | incomplete | 0 | status:incomplete |
| p_direct_h2000_dt500_r128 | runner.json deleted, files fresh (touched now) | running | 0 | status:running |
| p_direct_h2000_dt500_r129 | runner.json deleted, newest file 25 min old (a solver silent for 25 min) | incomplete | 0 | status:incomplete |
| p_direct_h2000_dt500_r130 | runner.json deleted, stdout cut after solve_start, files 10 min old (queue aborted 10 min ago) | running | 0 | status:running |
| p_direct_h2000_dt500_r131 | WARN,order line added | completed | 0 | warn:order |
| p_direct_h2000_dt500_r132 | WARN,num_elem line added (harmless list) | completed | 1 | err 4.205882e-01 vs p_dg4_h250 |
| p_direct_h2000_dt500_r134 | lower-case 'warn,order' line (not the template's spelling) | completed | 1 | err 4.205882e-01 vs p_dg4_h250 |
| p_direct_h2000_dt500_r144 | tend changed consistently to 50 us (801 rows, META tend/rows edited) | completed | 1 | no valid reference for this model |
| p_direct_h2000_dt500_r145 | dtout changed consistently to 125 ns (every 2nd row, META edited) | completed | 1 | no valid reference for this model |
| p_direct_h2000_dt500_r146 | HDR channel names changed | completed | 1 | no valid reference for this model |
| p_direct_h2000_dt500_r147 | cfg gets a geometry key lx=0.07 | completed | 1 | no valid reference for this model |
| p_direct_h2000_dt500_r148 | META notch flipped to 1 under p_ name | completed | 0 | name_model_mismatch |
| p_direct_h2000_dt500_r153 | runner.json is garbage text | incomplete | 0 | status:incomplete |
| p_direct_h2000_dt500_r154 | runner.json is empty (0 bytes) | incomplete | 0 | status:incomplete |
| p_direct_h2000_dt500_r155 | runner.json is UTF-16 LE with BOM (PowerShell 5 Out-File default) | completed | 1 | err 4.205882e-01 vs p_dg4_h250 |
| p_direct_h2000_dt500_r156 | batch.log deleted | completed | 0 | no_dof_in_log |
| p_direct_h2000_dt500_r157 | stdout.txt deleted | incomplete | 0 | status:incomplete |
| p_direct_h2000_dt500_r158 | stdout.txt empty | incomplete | 0 | status:incomplete |
| p_direct_h2000_dt500_r159 | stdout.txt in UTF-16 LE with BOM | completed | 1 | err 4.205882e-01 vs p_dg4_h250 |
| p_direct_h2000_dt500_r160 | channel 3 all zeros | completed | 0 | empty_channel:R2vy |
| p_direct_h2000_dt500_r161 | channel 3 zero except one sample of 1e-300 | completed | 1 | err 6.844401e-01 vs p_dg4_h250 |
| p_direct_h2000_dt500_r162 | SIG lines have 4 columns only | completed | 0 | bad_signal_header;unparsable_signal_lines:1601;no_signal |
| p_direct_h2000_dt500_r163 | selection count sel_rcv2 = 2 | completed | 0 | selection_count:sel_rcv2=2 |
| p_direct_h2000_dt500_r164 | META,store line removed (store=all) | completed | 0 | store_not_selection |
| p_direct_h2000_dt500_r165 | runmode sol | completed | 0 | runmode_not_study |
| p_direct_h2000_dt500_r166 | BYPASS? runner has status=completed, exit=1, killed='time cap 150 min'; stdout without done marker | completed | 1 | err 4.205882e-01 vs p_dg4_h250 |
| p_direct_h2000_dt500_r167 | BYPASS? runner has status=completed and stdout has META,solve_failed,1 | completed | 1 | err 4.205882e-01 vs p_dg4_h250 |
| p_direct_h2000_dt500_r168 | BYPASS? cfg has rhoinf=0.5 (non-default damping) | completed | 1 | err 4.205882e-01 vs p_dg4_h250 |
| p_direct_h2000_dt500_r170 | BYPASS? runner peak_ws_mb = 0, wall_s = 0 | completed | 1 | err 4.205882e-01 vs p_dg4_h250 |
| p_direct_h2000_dt500_r171 | BYPASS? META,tend garbled ('abc') | completed | 1 | no valid reference for this model |
| p_direct_h2000_dt500_r172 | BYPASS? log step size differs from META dt (log says 2.5e-07 per step, 400 steps) | completed | 1 | err 4.205882e-01 vs p_dg4_h250 |
| p_direct_h2000_dt500_r173 | BYPASS? runner 'case' names another case | completed | 1 | err 4.205882e-01 vs p_dg4_h250 |
| p_direct_h2000_dt500_r174 | BYPASS? META,solve_s = 0 | completed | 1 | err 4.205882e-01 vs p_dg4_h250 |
| p_direct_h2000_dt500_r175 | BYPASS? cfg method differs from META method (cfg says imp_amg) | completed | 1 | err 4.205882e-01 vs p_dg4_h250 |
| p_direct_h2000_dt500_r176 | BYPASS? two SIG tables concatenated... second copy of all SIG rows appended | completed | 0 | rows_meta_mismatch:1601_vs_3202;time_not_increasing;sample_count:3202_expected_1601 |
| p_direct_h2000_r206 | implicit content, name without dt | completed | 0 | name_dt_missing |
| p_direct_h500_dt125 | empty folder | incomplete | 0 | status:incomplete |
| p_mf_h2000_dt500 | unchanged copy of the real run | completed | 1 | err 4.205870e-01 vs p_dg4_h250 |
| p_mf_h2000_dt500_r133 | WARN,precond line (matrix-free preconditioner not removed) | completed | 0 | warn:precond |
| smoke_cudss | unchanged copy of the real run | completed | 1 | no valid reference for this model |
| smoke_imp | unchanged copy of the real run | completed | 0 | missing_meta:notch |
| t2_cg1c | unchanged copy of the real run | completed | 1 | no valid reference for this model |
| thr_direct_h250_dt62p5_np1 | unchanged copy of the real run | completed | 1 | err 7.933998e-02 vs dg4_h250 |
| thr_direct_h250_dt62p5_np14 | unchanged copy of the real run | completed | 1 | err 7.933998e-02 vs dg4_h250 |
| thr_direct_h250_dt62p5_np1_x | runner np=4 but log says 1 core | completed | 0 | cores_mismatch:4_requested_1_used |
| thr_direct_h250_dt62p5_np3 | np1 content under an np3 name | completed | 0 | name_np_mismatch |
| thr_direct_h250_dt62p5_np7 | thread run whose log has no 'Using N cores' line | completed | 1 | err 7.933998e-02 vs dg4_h250 |
| thr_whatever_np14 | thr_ name with garbage base | completed | 1 | err 7.933998e-02 vs dg4_h250 |
| zz_empty_other | empty folder, non-standard name | incomplete | 0 | status:incomplete |

## Files in the scratch folder
- `report.md` (this file)
- Test builders and drivers: `build_bed.py`, `show_bed.py`, `show_rows.py`, `make_table.py`, `crash_tests.py`, `ref_tests.py`, `more_tests.py`,
  `kill_tests.py`, `placeholder_tests.py`, `mem_tests.py`
- Real-data checks: `compare_checked.py`, `log_crosscheck.py`, `mem_scan.py`, `mem_scan2.py`, `scan_logs.py`, `java_versions.py`
- Outputs: `bed1_run1.txt`, `bed1_table1.txt`, `bed1_table.md`, `crash_tests_out.txt`, `ref_tests_out.txt`, `more_tests_out.txt`,
  `kill_tests_out.txt`, `real_run.txt`, `real_out/` (collect.py output on the real runs), `bed1/`, `beds/`, `javaver/`
