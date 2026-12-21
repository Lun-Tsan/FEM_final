<#
  2D sweep on the pristine plate (notch=0), end time 100 us: the accuracy set for experiments 1-3.

  Why: on the notched plate the finest implicit and the finest dG solutions converge to answers
  about 7 % apart, all of it after 40 us, when the notch-scattered waves arrive. The notch's sharp
  bottom corners make the scattered field converge slowly. On the pristine plate the two agree
  (0.67 % at h = 0.125 mm and shrinking), so propagation accuracy is measured here and the notched
  runs are kept for the scattering and damage-localization part.

    powershell -NoProfile -ExecutionPolicy Bypass -File sweep_2d_pristine.ps1 [-DryRun]

  Resumable: a case that already has signals is skipped. Prefix p_ = pristine.
  p_cg1c = explicit linear elements with a consistent mass matrix (optional experiment 7).
#>
param([switch]$DryRun)
$ErrorActionPreference = 'Continue'
$root = $PSScriptRoot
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

if ($DryRun) { foreach ($c in $cases.Keys) { "{0,-26} {1}" -f $c, $cases[$c] }; "$($cases.Count) cases"; return }

$log = Join-Path $root 'results\sweep_2d_pristine.log'
New-Item -ItemType Directory -Force -Path (Join-Path $root 'results') | Out-Null
Add-Content -Path $log -Value "$(Get-Date -Format s)  start, $($cases.Count) cases" -Encoding UTF8
foreach ($c in $cases.Keys) {
  $runDir = Join-Path $root "runs\$c"
  $out = Join-Path $runDir 'stdout.txt'
  if ((Test-Path (Join-Path $runDir 'runner.json')) -and (Test-Path $out) -and (Select-String -Path $out -Pattern '^SIG' -Quiet)) { continue }
  $line = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'run_case.ps1') -Case $c -Cfg $cases[$c] -MaxMinutes 90 2>&1
  Add-Content -Path $log -Value "$(Get-Date -Format s)  $line" -Encoding UTF8
  Write-Output "$(Get-Date -Format s)  $line"
}
Add-Content -Path $log -Value "$(Get-Date -Format s)  end" -Encoding UTF8
