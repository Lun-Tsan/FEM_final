# Self-test of the staged prototype (runlib.ps1, run_case_v2.ps1) in a sandbox. COMSOL is never started:
# every run uses -SelfTest, and -Root points into ..\sandbox\v2. The last block classifies the real runs\ folder READ-ONLY.
param([string]$RealRuns = '')
$ErrorActionPreference = 'Continue'
$here = $PSScriptRoot
. (Join-Path $here 'runlib.ps1')
$sb = [IO.Path]::GetFullPath((Join-Path $here '..\sandbox\v2'))
if ($sb -notlike '*\scratchpad\verify\integrity-resume\sandbox\v2') { throw "unexpected sandbox path $sb" }
if (Test-Path -LiteralPath $sb) { Remove-Item -LiteralPath $sb -Recurse -Force }
$proj = Join-Path $sb 'proj'
New-Item -ItemType Directory -Force -Path (Join-Path $proj 'runs'), (Join-Path $proj 'src'), (Join-Path $proj 'results') | Out-Null
'// dummy template' | Set-Content (Join-Path $proj 'src\LambPlate2D.java.tmpl')
'keep me' | Set-Content (Join-Path $proj 'results\keep.txt')
$rc = Join-Path $here 'run_case_v2.ps1'
function Run([string]$Case, [string]$Mode, [string[]]$Extra = @()) {
  $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $rc, '-Case', $Case, '-Cfg', 'method=stub', '-Root', $proj, '-SelfTest', $Mode) + $Extra
  $o = & powershell @a 2>&1
  return [pscustomobject]@{ code = $LASTEXITCODE; text = (($o | Out-String) -replace '\s+', ' ').Trim() }
}
function Show([string]$label, $r) { "  {0,-46} exit {1,-3} {2}" -f $label, $r.code, $r.text.Substring(0, [Math]::Min(150, $r.text.Length)) }
function Tree { ((Get-ChildItem -LiteralPath $proj -Recurse -Directory | ForEach-Object { $_.FullName.Substring($proj.Length + 1) }) -join ' | ') }

"=== a. case names"
foreach ($bad in '.', '..', '*', 'a[12]', 'x y', '..\results', 'CON', 'ok_name') { "  Test-CaseName '{0}' -> {1}" -f $bad, (Test-CaseName $bad) }
Show "-Case '..' " (Run '..' 'ok')
Show "-Case '*'  " (Run '*' 'ok')
"  results\keep.txt still there: " + (Test-Path -LiteralPath (Join-Path $proj 'results\keep.txt'))

"=== b. first run, c. second run refused, d. -Rerun archives"
Show 'caseA first run' (Run 'caseA' 'ok')
$h1 = (Get-FileHash -LiteralPath (Join-Path $proj 'runs\caseA\runner.json')).Hash
Show 'caseA again, no -Rerun' (Run 'caseA' 'ok')
"  runner.json of the completed run unchanged: " + ($h1 -eq (Get-FileHash -LiteralPath (Join-Path $proj 'runs\caseA\runner.json')).Hash)
Show 'caseA -Rerun' (Run 'caseA' 'ok' @('-Rerun'))
"  archived runner.json identical to the first one: " + ($h1 -eq (Get-FileHash -LiteralPath ((Get-ChildItem -LiteralPath (Join-Path $proj 'runs_archive\caseA') -Directory)[0].FullName + '\runner.json')).Hash)
"  files of the new attempt: " + ((Get-ChildItem -LiteralPath (Join-Path $proj 'runs\caseA') | ForEach-Object Name) -join ', ')
"  attempt.json: " + ((Get-Content -LiteralPath (Join-Path $proj 'runs\caseA\attempt.json') -Raw) -replace '\s+', ' ')

"=== e. solve failure (template prints partial SIG and META,phase,done after a caught exception), then retry"
Show 'caseB solve fails' (Run 'caseB' 'solvefail')
"  old resume test (runner.json + stdout + any SIG) would skip it as done: " + ((Test-Path (Join-Path $proj 'runs\caseB\runner.json')) -and (Select-String -Path (Join-Path $proj 'runs\caseB\stdout.txt') -Pattern '^SIG' -Quiet))
Show 'caseB retried (no -Rerun needed)' (Run 'caseB' 'ok')

"=== f. time cap during the solve, g. time cap while SIG lines are being printed"
Show 'caseC slow, cap 0.03 min' (Run 'caseC' 'slow' @('-MaxMinutes', '0.03'))
Show 'caseD partial SIG, cap 0.05 min' (Run 'caseD' 'partial' @('-MaxMinutes', '0.05'))
"  caseD stdout has SIG lines: " + (Select-String -Path (Join-Path $proj 'runs\caseD\stdout.txt') -Pattern '^SIG' -Quiet) + "; new status: " + (Get-RunStatus (Join-Path $proj 'runs\caseD')).status

"=== h. a second runner on a live case"
$bgArgs = "-NoProfile -ExecutionPolicy Bypass -File `"$rc`" -Case caseE -Cfg method=stub -Root `"$proj`" -SelfTest slow"
$bg = Start-Process -FilePath powershell.exe -ArgumentList $bgArgs -PassThru -NoNewWindow -RedirectStandardOutput (Join-Path $sb 'bg_out.txt') -RedirectStandardError (Join-Path $sb 'bg_err.txt')
Start-Sleep -Seconds 4
"  status while the first runner is alive: " + (Get-RunStatus (Join-Path $proj 'runs\caseE')).status + " (" + (Get-RunStatus (Join-Path $proj 'runs\caseE')).reason + ")"
$before = ((Get-ChildItem -LiteralPath (Join-Path $proj 'runs\caseE') | ForEach-Object Name) -join ', ')
Show 'caseE second runner' (Run 'caseE' 'ok')
"  files before / after the refused call: $before  /  " + ((Get-ChildItem -LiteralPath (Join-Path $proj 'runs\caseE') | ForEach-Object Name) -join ', ')
try { [IO.Directory]::Move((Join-Path $proj 'runs\caseE'), (Join-Path $sb 'should_not_exist')); "  direct rename of the live folder: SUCCEEDED (unexpected)" } catch { "  direct rename of the live folder fails as a whole: " + ($_.Exception.InnerException.Message -replace '\s+', ' ') }
$bg.WaitForExit()
"  first runner finished: " + ((Get-Content -LiteralPath (Join-Path $sb 'bg_out.txt') -Raw) -replace '\s+', ' ')

"=== i. compile failure leaves a runner.json"
Show 'caseF compile fails' (Run 'caseF' 'compilefail')
"  " + ((Get-Content -LiteralPath (Join-Path $proj 'runs\caseF\runner.json') -Raw) -replace '\s+', ' ')

"=== j. deferred markers and a sweep-style resume loop"
New-Item -ItemType Directory -Force -Path (Join-Path $proj 'runs\caseG'), (Join-Path $proj 'runs\caseH') | Out-Null
'{ "reason": "estimated 2.5 h, rerun alone with -MaxMinutes 240" }' | Set-Content (Join-Path $proj 'runs\caseG\deferred.json')
'{ "case": "caseH", "killed": "deferred: old style placeholder", "note": "hand written" }' | Set-Content (Join-Path $proj 'runs\caseH\runner.json')
$count = @{}; $notDone = 0
foreach ($c in 'caseA', 'caseB', 'caseC', 'caseD', 'caseF', 'caseG', 'caseH', 'caseNew') {
  $st = Get-RunStatus (Resolve-RunDir $proj $c)
  $act = switch ($st.status) {
    'completed' { 'skip' } 'running' { 'skip' } 'deferred' { 'skip' } 'timeout' { 'skip unless -RetryKilled' } 'memory_limit' { 'skip unless -RetryKilled' }
    default { 'run' }
  }
  if ($st.status -ne 'completed') { $notDone++ }
  $count[$st.status] = 1 + [int]$count[$st.status]
  "  {0,-8} {1,-12} -> {2,-24} {3}" -f $c, $st.status, $act, $st.reason
}
"  sweep summary: " + (($count.Keys | Sort-Object | ForEach-Object { "$_=$($count[$_])" }) -join ', ') + "; sweep exit code would be " + [int]($notDone -gt 0)
"  folders now: " + (Tree)

if ($RealRuns) {
  "=== k. Get-RunStatus over the real runs folder (read-only)"
  $c2 = @{}; $rows = @()
  foreach ($d in Get-ChildItem -LiteralPath $RealRuns -Directory) {
    $s = Get-RunStatus $d.FullName
    $c2[$s.status] = 1 + [int]$c2[$s.status]
    $rows += '{0},{1},"{2}"' -f $d.Name, $s.status, ($s.reason -replace '"', "'")
    if ($s.status -ne 'completed') { "  {0,-22} {1,-11} {2}" -f $d.Name, $s.status, $s.reason }
  }
  "  " + (($c2.Keys | Sort-Object | ForEach-Object { "$_=$($c2[$_])" }) -join ', ')
  $rows | Set-Content -LiteralPath (Join-Path $here 'real_runs_status_ps.csv') -Encoding utf8
}
