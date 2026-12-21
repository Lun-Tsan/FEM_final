<#
  Experiment 5, 3D half model (src\LambPlate3D.java.tmpl), end time 50 us.
  Three resolution levels per method, coarse level of every method first, so partial
  results are usable if the night runs out. Optional 6 (cuDSS) at the end.

    powershell -NoProfile -ExecutionPolicy Bypass -File sweep_3d.ps1 [-DryRun] [-Plan] [-Only <regex>] [-MaxMemGB 24] [-MaxMinutes 150] [-RetryStopped] [-NoRetryFailed]

  Each run is stopped if its private memory passes MaxMemGB (this PC has about 34 GB free
  and about 27 GB of commit headroom with the usual programs open) or it runs longer than
  MaxMinutes. A stopped run is recorded in runner.json (status timeout or memory_limit, and
  "killed") and not run again on resume unless -RetryStopped is given (-RetryKilled, the old
  name of that switch, still works).

  Resumable. What happens to a case that already has a folder is decided in sweep_common.ps1:
    completed: skipped | running: skipped | deferred: skipped | stopped at a cap: skipped (run again with -RetryStopped)
    failed or interrupted: run again, the old attempt is moved to runs_archive\ (skipped with -NoRetryFailed)
  One line per case goes to results_v2\sweep_3d.log (cases skipped as completed are only counted).
  Exit code: 0 only if every case ended completed, or was skipped as completed or deferred. Otherwise 1.
  -DryRun only lists the cases. -Plan lists the state of every case and what the sweep would do; it runs nothing.
  -CompileExe and -BatchExe replace the two COMSOL programs (for tests with stubs).
#>
param([switch]$DryRun, [double]$MaxMemGB = 24, [double]$MaxMinutes = 150, [Alias('RetryKilled')][switch]$RetryStopped,
  [string]$Only = '', [switch]$NoRetryFailed, [switch]$Plan, [string]$CompileExe = '', [string]$BatchExe = '')
$ErrorActionPreference = 'Continue'
$root = $PSScriptRoot
. (Join-Path $root 'sweep_common.ps1')
# pristine plate (same blocks, notch filled), for the same reason as sweep_2d_pristine.ps1:
# the notch corners would limit the accuracy of every method and of the reference alike
$T = 'tend=50e-6;notch=0'
function Tag([double]$v) { return ($v.ToString([Globalization.CultureInfo]::InvariantCulture) -replace '\.', 'p') }
$cases = [ordered]@{}
$levels = @(
  @{ h = 1000; dt = 250;  cg = 500; dg = 4000 },
  @{ h = 500;  dt = 125;  cg = 250; dg = 2000 },
  @{ h = 250;  dt = 62.5; cg = 125; dg = 1000 }
)
foreach ($lv in $levels) {
  $tag = "h$(Tag $lv.h)_dt$(Tag $lv.dt)"
  $cases["d3_direct_$tag"] = "method=imp_direct;h=$($lv.h)e-6;dt=$($lv.dt)e-9;$T"
  $cases["d3_amg_$tag"]    = "method=imp_amg;h=$($lv.h)e-6;dt=$($lv.dt)e-9;$T"
  if ($lv.h -ge 500) { $cases["d3_mf_$tag"] = "method=imp_mf;h=$($lv.h)e-6;dt=$($lv.dt)e-9;$T" }
  $cases["d3_cg1_h$(Tag $lv.cg)"] = "method=exp_cg;h=$($lv.cg)e-6;$T"
  $cases["d3_dg4_h$(Tag $lv.dg)"] = "method=exp_dg;order=4;h=$($lv.dg)e-6;$T"
}
$cases["d3_cudss_h500_dt125"]  = "method=imp_direct;direct=cudss;h=500e-6;dt=125e-9;$T"
$cases["d3_cudss_h250_dt62p5"] = "method=imp_direct;direct=cudss;h=250e-6;dt=62.5e-9;$T"

$cases = Select-SweepCases $cases $Only
if ($DryRun) { foreach ($c in $cases.Keys) { "{0,-26} {1}" -f $c, $cases[$c] }; "$($cases.Count) cases"; return }

$code = 1
Invoke-Sweep -Name 'sweep_3d' -Root $root -Cases $cases -RunArgs @{ Template = 'LambPlate3D'; MaxMemGB = $MaxMemGB; MaxMinutes = $MaxMinutes } -Note "caps $MaxMemGB GB / $MaxMinutes min" -RetryStopped:$RetryStopped -NoRetryFailed:$NoRetryFailed -Plan:$Plan -CompileExe $CompileExe -BatchExe $BatchExe -ExitCode ([ref]$code)
exit $code
