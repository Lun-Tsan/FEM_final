# Columns of summary.csv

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
