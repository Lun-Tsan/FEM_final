<#
  Shared helpers of the runner, version 2. Dot-sourced by run_case.ps1, by every sweep script and by
  overnight.ps1. It only defines functions: dot-sourcing it reads and writes nothing.

  State of a run folder (Get-CaseState <runDir>):
    none          the folder does not exist
    running       running.lock names a process that is alive: comsolbatch, or the runner itself while it
                  compiles or writes runner.json. Also a folder without runner.json that a comsolbatch.exe
                  started by the old runner (no lock file) is still using.
    completed     the run ended and its output is complete
    failed        the run ended with an error (or the Java compile failed)
    timeout       stopped at the time cap
    memory_limit  stopped at the memory cap
    deferred      a hand-written placeholder: a case put off on purpose
    incomplete    a folder without a usable runner.json and without a live lock (an interrupted run)

  runner.json of runner version 2 carries the state in its "status" field. Files of the old runner have no
  such field; for them the state is inferred:
    killed starts with "deferred" -> deferred, "memory cap" -> memory_limit, "time cap" -> timeout,
    any other killed text -> failed,
    exit 0 with META,phase,done and without META,solve_failed in stdout.txt -> completed, anything else -> failed.

  What a sweep does with each state (Get-SweepAction):
    none                      run
    completed                 skip, no log line
    running                   skip, log
    deferred                  skip, log "deferred"
    timeout, memory_limit     skip, log; run again only with -RetryStopped
    failed, incomplete        run again (run_case.ps1 moves the old attempt to runs_archive\); with
                              -NoRetryFailed skip and log
  A sweep ends with exit code 0 only if every selected case ended completed, or was skipped as completed
  or deferred. Otherwise 1.
#>

function New-CaseStateInfo {
  param([string]$State, [string]$Detail)
  return [pscustomobject]@{ state = $State; detail = $Detail }
}

function Read-JsonFile {
  # The parsed file, or $null when it is missing, empty or not JSON.
  # ReadAllText honours a byte-order mark (the runner writes UTF-8 with one) and reads UTF-8 otherwise.
  param([string]$Path)
  try {
    $text = [IO.File]::ReadAllText($Path)
    if (-not $text.Trim()) { return $null }
    return ($text | ConvertFrom-Json)
  } catch { return $null }
}

function Get-ProcessStamp {
  # Start time of a process as fixed-format UTC text, '' when it cannot be read.
  # A process id can be reused after the process ends; id plus start time cannot.
  param($Process)
  try {
    return $Process.StartTime.ToUniversalTime().ToString("yyyyMMdd'T'HHmmss.fff'Z'", [Globalization.CultureInfo]::InvariantCulture)
  } catch { return '' }
}

function Test-ProcessAlive {
  # True when a process with this id is alive and (if a stamp is given) started at the recorded time.
  param([int]$ProcId, [string]$Stamp)
  if ($ProcId -le 0) { return $false }
  $proc = Get-Process -Id $ProcId -ErrorAction SilentlyContinue
  if (-not $proc) { return $false }
  try { if ($proc.HasExited) { return $false } } catch { }
  if (-not $Stamp) { return $true }
  $now = Get-ProcessStamp $proc
  if (-not $now) { return $true }      # start time not readable: assume it is the recorded process
  return ($now -eq $Stamp)
}

function Get-LockOwner {
  # Text naming the live process that running.lock points to; '' when the lock is stale or unreadable.
  param([string]$LockPath)
  try {
    $l = Read-JsonFile $LockPath
    if ($null -eq $l) { Start-Sleep -Milliseconds 200; $l = Read-JsonFile $LockPath }   # it may just be being replaced
    if ($null -eq $l) { return '' }
    $names = @($l.PSObject.Properties.Name)
    if (($names -contains 'host') -and $l.host -and ([string]$l.host -ne [string]$env:COMPUTERNAME)) {
      return "running.lock was written on another computer ($($l.host)) and cannot be checked from here"
    }
    if (($names -contains 'comsolbatch_pid') -and $l.comsolbatch_pid -and (Test-ProcessAlive ([int]$l.comsolbatch_pid) ([string]$l.comsolbatch_started_utc))) {
      return "comsolbatch pid $($l.comsolbatch_pid), started $($l.start)"
    }
    if (($names -contains 'runner_pid') -and $l.runner_pid -and (Test-ProcessAlive ([int]$l.runner_pid) ([string]$l.runner_started_utc))) {
      return "runner pid $($l.runner_pid) (phase $($l.phase)), started $($l.start)"
    }
  } catch { }
  return ''
}

function Get-LegacyBatchPid {
  # Runs started by the old runner have no lock file. Look for a comsolbatch.exe whose command line
  # names this run folder; 0 when there is none.
  param([string]$RunDir)
  $needle = $RunDir.TrimEnd('\') + '\'
  try {
    foreach ($q in @(Get-CimInstance Win32_Process -Filter "Name='comsolbatch.exe'" -ErrorAction Stop)) {
      if ($q.CommandLine -and $q.CommandLine.IndexOf($needle, [StringComparison]::OrdinalIgnoreCase) -ge 0) { return [int]$q.ProcessId }
    }
  } catch { }
  return 0
}

function Get-StdoutVerdict {
  # '' when stdout.txt shows a run that reached its end and reported no failure, otherwise the reasons.
  # comsolbatch returns exit code 0 even when the Java class throws, so the exit code alone proves nothing.
  param([string]$StdoutPath)
  if (-not (Test-Path -LiteralPath $StdoutPath -PathType Leaf)) { return 'stdout.txt is missing' }
  $text = ''
  try {
    $fs = New-Object IO.FileStream($StdoutPath, [IO.FileMode]::Open, [IO.FileAccess]::Read, ([IO.FileShare]'ReadWrite, Delete'))
    try { $text = (New-Object IO.StreamReader($fs)).ReadToEnd() } finally { $fs.Dispose() }
  } catch { return "stdout.txt cannot be read: $($_.Exception.Message)" }
  $why = @()
  if ($text -match '(?m)^META,phase,config_error') { $why += 'META,phase,config_error in stdout.txt' }
  if ($text -match '(?m)^META,solve_failed') { $why += 'META,solve_failed in stdout.txt' }
  if ($text -notmatch '(?m)^META,phase,done\s*$') { $why += 'stdout.txt has no META,phase,done' }
  return ($why -join '; ')
}

function Get-CaseStateInfo {
  # State of one run folder plus one line of detail. Reads only; never changes the folder.
  param([Parameter(Mandatory = $true)][string]$RunDir)
  if (-not (Test-Path -LiteralPath $RunDir -PathType Container)) { return (New-CaseStateInfo 'none' '') }
  $lockPath = Join-Path $RunDir 'running.lock'
  $rjPath = Join-Path $RunDir 'runner.json'
  $stale = ''
  if (Test-Path -LiteralPath $lockPath -PathType Leaf) {
    $owner = Get-LockOwner $lockPath
    if ($owner) { return (New-CaseStateInfo 'running' $owner) }
    if (Test-Path -LiteralPath $lockPath -PathType Leaf) { $stale = 'stale running.lock (its processes are gone); ' }
  }
  if (-not (Test-Path -LiteralPath $rjPath -PathType Leaf)) {
    $legacy = Get-LegacyBatchPid $RunDir
    if ($legacy -gt 0) { return (New-CaseStateInfo 'running' "comsolbatch pid $legacy uses this folder (started by the old runner, no running.lock)") }
    return (New-CaseStateInfo 'incomplete' ($stale + 'no runner.json'))
  }
  $j = Read-JsonFile $rjPath
  if ($null -eq $j) { return (New-CaseStateInfo 'incomplete' ($stale + 'runner.json is not readable JSON')) }
  try {
    $names = @($j.PSObject.Properties.Name)
    $status = ''; if ($names -contains 'status') { $status = [string]$j.status }
    $killed = ''; if ($names -contains 'killed') { $killed = [string]$j.killed }
    $reason = ''; if ($names -contains 'stop_reason') { $reason = [string]$j.stop_reason }
    if (-not $reason) { $reason = $killed }
    if (@('completed', 'failed', 'timeout', 'memory_limit', 'deferred') -contains $status) { return (New-CaseStateInfo $status $reason) }
    # runner.json of the old runner: no status field
    if ($killed.StartsWith('deferred', [StringComparison]::Ordinal)) { return (New-CaseStateInfo 'deferred' $killed) }
    if ($killed.StartsWith('memory cap', [StringComparison]::Ordinal)) { return (New-CaseStateInfo 'memory_limit' $killed) }
    if ($killed.StartsWith('time cap', [StringComparison]::Ordinal)) { return (New-CaseStateInfo 'timeout' $killed) }
    if ($killed) { return (New-CaseStateInfo 'failed' "stopped: $killed") }
    if (-not ($names -contains 'exit') -or ($null -eq $j.exit) -or ([string]$j.exit -ne '0')) {
      $shown = 'none recorded'; if (($names -contains 'exit') -and ($null -ne $j.exit)) { $shown = [string]$j.exit }
      return (New-CaseStateInfo 'failed' "exit code $shown (old runner)")
    }
    $verdict = Get-StdoutVerdict (Join-Path $RunDir 'stdout.txt')
    if ($verdict) { return (New-CaseStateInfo 'failed' "exit code 0 but $verdict (old runner)") }
    return (New-CaseStateInfo 'completed' 'old runner: exit 0, META,phase,done, no solve_failed')
  } catch {
    return (New-CaseStateInfo 'incomplete' ($stale + "runner.json could not be interpreted: $($_.Exception.Message)"))
  }
}

function Get-CaseState {
  # none | completed | running | failed | timeout | memory_limit | deferred | incomplete
  param([Parameter(Mandatory = $true)][string]$RunDir)
  return (Get-CaseStateInfo $RunDir).state
}

function Get-SweepAction {
  # 'run' or 'skip' for a case in the given state (the table in the header of this file)
  param([string]$State, [switch]$RetryStopped, [switch]$NoRetryFailed)
  if ($State -eq 'none') { return 'run' }
  if (($State -eq 'timeout') -or ($State -eq 'memory_limit')) { if ($RetryStopped) { return 'run' } else { return 'skip' } }
  if (($State -eq 'failed') -or ($State -eq 'incomplete')) { if ($NoRetryFailed) { return 'skip' } else { return 'run' } }
  return 'skip'      # completed, running, deferred, and anything unknown: leave the folder alone
}

function Select-SweepCases {
  # The cases whose name matches the regular expression -Only (not case sensitive), in the same order.
  param($Cases, [string]$Only)
  if (-not $Only) { return $Cases }
  $re = $null
  try { $re = New-Object Text.RegularExpressions.Regex($Only, [Text.RegularExpressions.RegexOptions]::IgnoreCase) } catch { }
  if ($null -eq $re) { throw "-Only '$Only' is not a valid regular expression" }
  $sel = [ordered]@{}
  foreach ($k in @($Cases.Keys)) { if ($re.IsMatch([string]$k)) { $sel[$k] = $Cases[$k] } }
  return $sel
}

function Invoke-LoggedStep {
  # Run one program to its end and append its standard output and standard error, bytes unchanged,
  # to one log file. Returns exit code (-1 when it could not be started), seconds, log path and error text.
  param(
    [Parameter(Mandatory = $true)][string]$FilePath,
    [string]$Arguments = '',
    [Parameter(Mandatory = $true)][string]$LogPath,
    [string]$Title = ''
  )
  $outTmp = "$LogPath.stdout.tmp"; $errTmp = "$LogPath.stderr.tmp"
  $started = Get-Date
  $sw = [Diagnostics.Stopwatch]::StartNew()
  $code = -1; $problem = ''
  try {
    $spArgs = @{
      FilePath               = $FilePath
      PassThru               = $true
      NoNewWindow            = $true
      RedirectStandardOutput = $outTmp
      RedirectStandardError  = $errTmp
    }
    if ($Arguments) { $spArgs['ArgumentList'] = $Arguments }
    $p = Start-Process @spArgs
    $null = $p.Handle   # keep a handle so ExitCode stays readable after exit
    $p.WaitForExit()
    $code = $p.ExitCode
  } catch { $problem = "could not be started: $($_.Exception.Message)" }
  $sw.Stop()
  $enc = New-Object Text.UTF8Encoding($false)
  $nl = "`r`n"
  try {
    $fs = New-Object IO.FileStream($LogPath, [IO.FileMode]::Append, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    try {
      $head = "===== {0}  {1}{2}command: {3} {4}{2}----- standard output -----{2}" -f $started.ToString('s'), $Title, $nl, $FilePath, $Arguments
      $b = $enc.GetBytes($head); $fs.Write($b, 0, $b.Length)
      if (Test-Path -LiteralPath $outTmp) { $b = [IO.File]::ReadAllBytes($outTmp); $fs.Write($b, 0, $b.Length) }
      $b = $enc.GetBytes("$nl----- standard error -----$nl"); $fs.Write($b, 0, $b.Length)
      if (Test-Path -LiteralPath $errTmp) { $b = [IO.File]::ReadAllBytes($errTmp); $fs.Write($b, 0, $b.Length) }
      $tail = "{0}----- exit code {1}, {2:0.0} s{3}{0}{0}" -f $nl, $code, $sw.Elapsed.TotalSeconds, $(if ($problem) { ", $problem" } else { '' })
      $b = $enc.GetBytes($tail); $fs.Write($b, 0, $b.Length)
    } finally { $fs.Dispose() }
    Remove-Item -LiteralPath $outTmp, $errTmp -Force -ErrorAction SilentlyContinue
  } catch { if (-not $problem) { $problem = "log could not be written: $($_.Exception.Message)" } }
  return [pscustomobject]@{ exit = $code; seconds = [Math]::Round($sw.Elapsed.TotalSeconds, 1); log = $LogPath; problem = $problem }
}

function Add-SweepLog {
  # One line to the sweep log. A log that cannot be written (open in another program) must not stop the sweep.
  param([string]$Path, [string]$Line)
  try { Add-Content -LiteralPath $Path -Value $Line -Encoding UTF8 -ErrorAction Stop } catch { }
}

function Invoke-Sweep {
  <#
    The loop of every sweep: one case at a time, in the order of $Cases.
      $Cases    ordered dictionary, case name -> cfg string, or case name -> @(cfg string, thread count)
      $RunArgs  further run_case.ps1 parameters for every case, for example @{ Template = 'LambPlate3D'; MaxMinutes = 150 }
      $ExitCode [ref], receives 0 or 1
    One line per case goes to the console and to results_v2\<Name>.log, except for cases skipped because
    they are completed (they are only counted). -Plan lists state and intended action and runs nothing.
  #>
  param(
    [Parameter(Mandatory = $true)][string]$Name,
    [Parameter(Mandatory = $true)][string]$Root,
    [Parameter(Mandatory = $true)]$Cases,
    [hashtable]$RunArgs = @{},
    [string]$Note = '',
    [switch]$RetryStopped,
    [switch]$NoRetryFailed,
    [switch]$Plan,
    [string]$CompileExe = '',
    [string]$BatchExe = '',
    [ref]$ExitCode
  )
  $runCase = Join-Path $Root 'run_case.ps1'
  $names = @($Cases.Keys)
  if ($Plan) {
    foreach ($c in $names) {
      $st = Get-CaseStateInfo (Join-Path $Root "runs\$c")
      $action = Get-SweepAction $st.state -RetryStopped:$RetryStopped -NoRetryFailed:$NoRetryFailed
      Write-Output ("{0,-30} {1,-13} {2,-5} {3}" -f $c, $st.state, $action, $st.detail)
    }
    Write-Output "$($names.Count) cases (plan only, nothing was run)"
    if ($ExitCode) { $ExitCode.Value = 0 }
    return
  }
  $logDir = Join-Path $Root 'results_v2'
  New-Item -ItemType Directory -Force -Path $logDir | Out-Null
  $log = Join-Path $logDir "$Name.log"
  $head = "$(Get-Date -Format s)  $Name start, $($names.Count) cases"
  if ($Note) { $head += ", $Note" }
  Add-SweepLog $log $head
  Write-Output $head
  $tally = [ordered]@{}
  $notOk = 0
  foreach ($c in $names) {
    $result = ''; $detail = ''; $quiet = $false
    try {
      $val = $Cases[$c]
      if ($val -is [array]) { $cfg = [string]$val[0]; $np = [string]$val[1] } else { $cfg = [string]$val; $np = '' }
      $runDir = Join-Path $Root "runs\$c"
      $st = Get-CaseStateInfo $runDir
      $action = Get-SweepAction $st.state -RetryStopped:$RetryStopped -NoRetryFailed:$NoRetryFailed
      if ($action -eq 'skip') {
        $result = "skipped:$($st.state)"
        $detail = $st.detail
        if ($st.state -eq 'completed') { $quiet = $true }
      } else {
        $a = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $runCase, '-Case', $c, '-Cfg', $cfg)
        if ($np) { $a += @('-Np', $np) }
        foreach ($k in $RunArgs.Keys) { $a += @("-$k", [string]$RunArgs[$k]) }
        if ($CompileExe) { $a += @('-CompileExe', $CompileExe) }
        if ($BatchExe) { $a += @('-BatchExe', $BatchExe) }
        $out = & powershell @a 2>&1
        $code = $LASTEXITCODE
        $detail = (@($out | ForEach-Object { "$_".Trim() } | Where-Object { $_ }) -join ' | ')
        $after = (Get-CaseStateInfo $runDir).state
        if ($code -eq 0) { $result = 'completed' }
        elseif ($code -eq 10) { $result = 'failed' }
        elseif ($code -eq 11) { $result = 'timeout' }
        elseif ($code -eq 12) { $result = 'memory_limit' }
        elseif ($code -eq 13) { $result = 'failed' }
        elseif ($code -eq 3) { $result = 'refused:running' }
        elseif ($code -eq 4) { $result = 'refused:completed' }
        elseif ($code -eq 5) { $result = 'refused:in_use' }
        else { $result = "error:exit$code" }
        # the folder on disk is what the next resume will read: it has to agree with the exit code
        if ((@(0, 10, 11, 12, 13) -contains $code) -and ($after -ne $result)) { $result = "error:exit$($code)_but_$after" }
      }
    } catch {
      $result = 'error:sweep'
      $detail = "$($_.Exception.Message)"
    }
    if ($tally.Contains($result)) { $tally[$result] = $tally[$result] + 1 } else { $tally[$result] = 1 }
    if (@('completed', 'skipped:completed', 'skipped:deferred') -notcontains $result) { $notOk++ }
    if (-not $quiet) {
      $line = "{0}  {1,-30} {2,-22} {3}" -f (Get-Date -Format s), $c, $result, $detail
      Add-SweepLog $log $line
      Write-Output $line
    }
  }
  $parts = @(); foreach ($k in $tally.Keys) { $parts += "$k $($tally[$k])" }
  if (-not $parts.Count) { $parts = @('nothing selected') }
  $sweepCode = 0; $verdict = 'every case is completed or deferred'
  if ($notOk -gt 0) { $sweepCode = 1; $verdict = "$notOk of $($names.Count) cases are NOT completed" }
  $end = "{0}  {1} tally: {2} cases: {3}; {4}; exit code {5}" -f (Get-Date -Format s), $Name, $names.Count, ($parts -join ', '), $verdict, $sweepCode
  Add-SweepLog $log $end
  Write-Output $end
  if ($ExitCode) { $ExitCode.Value = $sweepCode }
}
