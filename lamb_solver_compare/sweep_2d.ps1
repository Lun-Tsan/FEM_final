<#
  2D sweep: every method on several mesh levels, end time 100 us.
  Runs one case at a time. A case that already finished with signals is skipped,
  so the script can simply be started again after an interruption.

    powershell -NoProfile -ExecutionPolicy Bypass -File sweep_2d.ps1

  Case names use micrometres for h and nanoseconds for dt ("p" = decimal point).
  -DryRun only lists the cases.
#>
param([switch]$DryRun)
$ErrorActionPreference = 'Continue'
$root = $PSScriptRoot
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

if ($DryRun) { foreach ($c in $cases.Keys) { "{0,-26} {1}" -f $c, $cases[$c] }; "$($cases.Count) cases"; return }

$log = Join-Path $root 'results\sweep_2d.log'
New-Item -ItemType Directory -Force -Path (Join-Path $root 'results') | Out-Null
Add-Content -Path $log -Value "$(Get-Date -Format s)  sweep start, $($cases.Count) cases" -Encoding UTF8
foreach ($c in $cases.Keys) {
  $runDir = Join-Path $root "runs\$c"
  $out = Join-Path $runDir 'stdout.txt'
  if ((Test-Path (Join-Path $runDir 'runner.json')) -and (Test-Path $out) -and (Select-String -Path $out -Pattern '^SIG' -Quiet)) {
    Add-Content -Path $log -Value "$(Get-Date -Format s)  skip $c (done)" -Encoding UTF8
    continue
  }
  $line = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'run_case.ps1') -Case $c -Cfg $cases[$c] 2>&1
  Add-Content -Path $log -Value "$(Get-Date -Format s)  $line" -Encoding UTF8
  Write-Output "$(Get-Date -Format s)  $line"
}
Add-Content -Path $log -Value "$(Get-Date -Format s)  sweep end" -Encoding UTF8
python -I (Join-Path $root 'collect.py') --ref dg4_h250 | Out-Null
Write-Output "summary: $(Join-Path $root 'results\summary.csv')"
