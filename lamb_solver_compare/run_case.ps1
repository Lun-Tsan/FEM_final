<#
  Build, compile and run one Lamb-plate case in COMSOL batch.
  Records wall time and the peak memory of the comsolbatch process (polled).

  Example:
    powershell -NoProfile -ExecutionPolicy Bypass -File run_case.ps1 -Case smoke_imp -Cfg "method=imp_direct;h=1e-3;dt=0.25e-6;tend=30e-6"

  Output folder: runs\<Case>\  (java source, class, batch.log, stdout.txt, runner.json)
  -Template picks src\<Template>.java.tmpl (LambPlate2D or LambPlate3D).
  For cuDSS cases the card's total used memory is polled with nvidia-smi once a second;
  gpu_peak_mb - gpu_base_mb is the GPU memory the solve added.
#>
param(
  [Parameter(Mandatory = $true)][string]$Case,
  [Parameter(Mandatory = $true)][string]$Cfg,
  [string]$Np = "",
  [string]$Template = "LambPlate2D",
  [double]$MaxMemGB = 0,     # stop the run (process tree) if its private memory passes this; 0 = no cap
  [double]$MaxMinutes = 0    # stop the run if it takes longer than this; 0 = no cap
)
function Get-GpuUsedMb {
  try { return [double]((& nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | Select-Object -First 1).Trim()) }
  catch { return -1 }
}
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$bin = 'C:\Program Files\COMSOL\COMSOL64\Multiphysics\bin\win64'
$runDir = Join-Path $root "runs\$Case"
if (Test-Path $runDir) { Remove-Item -Recurse -Force $runDir }
New-Item -ItemType Directory -Force -Path $runDir | Out-Null

# one class per case, settings baked in (COMSOL blocks getenv / file IO from class files)
$cls = 'Lamb_' + ($Case -replace '[^A-Za-z0-9]', '_')
$tmpl = [IO.File]::ReadAllText((Join-Path $root "src\$Template.java.tmpl"))
$java = $tmpl.Replace('@@CLASS@@', $cls).Replace('@@CFG@@', ($Cfg + ';outdir=' + $runDir.Replace('\', '\\')))
$javaPath = Join-Path $runDir "$cls.java"
[IO.File]::WriteAllText($javaPath, $java, (New-Object Text.UTF8Encoding($false)))

$compileOut = & "$bin\comsolcompile.exe" $javaPath 2>&1
$compileOut | Out-File (Join-Path $runDir 'compile.txt') -Encoding utf8
$classPath = Join-Path $runDir "$cls.class"
if (-not (Test-Path $classPath)) { throw "compile failed, see $runDir\compile.txt" }

$argList = "-inputfile `"$classPath`" -nosave -batchlog `"$runDir\batch.log`""
if ($Np) { $argList += " -np $Np" }
$watchGpu = $Cfg -match 'cudss'
$gpuBase = -1; $gpuPeak = -1
if ($watchGpu) { $gpuBase = Get-GpuUsedMb; $gpuPeak = $gpuBase }
$startTime = Get-Date
$sw = [Diagnostics.Stopwatch]::StartNew()
$spArgs = @{
  FilePath               = "$bin\comsolbatch.exe"
  ArgumentList           = $argList
  PassThru               = $true
  NoNewWindow            = $true
  RedirectStandardOutput = (Join-Path $runDir 'stdout.txt')
  RedirectStandardError  = (Join-Path $runDir 'stderr.txt')
}
$p = Start-Process @spArgs
$null = $p.Handle   # keep a handle so ExitCode stays readable after exit
$peakWS = 0L; $peakPaged = 0L; $childPeak = 0L; $children = @{}; $i = 0; $killed = ''
while (-not $p.HasExited) {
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
  if (($i % 10) -eq 0) {
    # COMSOL normally runs in-process; record any child process just in case
    $kids = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($p.Id)" -ErrorAction SilentlyContinue
    $sum = 0L
    foreach ($c in $kids) { $children[$c.Name] = 1; $sum += [int64]$c.WorkingSetSize }
    if ($sum -gt $childPeak) { $childPeak = $sum }
  }
  if ($watchGpu -and (($i % 5) -eq 0)) {
    $g = Get-GpuUsedMb
    if ($g -gt $gpuPeak) { $gpuPeak = $g }
  }
  $i++
  Start-Sleep -Milliseconds 200
}
$p.WaitForExit()
$sw.Stop()

$info = [ordered]@{
  case          = $Case
  cfg           = $Cfg
  np            = $Np
  start         = $startTime.ToString('s')
  wall_s        = [Math]::Round($sw.Elapsed.TotalSeconds, 2)
  exit          = $p.ExitCode
  peak_ws_mb    = [Math]::Round($peakWS / 1MB, 1)
  peak_paged_mb = [Math]::Round($peakPaged / 1MB, 1)
  child_names   = ($children.Keys -join ',')
  child_peak_mb = [Math]::Round($childPeak / 1MB, 1)
  template      = $Template
  killed        = $killed
  gpu_base_mb   = $gpuBase
  gpu_peak_mb   = $gpuPeak
}
$info | ConvertTo-Json | Out-File (Join-Path $runDir 'runner.json') -Encoding utf8
"{0}: exit {1}, wall {2} s, peak working set {3} MB, peak private {4} MB" -f $Case, $info.exit, $info.wall_s, $info.peak_ws_mb, $info.peak_paged_mb
