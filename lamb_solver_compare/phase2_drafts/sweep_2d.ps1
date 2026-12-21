<#
  2D sweep: every method on several mesh levels, end time 100 us.
  Runs one case at a time and can simply be started again after an interruption. What happens to a case
  that already has a folder is decided in sweep_common.ps1 from running.lock and runner.json:
    completed: skipped | running: skipped | deferred: skipped | stopped at a cap: skipped (run again with -RetryStopped)
    failed or interrupted: run again, the old attempt is moved to runs_archive\ (skipped with -NoRetryFailed)

    powershell -NoProfile -ExecutionPolicy Bypass -File sweep_2d.ps1 [-Only <regex>] [-RetryStopped] [-NoRetryFailed] [-NoCollect]

  Case names use micrometres for h and nanoseconds for dt ("p" = decimal point).
  -DryRun only lists the cases. -Plan lists the state of every case and what the sweep would do; it runs nothing.
  -Only <regex> restricts the sweep to the matching case names.
  One line per case goes to results_v2\sweep_2d.log (cases skipped as completed are only counted).
  Exit code: 0 only if every case ended completed, or was skipped as completed or deferred. Otherwise 1.
  At the end collect.py refreshes results_v2\summary.csv; its output goes to results_v2\sweep_2d_collect.log.
  If collect.py fails although every case is fine the exit code is 2. -NoCollect leaves that step out.
  -Python, -CompileExe and -BatchExe replace python and the two COMSOL programs (for tests with stubs).
#>
param([switch]$DryRun, [string]$Only = '', [switch]$RetryStopped, [switch]$NoRetryFailed, [switch]$Plan, [switch]$NoCollect,
  [string]$Python = 'python', [string]$CompileExe = '', [string]$BatchExe = '')
$ErrorActionPreference = 'Continue'
$root = $PSScriptRoot
. (Join-Path $root 'sweep_common.ps1')
$T = 'tend=100e-6'
$cases = [ordered]@{}
function Tag([double]$v) { return ($v.ToString([Globalization.CultureInfo]::InvariantCulture) -replace '\.', 'p') }

# Implicit generalized-alpha, quadratic serendipity. dt grows with h (fixed Courant number),
# so each step down the list refines space and time together.
$diag = @(@(2000, 500), @(1000, 250), @(500, 125), @(250, 62.5), @(125, 31.25))
foreach ($pair in $diag) {
  $h = $pair[0]; $dt = $pair[1]; $tag = "h$(Tag $h)_dt$(Tag $dt)"
  $cases["direct_$tag"] = "method=imp_direct;h=$($h)e-6;dt=$($dt)e-9;$T"
  $cases["amg_$tag"]    = "method=imp_amg;h=$($h)e-6;dt=$($dt)e-9;$T"
  if ($h -ge 250) { $cases["mf_$tag"] = "method=imp_mf;h=$($h)e-6;dt=$($dt)e-9;$T" }   # unpreconditioned CG gets slow below this
}
# Time-step study on the h = 0.25 mm mesh, all three implicit solvers (dt = 62.5 ns is in the list above).
# For the Krylov solvers this also gives iterations per step against dt / dt_CFL.
foreach ($dt in @(500, 250, 125, 31.25)) {
  $cases["direct_h250_dt$(Tag $dt)"] = "method=imp_direct;h=250e-6;dt=$($dt)e-9;$T"
  $cases["amg_h250_dt$(Tag $dt)"]    = "method=imp_amg;h=250e-6;dt=$($dt)e-9;$T"
  $cases["mf_h250_dt$(Tag $dt)"]     = "method=imp_mf;h=250e-6;dt=$($dt)e-9;$T"
}
# Explicit, linear elements, lumped mass, central difference (Explicit Dynamics)
foreach ($h in @(500, 250, 125, 62.5, 31.25)) { $cases["cg1_h$(Tag $h)"] = "method=exp_cg;h=$($h)e-6;$T" }
# Explicit, quartic discontinuous Galerkin, 4th-order Runge-Kutta (Elastic Waves, Time Explicit)
foreach ($h in @(4000, 2000, 1000, 500, 250)) { $cases["dg4_h$(Tag $h)"] = "method=exp_dg;order=4;h=$($h)e-6;$T" }
# Experiment 0: pristine plate, same mesh blocks, for clean arrival times against Rayleigh-Lamb theory
$cases["dg4_h500_pristine"] = "method=exp_dg;order=4;h=500e-6;notch=0;$T"
# Optional 6, cheap 2D part, last so it never delays the core cases: other direct solvers on the two finest meshes
foreach ($pair in @(@(250, 62.5), @(125, 31.25))) {
  $tag = "h$(Tag $pair[0])_dt$(Tag $pair[1])"
  $cases["pardiso_$tag"] = "method=imp_direct;direct=pardiso;h=$($pair[0])e-6;dt=$($pair[1])e-9;$T"
  $cases["cudss_$tag"]   = "method=imp_direct;direct=cudss;h=$($pair[0])e-6;dt=$($pair[1])e-9;$T"
}

$cases = Select-SweepCases $cases $Only
if ($DryRun) { foreach ($c in $cases.Keys) { "{0,-26} {1}" -f $c, $cases[$c] }; "$($cases.Count) cases"; return }

$code = 1
Invoke-Sweep -Name 'sweep_2d' -Root $root -Cases $cases -RetryStopped:$RetryStopped -NoRetryFailed:$NoRetryFailed -Plan:$Plan -CompileExe $CompileExe -BatchExe $BatchExe -ExitCode ([ref]$code)
if ($Plan) { exit 0 }
if (-not $NoCollect) {
  $step = Invoke-LoggedStep -FilePath $Python -Arguments ('-I "{0}"' -f (Join-Path $root 'collect.py')) -LogPath (Join-Path $root 'results_v2\sweep_2d_collect.log') -Title 'collect.py after sweep_2d'
  if ($step.exit -eq 0) {
    Write-Output "summary: $(Join-Path $root 'results_v2\summary.csv') (collect.py exit code 0, its output: $($step.log))"
  } else {
    Write-Output "collect.py FAILED, exit code $($step.exit) $($step.problem): results_v2\summary.csv was NOT refreshed; see $($step.log)"
    if ($code -eq 0) { $code = 2 }
  }
}
exit $code
