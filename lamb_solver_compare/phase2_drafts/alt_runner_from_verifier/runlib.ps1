<#
  runlib.ps1 - PROTOTYPE, staged in the verifier's scratch folder. Not installed in the project.
  Dot-source from run_case.ps1 and the sweep scripts only after the running queue has ended.

  Status of a run folder is DERIVED from the files in it. Nothing here rewrites runner.json.
    absent        no folder
    completed     exit 0, not stopped, solve not failed, META,phase,done is the last stdout line,
                  SIG count = META,rows = round(tend/dtout)+1, last SIG time = tend, no NaN/Infinity
    running       run.lock held by a live process (new runs), or - for folders made by the old
                  run_case.ps1 - no runner.json and a comsolbatch.exe that uses this folder
    failed        non-zero exit, solve_failed, WARN,solve / WARN,eval, non-finite values, compile failure
    timeout       runner.json killed = "time cap ..."
    memory_limit  runner.json killed = "memory cap ..."
    deferred      deferred.json marker (new), or the old hand-written runner.json whose killed text starts with "deferred"
    incomplete    anything else: no runner.json and no live process, stale lock, short or unterminated output
#>
Set-StrictMode -Version 2

function Test-CaseName {
  param([string]$Case)
  if ($Case -cnotmatch '^[A-Za-z0-9][A-Za-z0-9_]{0,79}$') { return $false }      # no dot, slash, space, wildcard, bracket
  if ($Case -match '^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$') { return $false }    # Windows device names
  return $true
}

function Resolve-RunDir {
  # the only place that turns a case name into a path; a direct child of <Root>\runs or an exception
  param([Parameter(Mandatory = $true)][string]$Root, [Parameter(Mandatory = $true)][string]$Case)
  if (-not (Test-CaseName $Case)) { throw "invalid case name '$Case': use letters, digits and underscore only" }
  $runs = [IO.Path]::GetFullPath((Join-Path $Root 'runs'))
  $dir = [IO.Path]::GetFullPath((Join-Path $runs $Case))
  if ([IO.Path]::GetDirectoryName($dir) -ne $runs -or [IO.Path]::GetFileName($dir) -cne $Case) {
    throw "case '$Case' does not resolve to a direct child of $runs"
  }
  return $dir
}

function Get-RunStatus {
  param([Parameter(Mandatory = $true)][string]$RunDir)
  function New-St([string]$s, [string]$why) { return [pscustomobject]@{ status = $s; reason = $why; dir = $RunDir } }
  if (-not (Test-Path -LiteralPath $RunDir -PathType Container)) { return New-St 'absent' '' }
  $rj = Join-Path $RunDir 'runner.json'; $out = Join-Path $RunDir 'stdout.txt'
  $lock = Join-Path $RunDir 'run.lock'; $def = Join-Path $RunDir 'deferred.json'
  if (Test-Path -LiteralPath $def) {
    $why = ''
    try { $why = [string](Get-Content -LiteralPath $def -Raw | ConvertFrom-Json).reason } catch { }
    return New-St 'deferred' $why
  }
  if (Test-Path -LiteralPath $lock) {
    try {
      $l = Get-Content -LiteralPath $lock -Raw | ConvertFrom-Json
      $proc = Get-Process -Id ([int]$l.pid) -ErrorAction SilentlyContinue
      if ($proc -and $proc.StartTime.ToString('s') -eq [string]$l.pid_start) { return New-St 'running' "pid $($l.pid) since $($l.pid_start)" }
    } catch { }
    return New-St 'incomplete' 'stale run.lock: the runner process is gone'
  }
  if (-not (Test-Path -LiteralPath $rj)) {
    $needle = $RunDir.TrimEnd('\') + '\'
    $live = @(Get-CimInstance Win32_Process -Filter "Name='comsolbatch.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine.IndexOf($needle, [StringComparison]::OrdinalIgnoreCase) -ge 0 })
    if ($live.Count) { return New-St 'running' "comsolbatch pid $($live[0].ProcessId) (folder made by the old runner, no lock file)" }
    return New-St 'incomplete' 'no runner.json and no live process'
  }
  try { $j = Get-Content -LiteralPath $rj -Raw | ConvertFrom-Json } catch { return New-St 'incomplete' 'runner.json is not valid JSON' }
  $props = @($j.PSObject.Properties.Name)
  $killed = ''
  if ($props -contains 'killed') { $killed = [string]$j.killed }
  if ($killed -like 'deferred*') { return New-St 'deferred' $killed }
  if ($killed -like 'time cap*') { return New-St 'timeout' $killed }
  if ($killed -like 'memory cap*') { return New-St 'memory_limit' $killed }
  if ($killed) { return New-St 'failed' "stopped: $killed" }
  if ($props -contains 'failure') { return New-St 'failed' ([string]$j.failure) }
  if (-not ($props -contains 'exit') -or $null -eq $j.exit -or [int]$j.exit -ne 0) { return New-St 'failed' "exit code $($j.exit)" }
  if (-not (Test-Path -LiteralPath $out)) { return New-St 'incomplete' 'no stdout.txt' }
  $meta = @{}; $nsig = 0; $lastSig = ''; $last = ''; $bad = $false; $warn = ''
  foreach ($line in [IO.File]::ReadLines($out)) {
    if (-not $line) { continue }
    $last = $line
    if ($line.StartsWith('SIG,')) {
      $nsig++; $lastSig = $line
      if ($line.IndexOf('NaN') -ge 0 -or $line.IndexOf('Infinity') -ge 0 -or $line.Split(',').Count -ne 6) { $bad = $true }
    } elseif ($line.StartsWith('META,')) {
      $p = $line.Split(',', 3)
      if ($p.Count -eq 3) { $meta[$p[1]] = $p[2] }
    } elseif ($line.StartsWith('WARN,solve') -or $line.StartsWith('WARN,eval')) { $warn = $line }
  }
  if ($meta.ContainsKey('solve_failed')) { return New-St 'failed' 'META,solve_failed' }
  if ($warn) { return New-St 'failed' $warn.Substring(0, [Math]::Min(80, $warn.Length)) }
  if ($bad) { return New-St 'failed' 'malformed or non-finite SIG line' }
  if ($last -ne 'META,phase,done') { return New-St 'incomplete' "stdout ends with '$($last.Substring(0, [Math]::Min(40, $last.Length)))'" }
  $inv = [Globalization.CultureInfo]::InvariantCulture
  if (-not ($meta.ContainsKey('tend') -and $meta.ContainsKey('dtout') -and $meta.ContainsKey('rows'))) { return New-St 'incomplete' 'tend, dtout or rows missing in META' }
  $tend = [double]::Parse($meta['tend'], $inv); $dtout = [double]::Parse($meta['dtout'], $inv)
  $want = [int][Math]::Round($tend / $dtout) + 1
  if ($nsig -ne $want -or [int]$meta['rows'] -ne $want) { return New-St 'incomplete' "$nsig SIG lines, META rows $($meta['rows']), expected $want" }
  $tl = [double]::Parse($lastSig.Split(',')[1], $inv)
  if ([Math]::Abs($tl - $tend) -gt 1e-13) { return New-St 'incomplete' "last sample at $tl, tend $tend" }
  return New-St 'completed' "$nsig samples to $tend s"
}

function Get-AttemptCount {
  param([string]$Root, [string]$Case)
  $arch = Join-Path $Root "runs_archive\$Case"
  if (-not (Test-Path -LiteralPath $arch)) { return 0 }
  return @(Get-ChildItem -LiteralPath $arch -Directory).Count
}

function Move-RunToArchive {
  # keeps an old attempt: one rename of the whole folder to <Root>\runs_archive\<case>\aNN_<time>_<status>.
  # A rename fails as a whole while any file in the folder is open, so a live run cannot be half-removed.
  param([Parameter(Mandatory = $true)][string]$Root, [Parameter(Mandatory = $true)][string]$Case, [Parameter(Mandatory = $true)][string]$Status)
  $runDir = Resolve-RunDir $Root $Case
  $arch = Join-Path ([IO.Path]::GetFullPath($Root)) "runs_archive\$Case"
  New-Item -ItemType Directory -Force -Path $arch | Out-Null
  $n = (Get-AttemptCount $Root $Case) + 1
  $dest = Join-Path $arch ('a{0:d2}_{1}_{2}' -f $n, (Get-Date -Format 'yyyyMMdd-HHmmss'), $Status)
  [IO.Directory]::Move($runDir, $dest)
  return $dest
}

function Write-JsonAtomic {
  # write to a temporary name, then rename: a reader never sees a half-written runner.json
  param([string]$Path, $Object)
  $tmp = "$Path.tmp"
  [IO.File]::WriteAllText($tmp, ($Object | ConvertTo-Json -Depth 5), (New-Object Text.UTF8Encoding($false)))
  [IO.File]::Move($tmp, $Path)
}

function Get-FileSha256 {
  param([string]$Path)
  return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.Substring(0, 16)
}
