<#
  run_case_v2.ps1 - PROTOTYPE of a safe run_case.ps1, staged in the verifier's scratch folder.
  Install only after the running queue has ended (the queue starts run_case.ps1 afresh for every case).

  Differences from run_case.ps1 of 2026-12-19 23:36:
    - the case name is validated and resolved to a direct child of runs\ (no '.', '..', wildcards, brackets)
    - nothing is ever deleted: an existing attempt is renamed into runs_archive\<case>\aNN_<time>_<status>\
    - a completed result is replaced only with -Rerun; a running case is always refused
    - run.lock marks the folder while the runner is alive; attempt.json records what was run
    - runner.json is written once, atomically, also when the compile step fails
    - the process exit code tells the caller what happened:
        0 completed | 2 bad name | 3 running, refused | 4 completed, refused | 10 failed | 11 timeout | 12 memory_limit | 13 incomplete
  -SelfTest replaces comsolcompile/comsolbatch by a stub that prints the same stdout protocol (for sandbox tests only).
#>
param(
  [Parameter(Mandatory = $true)][string]$Case,
  [Parameter(Mandatory = $true)][string]$Cfg,
  [string]$Np = "",
  [string]$Template = "LambPlate2D",
  [double]$MaxMemGB = 0,
  [double]$MaxMinutes = 0,
  [switch]$Rerun,
  [string]$Root = $PSScriptRoot,
  [ValidateSet('', 'ok', 'solvefail', 'slow', 'partial', 'compilefail')][string]$SelfTest = ''
)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'runlib.ps1')
$root = [IO.Path]::GetFullPath($Root)
$bin = 'C:\Program Files\COMSOL\COMSOL64\Multiphysics\bin\win64'

try { $runDir = Resolve-RunDir $root $Case } catch { Write-Output ("{0}: refused, {1}" -f $Case, $_.Exception.Message); exit 2 }
$st = Get-RunStatus $runDir
$archived = ''
switch ($st.status) {
  'absent' { }
  'running' { Write-Output ("{0}: refused, a run is in progress ({1})" -f $Case, $st.reason); exit 3 }
  'completed' {
    if (-not $Rerun) { Write-Output ("{0}: refused, a completed result exists; -Rerun archives it and runs again" -f $Case); exit 4 }
    $archived = Move-RunToArchive $root $Case $st.status
  }
  default { $archived = Move-RunToArchive $root $Case $st.status }      # failed, timeout, memory_limit, deferred, incomplete
}
$attempt = (Get-AttemptCount $root $Case) + 1
New-Item -ItemType Directory -Path $runDir | Out-Null                    # no -Force: the folder must not exist at this point
$me = Get-Process -Id $PID
Write-JsonAtomic (Join-Path $runDir 'run.lock') ([ordered]@{ pid = $PID; pid_start = $me.StartTime.ToString('s'); host = $env:COMPUTERNAME; case = $Case })
$tmplPath = Join-Path $root "src\$Template.java.tmpl"
$about = [ordered]@{
  case = $Case; attempt = $attempt; cfg = $Cfg; np = $Np; template = $Template
  template_sha256 = $(if (Test-Path -LiteralPath $tmplPath) { Get-FileSha256 $tmplPath } else { '' })
  run_case_sha256 = (Get-FileSha256 $PSCommandPath); runlib_sha256 = (Get-FileSha256 (Join-Path $PSScriptRoot 'runlib.ps1'))
  max_mem_gb = $MaxMemGB; max_minutes = $MaxMinutes; created = (Get-Date).ToString('s'); previous_attempt = $archived
}
Write-JsonAtomic (Join-Path $runDir 'attempt.json') $about

$killed = ''; $failure = ''; $exitCode = $null; $peakWS = 0L; $peakPaged = 0L
$startTime = Get-Date; $sw = [Diagnostics.Stopwatch]::StartNew()
try {
  $cls = 'Lamb_' + $Case
  if ($SelfTest) {
    # stub: same stdout protocol as the Java templates, no COMSOL
    $body = @{
      ok          = "'META,tend,1.000000000e-06','META,dtout,6.250000000e-08','META,phase,solve_start','META,solve_s,0.5','META,rows,17','HDR,t,R1vy,R1vx,R2vy,R2vx'; 0..16 | ForEach-Object { 'SIG,{0},1.0e-03,2.0e-03,3.0e-03,4.0e-03' -f (`$_ * 6.25e-8).ToString('0.000000000e+00', [Globalization.CultureInfo]::InvariantCulture) }; 'META,phase,done'"
      solvefail   = "'META,tend,1.000000000e-06','META,dtout,6.250000000e-08','META,phase,solve_start','META,solve_failed,1','WARN,solve,stub','META,solve_s,0.2','META,rows,5','HDR,t,R1vy,R1vx,R2vy,R2vx'; 0..4 | ForEach-Object { 'SIG,{0},1.0e-03,2.0e-03,3.0e-03,4.0e-03' -f (`$_ * 6.25e-8).ToString('0.000000000e+00', [Globalization.CultureInfo]::InvariantCulture) }; 'META,phase,done'"
      slow        = "'META,tend,1.000000000e-06','META,dtout,6.250000000e-08','META,phase,solve_start'; Start-Sleep -Seconds 25; 'META,phase,done'"
      partial     = "'META,tend,1.000000000e-06','META,dtout,6.250000000e-08','META,phase,solve_start','META,solve_s,0.5','META,rows,17','HDR,t,R1vy,R1vx,R2vy,R2vx','SIG,0.000000000e+00,0,0,0,0','SIG,6.250000000e-08,1,1,1,1'; [Console]::Out.Flush(); Start-Sleep -Seconds 25"
    }
    if ($SelfTest -eq 'compilefail') { $failure = 'compile failed (stub)' }
    else {
      $exe = 'powershell.exe'; $argList = '-NoProfile -Command "' + $body[$SelfTest] + '"'
    }
  } else {
    $tmpl = [IO.File]::ReadAllText($tmplPath)
    $java = $tmpl.Replace('@@CLASS@@', $cls).Replace('@@CFG@@', ($Cfg + ';outdir=' + $runDir.Replace('\', '\\')))
    $javaPath = Join-Path $runDir "$cls.java"
    [IO.File]::WriteAllText($javaPath, $java, (New-Object Text.UTF8Encoding($false)))
    $compileOut = & "$bin\comsolcompile.exe" $javaPath 2>&1
    $compileOut | Out-File (Join-Path $runDir 'compile.txt') -Encoding utf8
    $classPath = Join-Path $runDir "$cls.class"
    if (-not (Test-Path -LiteralPath $classPath)) { $failure = 'compile failed, see compile.txt' }
    $exe = "$bin\comsolbatch.exe"
    $argList = "-inputfile `"$classPath`" -nosave -batchlog `"$runDir\batch.log`""
    if ($Np) { $argList += " -np $Np" }
  }
  if (-not $failure) {
    $startTime = Get-Date; $sw.Restart()
    $spArgs = @{ FilePath = $exe; ArgumentList = $argList; PassThru = $true; NoNewWindow = $true
      RedirectStandardOutput = (Join-Path $runDir 'stdout.txt'); RedirectStandardError = (Join-Path $runDir 'stderr.txt') }
    $p = Start-Process @spArgs
    $null = $p.Handle
    while (-not $p.HasExited) {
      try {
        $p.Refresh()
        if ($p.PeakWorkingSet64 -gt $peakWS) { $peakWS = $p.PeakWorkingSet64 }
        if ($p.PeakPagedMemorySize64 -gt $peakPaged) { $peakPaged = $p.PeakPagedMemorySize64 }
        if ($MaxMemGB -gt 0 -and $p.PrivateMemorySize64 -gt ($MaxMemGB * 1GB)) { $killed = "memory cap $MaxMemGB GB" }
      } catch { }
      if ($MaxMinutes -gt 0 -and $sw.Elapsed.TotalMinutes -gt $MaxMinutes) { $killed = "time cap $MaxMinutes min" }
      if ($killed) { & taskkill.exe /PID $p.Id /T /F | Out-Null; break }   # only the process this script started
      Start-Sleep -Milliseconds 200
    }
    $p.WaitForExit(); $sw.Stop()
    $exitCode = $p.ExitCode
  }
} catch {
  $failure = "runner error: $($_.Exception.Message)"
} finally {
  $info = [ordered]@{
    case = $Case; cfg = $Cfg; np = $Np; start = $startTime.ToString('s'); wall_s = [Math]::Round($sw.Elapsed.TotalSeconds, 2)
    exit = $exitCode; peak_ws_mb = [Math]::Round($peakWS / 1MB, 1); peak_paged_mb = [Math]::Round($peakPaged / 1MB, 1)
    template = $Template; killed = $killed; attempt = $attempt
  }
  if ($failure) { $info['failure'] = $failure }
  Write-JsonAtomic (Join-Path $runDir 'runner.json') $info
  Remove-Item -LiteralPath (Join-Path $runDir 'run.lock') -Force -ErrorAction SilentlyContinue
}
$final = Get-RunStatus $runDir
"{0}: {1} ({2}), attempt {3}, exit {4}, wall {5} s" -f $Case, $final.status, $final.reason, $attempt, $info.exit, $info.wall_s
$codes = @{ completed = 0; failed = 10; timeout = 11; memory_limit = 12; incomplete = 13 }
if ($codes.ContainsKey($final.status)) { exit $codes[$final.status] } else { exit 13 }
