<#
  Experiment 4, thread scaling: five 2D cases of the main sweep, run again with a fixed
  COMSOL thread count (-np). The i7-14700 has 8 performance cores with two threads each
  and 12 efficiency cores: 20 cores, 28 threads. COMSOL picks 14 by default.

    powershell -NoProfile -ExecutionPolicy Bypass -File sweep_threads.ps1 [-DryRun]

  Resumable: a case that already has signals is skipped. Case name: thr_<base>_np<N>.
  np = 14 repeats the main sweep's setting, so it doubles as a repeat timing.
#>
param([switch]$DryRun)
$ErrorActionPreference = 'Continue'
$root = $PSScriptRoot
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
if ($DryRun) { foreach ($c in $cases.Keys) { "{0,-34} np={1,-3} {2}" -f $c, $cases[$c][1], $cases[$c][0] }; "$($cases.Count) cases"; return }

$log = Join-Path $root 'results\sweep_threads.log'
New-Item -ItemType Directory -Force -Path (Join-Path $root 'results') | Out-Null
Add-Content -Path $log -Value "$(Get-Date -Format s)  start, $($cases.Count) cases" -Encoding UTF8
foreach ($c in $cases.Keys) {
  $runDir = Join-Path $root "runs\$c"
  $out = Join-Path $runDir 'stdout.txt'
  if ((Test-Path (Join-Path $runDir 'runner.json')) -and (Test-Path $out) -and (Select-String -Path $out -Pattern '^SIG' -Quiet)) { continue }
  $line = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'run_case.ps1') -Case $c -Cfg $cases[$c][0] -Np $cases[$c][1] -MaxMinutes 60 2>&1
  Add-Content -Path $log -Value "$(Get-Date -Format s)  $line" -Encoding UTF8
  Write-Output "$(Get-Date -Format s)  $line"
}
Add-Content -Path $log -Value "$(Get-Date -Format s)  end" -Encoding UTF8
