<#
  Experiment 5, 3D half model (src\LambPlate3D.java.tmpl), end time 50 us.
  Three resolution levels per method, coarse level of every method first, so partial
  results are usable if the night runs out. Optional 6 (cuDSS) at the end.

    powershell -NoProfile -ExecutionPolicy Bypass -File sweep_3d.ps1 [-DryRun] [-MaxMemGB 24] [-MaxMinutes 150] [-RetryKilled]

  Each run is stopped if its private memory passes MaxMemGB (this PC has about 34 GB free
  and about 27 GB of commit headroom with the usual programs open) or it runs longer than
  MaxMinutes. A stopped run is recorded in runner.json ("killed") and not retried on resume
  unless -RetryKilled is given.
#>
param([switch]$DryRun, [double]$MaxMemGB = 24, [double]$MaxMinutes = 150, [switch]$RetryKilled)
$ErrorActionPreference = 'Continue'
$root = $PSScriptRoot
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

if ($DryRun) { foreach ($c in $cases.Keys) { "{0,-26} {1}" -f $c, $cases[$c] }; "$($cases.Count) cases"; return }

$log = Join-Path $root 'results\sweep_3d.log'
New-Item -ItemType Directory -Force -Path (Join-Path $root 'results') | Out-Null
Add-Content -Path $log -Value "$(Get-Date -Format s)  start, $($cases.Count) cases, caps $MaxMemGB GB / $MaxMinutes min" -Encoding UTF8
foreach ($c in $cases.Keys) {
  $runDir = Join-Path $root "runs\$c"
  $out = Join-Path $runDir 'stdout.txt'
  $rj = Join-Path $runDir 'runner.json'
  if ((Test-Path $rj) -and (Test-Path $out) -and (Select-String -Path $out -Pattern '^SIG' -Quiet)) { continue }
  if ((Test-Path $rj) -and -not $RetryKilled) {
    $prev = Get-Content $rj -Raw | ConvertFrom-Json
    if ($prev.killed) { Add-Content -Path $log -Value "$(Get-Date -Format s)  skip $c (stopped before: $($prev.killed))" -Encoding UTF8; continue }
  }
  $line = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'run_case.ps1') -Case $c -Cfg $cases[$c] -Template LambPlate3D -MaxMemGB $MaxMemGB -MaxMinutes $MaxMinutes 2>&1
  Add-Content -Path $log -Value "$(Get-Date -Format s)  $line" -Encoding UTF8
  Write-Output "$(Get-Date -Format s)  $line"
}
Add-Content -Path $log -Value "$(Get-Date -Format s)  end" -Encoding UTF8
