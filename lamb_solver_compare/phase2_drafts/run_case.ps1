<#
  Build, compile and run one Lamb-plate case in COMSOL batch. Runner version 2.
  Records wall time and the peak memory of the comsolbatch process (polled).

  Example:
    powershell -NoProfile -ExecutionPolicy Bypass -File run_case.ps1 -Case smoke_imp -Cfg "method=imp_direct;h=1e-3;dt=0.25e-6;tend=30e-6"

  Output folder: runs\<Case>\  (java source, class, compile.txt, batch.log, stdout.txt, stderr.txt, runner.json)
  -Template picks src\<Template>.java.tmpl (LambPlate2D or LambPlate3D).
  -Case: 1 to 80 characters out of A-Z a-z 0-9 and underscore.

  Nothing is ever deleted. If runs\<Case> already exists:
    a run is in progress there (running.lock names a live process)     refused, exit code 3
    it holds a completed run                                           refused, exit code 4;
                                                                       -Rerun archives it and runs the case again
    anything else (failed, stopped at a cap, interrupted, placeholder) archived, then the case is run
  "Archived" means the whole folder is moved to runs_archive\<Case>__<yyyyMMdd_HHmmss>\ .

  Exit code:  0 completed | 10 failed | 11 timeout | 12 memory_limit | 13 Java compile failed
              3 and 4 refused (above) | 5 the old folder could not be moved (in use) | 1 bad arguments or runner error
  comsolbatch returns 0 even when the Java class throws. "completed" therefore also needs META,phase,done
  in stdout.txt and neither META,solve_failed nor META,phase,config_error.

  runner.json. All memory values are MiB (1024^2 bytes); the key names keep their old "_mb".
    case, cfg, np, template, start
    wall_s         life of the comsolbatch process: start-up, model build, solve, read-out. Java compile excluded.
    compile_s      seconds spent in comsolcompile
    exit           exit code of comsolbatch (null when it was never started)
    status         completed | failed | timeout | memory_limit;  stop_reason says why in words
    killed         "memory cap N GB" or "time cap N min" when this script stopped the run, otherwise empty
    peak_ws_mb     peak working set of the comsolbatch process. Windows keeps the peak, the poll only reads it.
    peak_paged_mb  peak page-file usage (counter PeakPagedMemorySize64) = peak private commit of that process
    base_ws_mb, base_private_mb
                   working set and private bytes of comsolbatch at the first poll after the line
                   META,phase,solve_start appeared in stdout.txt (base_seen_s seconds after the start);
                   -1 when the line was never seen while the process was alive. Peak minus base is what the
                   solve added on top of COMSOL's own start-up and model build.
    child_names, child_peak_mb   direct child processes (comsolmethodexec) and their largest polled working-set sum
    poll_period_ms_mean, poll_count   measured mean period and number of passes of the polling loop
    cuDSS cases only (cfg contains "cudss"); otherwise -1, empty or "none":
      gpu_base_mb, gpu_peak_mb   nvidia-smi memory.used of the WHOLE first card just before the start, and its highest
                   value polled every 5th pass. Other programs and the CUDA context are inside: an estimate.
      gpu_proc_peak_mb   highest value of the Windows performance counter
                   "GPU Process Memory(pid_<comsolbatch pid>_*)\Dedicated Usage", polled every pass, summed over the
                   adapters of that process; -1 when the process never had such a counter instance
      gpu_measure  per_process_counter | device_wide_nvidia_smi | none: the better measure this run has
      gpu_sampling_period_ms_mean, gpu_samples   measured mean period and count of the samples of that measure
      gpu_devicewide_period_ms_mean              measured mean period of the nvidia-smi samples
      gpu_name, gpu_driver       nvidia-smi --query-gpu=name,driver_version
    template_sha256 (SHA-256 of the template file), runner_version, memory_unit, compile_exe, batch_exe,
    max_mem_gb, max_minutes (the caps this run had), archived_previous (where the older attempt went)

  running.lock (JSON) exists while this script works on the folder: case, comsolbatch_pid, runner_pid, start,
  phase (compile, then run), the start stamps of both processes and the computer name. It is written before
  the compile, rewritten with the comsolbatch pid right after comsolbatch starts, and removed after runner.json
  is written.

  -CompileExe and -BatchExe replace the two COMSOL programs, so that tests can use stub programs.
#>
param(
  [Parameter(Mandatory = $true)][string]$Case,
  [Parameter(Mandatory = $true)][string]$Cfg,
  [string]$Np = "",
  [string]$Template = "LambPlate2D",
  [double]$MaxMemGB = 0,     # stop the run (process tree) if its private memory passes this; 0 = no cap
  [double]$MaxMinutes = 0,   # stop the run if it takes longer than this; 0 = no cap
  [switch]$Rerun,            # a completed run of the same name is archived and the case is run again
  [string]$CompileExe = 'C:\Program Files\COMSOL\COMSOL64\Multiphysics\bin\win64\comsolcompile.exe',
  [string]$BatchExe = 'C:\Program Files\COMSOL\COMSOL64\Multiphysics\bin\win64\comsolbatch.exe'
)
function Get-GpuUsedMb {
  try { return [double]((& nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | Select-Object -First 1).Trim()) }
  catch { return -1 }
}
function Get-GpuProcMb {
  # Sum of "Dedicated Usage" over the GPU Process Memory counter instances of one process, in MiB.
  # -1 when the process has no instance (it holds no GPU memory) or the counters cannot be read.
  # Only instances of this process id are read: other instances can hold nonsense (seen for the desktop window manager).
  param($Category, [int]$ProcId)
  if ($null -eq $Category) { return -1 }
  try {
    $ded = $Category.ReadCategory()['Dedicated Usage']
    if ($null -eq $ded) { return -1 }
    $prefix = "pid_$($ProcId)_"
    $sum = 0L; $found = $false
    foreach ($k in $ded.Keys) {
      if (([string]$k).StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) { $sum += [int64]$ded[$k].RawValue; $found = $true }
    }
    if ($found) { return [double]($sum / 1MB) }
    return -1
  } catch { return -1 }
}
function Get-MeanPeriodMs {
  # mean time between samples from the first and last sample time [ms] and the sample count; -1 below two samples
  param([double]$First, [double]$Last, [int]$Count)
  if ($Count -lt 2) { return -1 }
  return [Math]::Round(($Last - $First) / ($Count - 1), 1)
}
function Write-TextAtomic {
  # Write to a temporary name, then rename: a reader never sees a half-written file.
  # UTF-8 with byte-order mark, as the old runner wrote runner.json.
  param([string]$Path, [string]$Text)
  $enc = New-Object Text.UTF8Encoding($true)
  $tmp = "$Path.tmp"
  foreach ($attempt in 1..5) {
    try {
      [IO.File]::WriteAllText($tmp, $Text, $enc)
      if (Test-Path -LiteralPath $Path) { [IO.File]::Replace($tmp, $Path, [NullString]::Value) } else { [IO.File]::Move($tmp, $Path) }
      return
    } catch { Start-Sleep -Milliseconds 200 }
  }
  [IO.File]::WriteAllText($Path, $Text, $enc)     # last resort, not atomic: the record must not be lost
  Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
}
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot

# ---- checks that change nothing on disk ----
if ($Case -cnotmatch '\A[A-Za-z0-9_]{1,80}\z') { throw "invalid -Case '$Case': use 1 to 80 characters out of A-Z a-z 0-9 and underscore" }
if ($Case -match '\A(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])\z') { throw "invalid -Case '$Case': a reserved Windows device name" }
$runsRoot = [IO.Path]::GetFullPath((Join-Path $root 'runs'))
$runDir = [IO.Path]::GetFullPath((Join-Path $runsRoot $Case))
if (([IO.Path]::GetDirectoryName($runDir) -ne $runsRoot) -or ([IO.Path]::GetFileName($runDir) -cne $Case)) {
  throw "invalid -Case '$Case': $runDir is not a direct child of $runsRoot"
}
# one class per case, settings baked in (COMSOL blocks getenv / file IO from class files)
$cls = 'Lamb_' + ($Case -replace '[^A-Za-z0-9]', '_')
$longest = (Join-Path $runDir "$cls.class.status").Length      # the longest file name COMSOL writes into the run folder
if ($longest -gt 259) { throw "invalid -Case '$Case': file paths in $runDir would be $longest characters long (limit 259); use a shorter name" }
if ($Np -and ($Np -notmatch '\A[0-9]{1,4}\z')) { throw "invalid -Np '$Np': a whole number of threads" }
if ($Template -notmatch '\A[A-Za-z0-9_]{1,80}\z') { throw "invalid -Template '$Template'" }
$tmplPath = Join-Path $root "src\$Template.java.tmpl"
if (-not (Test-Path -LiteralPath $tmplPath -PathType Leaf)) { throw "template not found: $tmplPath" }
$tmplSha = (Get-FileHash -LiteralPath $tmplPath -Algorithm SHA256).Hash.ToLowerInvariant()
$tmpl = [IO.File]::ReadAllText($tmplPath)
$compileCmd = Get-Command -Name $CompileExe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $compileCmd) { throw "compile program not found: $CompileExe" }
$batchCmd = Get-Command -Name $BatchExe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $batchCmd) { throw "batch program not found: $BatchExe" }
$compilePath = $compileCmd.Path
$batchPath = $batchCmd.Path
$common = Join-Path $root 'sweep_common.ps1'
if (-not (Test-Path -LiteralPath $common -PathType Leaf)) { throw "sweep_common.ps1 is missing next to run_case.ps1" }
. $common

# ---- an existing folder of this case: refuse, or move it to the archive. Never delete. ----
$st = Get-CaseStateInfo $runDir
if ($st.state -eq 'running') {
  "{0}: refused, a run is in progress in {1} ({2})" -f $Case, $runDir, $st.detail
  exit 3
}
if (($st.state -eq 'completed') -and (-not $Rerun)) {
  "{0}: refused, {1} holds a completed run; -Rerun archives it and runs the case again" -f $Case, $runDir
  exit 4
}
$archived = ''
if ($st.state -ne 'none') {
  $archRoot = Join-Path $root 'runs_archive'
  New-Item -ItemType Directory -Force -Path $archRoot | Out-Null
  $stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
  $dest = Join-Path $archRoot ($Case + '__' + $stamp)
  $n = 1
  while (Test-Path -LiteralPath $dest) { $n++; $dest = Join-Path $archRoot ('{0}__{1}_{2}' -f $Case, $stamp, $n) }
  $moved = $false; $why = ''
  foreach ($attempt in 1..3) {
    # one rename of the whole folder: it either moves completely or, if any file in it is open, not at all
    try { [IO.Directory]::Move($runDir, $dest); $moved = $true; break }
    catch {
      $why = $_.Exception.Message
      if ($_.Exception.InnerException) { $why = $_.Exception.InnerException.Message }
      Start-Sleep -Milliseconds 400
    }
  }
  if (-not $moved) {
    "{0}: refused, the existing folder {1} ({2}) could not be moved to {3}: {4}" -f $Case, $runDir, $st.state, $dest, $why
    exit 5
  }
  $archived = $dest
  "{0}: archived the previous attempt ({1}) to {2}" -f $Case, $st.state, $dest
}

# ---- fresh folder, lock first ----
New-Item -ItemType Directory -Force -Path $runsRoot | Out-Null
New-Item -ItemType Directory -Path $runDir | Out-Null     # no -Force: the folder must not exist at this point
$lockPath = Join-Path $runDir 'running.lock'
$caseStart = Get-Date
$lock = [ordered]@{
  case                    = $Case
  comsolbatch_pid         = 0
  runner_pid              = $PID
  start                   = $caseStart.ToString('s')
  phase                   = 'compile'
  comsolbatch_started_utc = ''
  runner_started_utc      = (Get-ProcessStamp (Get-Process -Id $PID))
  host                    = $env:COMPUTERNAME
}
Write-TextAtomic $lockPath ($lock | ConvertTo-Json)

$java = $tmpl.Replace('@@CLASS@@', $cls).Replace('@@CFG@@', ($Cfg + ';outdir=' + $runDir.Replace('\', '\\')))
$javaPath = Join-Path $runDir "$cls.java"
[IO.File]::WriteAllText($javaPath, $java, (New-Object Text.UTF8Encoding($false)))

$compileSw = [Diagnostics.Stopwatch]::StartNew()
$compileOut = @()
$ErrorActionPreference = 'Continue'     # a compiler message on standard error must not end this script
try { $compileOut = & $compilePath $javaPath 2>&1 | ForEach-Object { "$_" } }
catch { $compileOut = @("runner: the compile program could not be run: $($_.Exception.Message)") }
$ErrorActionPreference = 'Stop'
$compileSw.Stop()
$compileOut | Out-File (Join-Path $runDir 'compile.txt') -Encoding utf8
$classPath = Join-Path $runDir "$cls.class"
$compiled = Test-Path -LiteralPath $classPath -PathType Leaf

$stdoutPath = Join-Path $runDir 'stdout.txt'
$watchGpu = $Cfg -match 'cudss'
$gpuBase = -1; $gpuPeak = -1; $gpuProcPeak = -1.0; $gpuName = ''; $gpuDriver = ''; $gpuCat = $null
$gpuProcFirst = 0.0; $gpuProcLast = 0.0; $gpuProcCount = 0
$gpuWideFirst = 0.0; $gpuWideLast = 0.0; $gpuWideCount = 0
$peakWS = 0L; $peakPaged = 0L; $childPeak = 0L; $children = @{}; $i = 0; $killed = ''
$baseWs = -1L; $basePriv = -1L; $baseSeen = -1.0
$pollFirst = 0.0; $pollLast = 0.0; $pollCount = 0
$exitCode = $null; $wall = 0.0; $startTime = $caseStart; $launchError = ''

if ($compiled) {
  $argList = "-inputfile `"$classPath`" -nosave -batchlog `"$runDir\batch.log`""
  if ($Np) { $argList += " -np $Np" }
  if ($watchGpu) {
    # one-off queries, before the clock starts
    try {
      $q = (& nvidia-smi --query-gpu=name,driver_version --format=csv,noheader | Select-Object -First 1)
      if ($q) {
        $k = $q.LastIndexOf(',')
        if ($k -gt 0) { $gpuName = $q.Substring(0, $k).Trim(); $gpuDriver = $q.Substring($k + 1).Trim() }
      }
    } catch { }
    try {
      if ([Diagnostics.PerformanceCounterCategory]::Exists('GPU Process Memory')) {
        $gpuCat = New-Object Diagnostics.PerformanceCounterCategory('GPU Process Memory')
        $null = $gpuCat.ReadCategory()     # the first read loads the counter tables (1 to 2 s)
      }
    } catch { $gpuCat = $null }
    $gpuBase = Get-GpuUsedMb; $gpuPeak = $gpuBase
  }
  $startTime = Get-Date
  $sw = [Diagnostics.Stopwatch]::StartNew()
  $spArgs = @{
    FilePath               = $batchPath
    ArgumentList           = $argList
    PassThru               = $true
    NoNewWindow            = $true
    RedirectStandardOutput = $stdoutPath
    RedirectStandardError  = (Join-Path $runDir 'stderr.txt')
  }
  $p = $null
  try { $p = Start-Process @spArgs } catch { $launchError = $_.Exception.Message }
  if ($p) {
    $null = $p.Handle   # keep a handle so ExitCode stays readable after exit
    $lock['comsolbatch_pid'] = $p.Id
    $lock['start'] = $startTime.ToString('s')
    $lock['phase'] = 'run'
    $lock['comsolbatch_started_utc'] = (Get-ProcessStamp $p)
    try { Write-TextAtomic $lockPath ($lock | ConvertTo-Json) } catch { }   # the first lock (runner pid) still guards the folder

    $marker = 'META,phase,solve_start'
    $scanOn = $true; $scanPos = 0L; $scanTail = ''
    while (-not $p.HasExited) {
      $t = $sw.Elapsed.TotalMilliseconds
      if ($pollCount -eq 0) { $pollFirst = $t }
      $pollLast = $t; $pollCount++
      try {
        $p.Refresh()
        if ($p.PeakWorkingSet64 -gt $peakWS) { $peakWS = $p.PeakWorkingSet64 }
        if ($p.PeakPagedMemorySize64 -gt $peakPaged) { $peakPaged = $p.PeakPagedMemorySize64 }
        if ($MaxMemGB -gt 0 -and $p.PrivateMemorySize64 -gt ($MaxMemGB * 1GB)) { $killed = "memory cap $MaxMemGB GB" }
      } catch { }
      if ($MaxMinutes -gt 0 -and $sw.Elapsed.TotalMinutes -gt $MaxMinutes) { $killed = "time cap $MaxMinutes min" }
      if ($killed) {
        & taskkill.exe /PID $p.Id /T /F | Out-Null   # the comsolbatch process this script started, with its helper
        break
      }
      if ($scanOn) {
        # Baseline memory: watch for the solve_start line. Only the bytes that are new since the last pass
        # are read, and the search stops for good once the line is found.
        try {
          $fs = New-Object IO.FileStream($stdoutPath, [IO.FileMode]::Open, [IO.FileAccess]::Read, ([IO.FileShare]'ReadWrite, Delete'))
          try {
            $todo = $fs.Length - $scanPos
            if ($todo -gt 0) {
              if ($todo -gt 262144) { $todo = 262144 }
              $buf = New-Object byte[] ([int]$todo)
              $null = $fs.Seek($scanPos, [IO.SeekOrigin]::Begin)
              $got = $fs.Read($buf, 0, [int]$todo)
              if ($got -gt 0) {
                $scanPos += $got
                $chunk = $scanTail + [Text.Encoding]::ASCII.GetString($buf, 0, $got)
                if ($chunk.Contains($marker)) {
                  $p.Refresh()
                  $ws = $p.WorkingSet64; $priv = $p.PrivateMemorySize64
                  $baseWs = $ws; $basePriv = $priv; $baseSeen = $sw.Elapsed.TotalSeconds
                  $scanOn = $false
                } elseif ($chunk.Length -ge $marker.Length) { $scanTail = $chunk.Substring($chunk.Length - $marker.Length + 1) }
                else { $scanTail = $chunk }
              }
            }
          } finally { $fs.Dispose() }
        } catch { }
      }
      if (($i % 10) -eq 0) {
        # the Java class runs in a child process (comsolmethodexec): record children by name and working set
        $kids = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($p.Id)" -ErrorAction SilentlyContinue
        $sum = 0L
        foreach ($c in $kids) { $children[$c.Name] = 1; $sum += [int64]$c.WorkingSetSize }
        if ($sum -gt $childPeak) { $childPeak = $sum }
      }
      if ($watchGpu) {
        $gp = Get-GpuProcMb $gpuCat $p.Id
        if ($gp -ge 0) {
          $t = $sw.Elapsed.TotalMilliseconds
          if ($gpuProcCount -eq 0) { $gpuProcFirst = $t }
          $gpuProcLast = $t; $gpuProcCount++
          if ($gp -gt $gpuProcPeak) { $gpuProcPeak = $gp }
        }
        if (($i % 5) -eq 0) {
          $g = Get-GpuUsedMb
          if ($g -ge 0) {
            $t = $sw.Elapsed.TotalMilliseconds
            if ($gpuWideCount -eq 0) { $gpuWideFirst = $t }
            $gpuWideLast = $t; $gpuWideCount++
          }
          if ($g -gt $gpuPeak) { $gpuPeak = $g }
        }
      }
      $i++
      Start-Sleep -Milliseconds 200
    }
    $p.WaitForExit()
    $sw.Stop()
    $exitCode = $p.ExitCode
    $wall = $sw.Elapsed.TotalSeconds
  }
}

# ---- what happened ----
$verdict = ''
if (-not $compiled) { $status = 'failed'; $stopReason = 'compile failed' }
elseif ($null -eq $exitCode) { $status = 'failed'; $stopReason = "comsolbatch could not be started: $launchError" }
elseif ($killed -like 'memory cap*') { $status = 'memory_limit'; $stopReason = $killed }
elseif ($killed -like 'time cap*') { $status = 'timeout'; $stopReason = $killed }
else {
  $verdict = Get-StdoutVerdict $stdoutPath
  if ($exitCode -ne 0) {
    $status = 'failed'; $stopReason = "comsolbatch exit code $exitCode"
    if ($verdict) { $stopReason += "; $verdict" }
  }
  elseif ($verdict) { $status = 'failed'; $stopReason = $verdict }
  else { $status = 'completed'; $stopReason = '' }
}
$gpuMeasure = 'none'; $gpuPeriod = -1; $gpuSamples = 0
if ($watchGpu) {
  if ($gpuProcPeak -gt 0) {
    $gpuMeasure = 'per_process_counter'; $gpuSamples = $gpuProcCount
    $gpuPeriod = Get-MeanPeriodMs $gpuProcFirst $gpuProcLast $gpuProcCount
  } elseif ($gpuPeak -ge 0) {
    $gpuMeasure = 'device_wide_nvidia_smi'; $gpuSamples = $gpuWideCount
    $gpuPeriod = Get-MeanPeriodMs $gpuWideFirst $gpuWideLast $gpuWideCount
  }
}
$baseWsMb = -1; $basePrivMb = -1; $baseSeenS = -1
if ($baseWs -ge 0) {
  $baseWsMb = [Math]::Round($baseWs / 1MB, 1); $basePrivMb = [Math]::Round($basePriv / 1MB, 1); $baseSeenS = [Math]::Round($baseSeen, 2)
}
$gpuProcPeakMb = -1
if ($gpuProcPeak -ge 0) { $gpuProcPeakMb = [Math]::Round($gpuProcPeak, 1) }

$info = [ordered]@{
  case          = $Case
  cfg           = $Cfg
  np            = $Np
  start         = $startTime.ToString('s')
  wall_s        = [Math]::Round($wall, 2)
  exit          = $exitCode
  peak_ws_mb    = [Math]::Round($peakWS / 1MB, 1)
  peak_paged_mb = [Math]::Round($peakPaged / 1MB, 1)
  child_names   = ($children.Keys -join ',')
  child_peak_mb = [Math]::Round($childPeak / 1MB, 1)
  template      = $Template
  killed        = $killed
  gpu_base_mb   = $gpuBase
  gpu_peak_mb   = $gpuPeak
  # added by runner version 2
  status                        = $status
  stop_reason                   = $stopReason
  runner_version                = '2'
  memory_unit                   = 'MiB'
  compile_s                     = [Math]::Round($compileSw.Elapsed.TotalSeconds, 2)
  template_sha256               = $tmplSha
  base_ws_mb                    = $baseWsMb
  base_private_mb               = $basePrivMb
  base_seen_s                   = $baseSeenS
  poll_period_ms_mean           = (Get-MeanPeriodMs $pollFirst $pollLast $pollCount)
  poll_count                    = $pollCount
  gpu_measure                   = $gpuMeasure
  gpu_proc_peak_mb              = $gpuProcPeakMb
  gpu_sampling_period_ms_mean   = $gpuPeriod
  gpu_samples                   = $gpuSamples
  gpu_devicewide_period_ms_mean = (Get-MeanPeriodMs $gpuWideFirst $gpuWideLast $gpuWideCount)
  gpu_name                      = $gpuName
  gpu_driver                    = $gpuDriver
  compile_exe                   = $compilePath
  batch_exe                     = $batchPath
  max_mem_gb                    = $MaxMemGB
  max_minutes                   = $MaxMinutes
  archived_previous             = $archived
}
Write-TextAtomic (Join-Path $runDir 'runner.json') ($info | ConvertTo-Json)
Remove-Item -LiteralPath $lockPath -Force -ErrorAction SilentlyContinue
if (Test-Path -LiteralPath $lockPath) { Start-Sleep -Milliseconds 300; Remove-Item -LiteralPath $lockPath -Force -ErrorAction SilentlyContinue }

$exitShown = 'none'
if ($null -ne $exitCode) { $exitShown = "$exitCode" }
$line = "{0}: {1}, exit {2}, wall {3} s, peak working set {4} MiB, peak private {5} MiB" -f $Case, $status, $exitShown, $info.wall_s, $info.peak_ws_mb, $info.peak_paged_mb
if ($stopReason) { $line += " [$stopReason]" }
$line
if (-not $compiled) { exit 13 }
if ($status -eq 'completed') { exit 0 }
if ($status -eq 'timeout') { exit 11 }
if ($status -eq 'memory_limit') { exit 12 }
exit 10
