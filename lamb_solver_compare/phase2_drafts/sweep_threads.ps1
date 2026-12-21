<#
  Experiment 4, thread scaling: five 2D cases of the main sweep, run again with a fixed
  COMSOL thread count (-np). The i7-14700 has 8 performance cores with two threads each
  and 12 efficiency cores: 20 cores, 28 threads. COMSOL picks 14 by default.

    powershell -NoProfile -ExecutionPolicy Bypass -File sweep_threads.ps1 [-DryRun] [-Plan] [-Only <regex>] [-RetryStopped] [-NoRetryFailed]

  Resumable. What happens to a case that already has a folder is decided in sweep_common.ps1:
    completed: skipped | running: skipped | deferred: skipped | stopped at a cap: skipped (run again with -RetryStopped)
    failed or interrupted: run again, the old attempt is moved to runs_archive\ (skipped with -NoRetryFailed)
  One line per case goes to results_v2\sweep_threads.log (cases skipped as completed are only counted).
  Exit code: 0 only if every case ended completed, or was skipped as completed or deferred. Otherwise 1.
  -DryRun only lists the cases. -Plan lists the state of every case and what the sweep would do; it runs nothing.
  -CompileExe and -BatchExe replace the two COMSOL programs (for tests with stubs).
  Case name: thr_<base>_np<N>.
  np = 14 repeats the main sweep's setting, so it doubles as a repeat timing.
#>
param([switch]$DryRun, [string]$Only = '', [switch]$RetryStopped, [switch]$NoRetryFailed, [switch]$Plan,
  [string]$CompileExe = '', [string]$BatchExe = '')
$ErrorActionPreference = 'Continue'
$root = $PSScriptRoot
. (Join-Path $root 'sweep_common.ps1')
$base = [ordered]@{
  'direct_h250_dt62p5' = 'method=imp_direct;h=250e-6;dt=62.5e-9;tend=100e-6'
  'amg_h250_dt62p5'    = 'method=imp_amg;h=250e-6;dt=62.5e-9;tend=100e-6'
  'mf_h250_dt62p5'     = 'method=imp_mf;h=250e-6;dt=62.5e-9;tend=100e-6'
  'cg1_h125'           = 'method=exp_cg;h=125e-6;tend=100e-6'
  'dg4_h1000'          = 'method=exp_dg;order=4;h=1000e-6;tend=100e-6'
}
$cases = [ordered]@{}
foreach ($n in @(28, 20, 14, 8, 4, 2, 1)) {          # slowest (np = 1) last
  foreach ($b in $base.Keys) { $cases["thr_$($b)_np$n"] = @($base[$b], "$n") }
}
$cases = Select-SweepCases $cases $Only
if ($DryRun) { foreach ($c in $cases.Keys) { "{0,-34} np={1,-3} {2}" -f $c, $cases[$c][1], $cases[$c][0] }; "$($cases.Count) cases"; return }

$code = 1
Invoke-Sweep -Name 'sweep_threads' -Root $root -Cases $cases -RunArgs @{ MaxMinutes = 60 } -Note 'time cap 60 min' -RetryStopped:$RetryStopped -NoRetryFailed:$NoRetryFailed -Plan:$Plan -CompileExe $CompileExe -BatchExe $BatchExe -ExitCode ([ref]$code)
exit $code
