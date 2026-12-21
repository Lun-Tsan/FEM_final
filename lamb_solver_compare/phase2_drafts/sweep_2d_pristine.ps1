<#
  2D sweep on the pristine plate (notch=0), end time 100 us: the accuracy set for experiments 1-3.

  Why: on the notched plate the finest implicit and the finest dG solutions converge to answers
  about 7 % apart, all of it after 40 us, when the notch-scattered waves arrive. The notch's sharp
  bottom corners make the scattered field converge slowly. On the pristine plate the two agree
  (0.67 % at h = 0.125 mm and shrinking), so propagation accuracy is measured here and the notched
  runs are kept for the scattering and damage-localization part.

    powershell -NoProfile -ExecutionPolicy Bypass -File sweep_2d_pristine.ps1 [-DryRun] [-Plan] [-Only <regex>] [-RetryStopped] [-NoRetryFailed]

  Resumable. What happens to a case that already has a folder is decided in sweep_common.ps1:
    completed: skipped | running: skipped | deferred: skipped | stopped at a cap: skipped (run again with -RetryStopped)
    failed or interrupted: run again, the old attempt is moved to runs_archive\ (skipped with -NoRetryFailed)
  One line per case goes to results_v2\sweep_2d_pristine.log (cases skipped as completed are only counted).
  Exit code: 0 only if every case ended completed, or was skipped as completed or deferred. Otherwise 1.
  -DryRun only lists the cases. -Plan lists the state of every case and what the sweep would do; it runs nothing.
  -CompileExe and -BatchExe replace the two COMSOL programs (for tests with stubs).
  Prefix p_ = pristine.
  p_cg1c = explicit linear elements with a consistent mass matrix (optional experiment 7).
#>
param([switch]$DryRun, [string]$Only = '', [switch]$RetryStopped, [switch]$NoRetryFailed, [switch]$Plan,
  [string]$CompileExe = '', [string]$BatchExe = '')
$ErrorActionPreference = 'Continue'
$root = $PSScriptRoot
. (Join-Path $root 'sweep_common.ps1')
$T = 'tend=100e-6;notch=0'
$cases = [ordered]@{}
function Tag([double]$v) { return ($v.ToString([Globalization.CultureInfo]::InvariantCulture) -replace '\.', 'p') }

foreach ($pair in @(@(2000, 500), @(1000, 250), @(500, 125), @(250, 62.5), @(125, 31.25))) {
  $h = $pair[0]; $dt = $pair[1]; $tag = "h$(Tag $h)_dt$(Tag $dt)"
  $cases["p_direct_$tag"] = "method=imp_direct;h=$($h)e-6;dt=$($dt)e-9;$T"
  $cases["p_amg_$tag"]    = "method=imp_amg;h=$($h)e-6;dt=$($dt)e-9;$T"
  if ($h -ge 250) { $cases["p_mf_$tag"] = "method=imp_mf;h=$($h)e-6;dt=$($dt)e-9;$T" }
}
# time-step study, error only (the three implicit solvers give the same error on the same mesh)
foreach ($dt in @(500, 250, 125, 31.25)) { $cases["p_direct_h250_dt$(Tag $dt)"] = "method=imp_direct;h=250e-6;dt=$($dt)e-9;$T" }
foreach ($h in @(500, 250, 125, 62.5, 31.25)) { $cases["p_cg1_h$(Tag $h)"] = "method=exp_cg;h=$($h)e-6;$T" }
foreach ($h in @(250, 125, 62.5)) { $cases["p_cg1c_h$(Tag $h)"] = "method=exp_cg;mass=consistent;h=$($h)e-6;$T" }
foreach ($h in @(4000, 2000, 1000, 500, 250)) { $cases["p_dg4_h$(Tag $h)"] = "method=exp_dg;order=4;h=$($h)e-6;$T" }

$cases = Select-SweepCases $cases $Only
if ($DryRun) { foreach ($c in $cases.Keys) { "{0,-26} {1}" -f $c, $cases[$c] }; "$($cases.Count) cases"; return }

$code = 1
Invoke-Sweep -Name 'sweep_2d_pristine' -Root $root -Cases $cases -RunArgs @{ MaxMinutes = 90 } -Note 'time cap 90 min' -RetryStopped:$RetryStopped -NoRetryFailed:$NoRetryFailed -Plan:$Plan -CompileExe $CompileExe -BatchExe $BatchExe -ExitCode ([ref]$code)
exit $code
