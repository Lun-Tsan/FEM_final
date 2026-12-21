<#
  Overnight queue. The stages run in this order; a stage with failures does not stop the later sweeps:
    1. 2D pristine sweep (accuracy set for experiments 1-3, plus optional 7)
    2. thread scaling (experiment 4)
    3. 3D pristine sweep (experiment 5, optional 6 at the end)
    4. collect.py: one summary of every run folder, written to results_v2\ (its three references are built in)
    5. analyze.py: tables, figures and ANALYSIS.md in results_v2\ (left out when collect.py failed)
  Every sweep is resumable, so this script can simply be started again after an interruption.

    powershell -NoProfile -ExecutionPolicy Bypass -File overnight.ps1 [-Only <regex>] [-RetryStopped] [-NoRetryFailed]

  The exit code of every stage is recorded. The output of collect.py and analyze.py is appended to
  results_v2\overnight_collect.log and results_v2\overnight_analyze.log. The table of stages is printed at
  the end and appended to results_v2\overnight.log.
  Exit code: 0 only if every stage ended with exit code 0, otherwise 1. A sweep ends with 0 only if each of
  its cases is completed (or deferred); the cases are listed in results_v2\sweep_*.log.
  -Only, -RetryStopped and -NoRetryFailed are passed on to the three sweeps.
  -Python, -CompileExe and -BatchExe replace python and the two COMSOL programs (for tests with stubs).
#>
param([string]$Only = '', [switch]$RetryStopped, [switch]$NoRetryFailed,
  [string]$Python = 'python', [string]$CompileExe = '', [string]$BatchExe = '')
$ErrorActionPreference = 'Continue'
$root = $PSScriptRoot
. (Join-Path $root 'sweep_common.ps1')
$outDir = Join-Path $root 'results_v2'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$queueStart = Get-Date
$stages = @()
$pass = @()
if ($Only) { $pass += @('-Only', $Only) }
if ($RetryStopped) { $pass += '-RetryStopped' }
if ($NoRetryFailed) { $pass += '-NoRetryFailed' }
if ($CompileExe) { $pass += @('-CompileExe', $CompileExe) }
if ($BatchExe) { $pass += @('-BatchExe', $BatchExe) }

foreach ($name in 'sweep_2d_pristine', 'sweep_threads', 'sweep_3d') {
  $script = Join-Path $root "$name.ps1"
  $sw = [Diagnostics.Stopwatch]::StartNew()
  $code = -1; $tally = ''
  if (Test-Path -LiteralPath $script -PathType Leaf) {
    $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $script) + $pass
    & powershell @a | ForEach-Object { $_; if ("$_" -match ' tally: (.*)$') { $tally = $Matches[1] } }
    $code = $LASTEXITCODE
  } else { $tally = "script not found: $script" }
  $sw.Stop()
  if (-not $tally) { $tally = 'the sweep printed no tally line' }
  $verdict = 'NOT OK'; if ($code -eq 0) { $verdict = 'ok' }
  $stages += [pscustomobject]@{ stage = $name; exit = "$code"; minutes = $sw.Elapsed.TotalMinutes; ok = ($code -eq 0); note = "$verdict. $tally" }
}

$collect = Invoke-LoggedStep -FilePath $Python -Arguments ('-I "{0}"' -f (Join-Path $root 'collect.py')) -LogPath (Join-Path $outDir 'overnight_collect.log') -Title 'collect.py (overnight queue)'
$collectOk = ($collect.exit -eq 0)
$note = "ok. output: $($collect.log)"
if (-not $collectOk) { $note = "NOT OK $($collect.problem). results_v2\summary.csv was NOT refreshed; see $($collect.log)" }
$stages += [pscustomobject]@{ stage = 'collect.py'; exit = "$($collect.exit)"; minutes = $collect.seconds / 60; ok = $collectOk; note = $note }

if ($collectOk) {
  $analyze = Invoke-LoggedStep -FilePath $Python -Arguments ('-I "{0}"' -f (Join-Path $root 'analyze.py')) -LogPath (Join-Path $outDir 'overnight_analyze.log') -Title 'analyze.py (overnight queue)'
  $analyzeOk = ($analyze.exit -eq 0)
  $note = "ok. output: $($analyze.log)"
  if (-not $analyzeOk) { $note = "NOT OK $($analyze.problem). tables and figures may be stale; see $($analyze.log)" }
  $stages += [pscustomobject]@{ stage = 'analyze.py'; exit = "$($analyze.exit)"; minutes = $analyze.seconds / 60; ok = $analyzeOk; note = $note }
} else {
  $stages += [pscustomobject]@{ stage = 'analyze.py'; exit = 'not run'; minutes = 0; ok = $false; note = 'NOT OK. left out because collect.py failed: tables and figures are stale' }
}

$bad = @($stages | Where-Object { -not $_.ok })
$lines = @()
$lines += "$(Get-Date -Format s)  overnight queue, started $($queueStart.ToString('s')): stages"
$lines += ("  {0,-18} {1,-9} {2,8}  {3}" -f 'stage', 'exit code', 'minutes', 'result')
foreach ($s in $stages) { $lines += ("  {0,-18} {1,-9} {2,8:0.0}  {3}" -f $s.stage, $s.exit, $s.minutes, $s.note) }
if ($bad.Count -gt 0) {
  $final = 1
  $lines += "$(Get-Date -Format s)  overnight queue ended with FAILURES: $($bad.Count) of $($stages.Count) stages are not ok ($((@($bad | ForEach-Object { $_.stage })) -join ', ')). The result set is NOT complete. Exit code 1."
} else {
  $final = 0
  $lines += "$(Get-Date -Format s)  overnight queue ended: all $($stages.Count) stages ok, every selected case of the three sweeps is completed or deferred. Summary in results_v2\summary.csv. Exit code 0."
}
foreach ($l in $lines) { Write-Output $l }
try { Add-Content -LiteralPath (Join-Path $outDir 'overnight.log') -Value $lines -Encoding UTF8 -ErrorAction Stop } catch { Write-Output "(results_v2\overnight.log could not be written: $($_.Exception.Message))" }
exit $final
