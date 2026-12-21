# Rerun batch of 2026-12-22 on the 2D pristine plate.
#   - Three interleaved rounds of the 1 % contenders, so they are timed in one session on a quiet machine.
#   - Two plain-CG configurations not run before: h 0.25 mm dt 15.625 ns and h 0.5 mm dt 62.5 ns,
#     each paired with MUMPS on the same mesh and step.
# Adapted from final_project/run.ps1 (Codex): the same template patch for imp_cg, the same read-back
# checks before study.run(), the same timing and memory sampling and the same validity test.
# Changes: dG cases, an _rN repeat suffix that collect.py understands, a fixed interleaved order,
# this folder's own runs/, Windows PowerShell 5.1, and a CPU-load snapshot before each run.
# A case that already completed with the same cfg and template is skipped; any other existing
# folder stops the batch and is never deleted.
param([switch]$DryRun)
$ErrorActionPreference = "Stop"
$bin = "C:\Program Files\COMSOL\COMSOL64\Multiphysics\bin\win64"
$root = $PSScriptRoot
$parent = Split-Path $root

$A = 'p_cg_h250_dt31p25'; $B = 'p_direct_h250_dt31p25'; $C = 'p_dg4_h2000'
$D = 'p_cg_h250_dt15p625'; $E = 'p_direct_h250_dt15p625'; $F = 'p_cg_h500_dt62p5'; $G = 'p_direct_h500_dt62p5'
$rounds = @(
  @($A, $B, $C, $D, $E, $F, $G),
  @($G, $F, $E, $D, $C, $B, $A),
  @($D, $E, $F, $G, $A, $B, $C)
)
# Configurations run in earlier sessions take _r2.._r4 here; the two new ones start without a suffix.
$isNew = @{}; $isNew[$D] = $true; $isNew[$F] = $true
$cases = @()
for ($i = 0; $i -lt $rounds.Count; $i++) {
  foreach ($base in $rounds[$i]) {
    if ($isNew[$base]) { $suffix = if ($i -eq 0) { '' } else { "_r$($i + 1)" } } else { $suffix = "_r$($i + 2)" }
    $cases += [pscustomobject]@{ name = $base + $suffix; round = $i + 1 }
  }
}

$readback = @'
    SolverFeature solverNode = m.sol(sol).feature("t1");
    String chosen = solverNode.feature("fc1").getString("linsolver");
    String fmt = solverNode.feature("aDef").getString("matrixformat");
    p("CHECK,linear,"+chosen+","+solverNode.feature(chosen).getString("linsolver")+","+fmt);
    if (!method.equals("imp_direct")) {
      SolverFeature it = solverNode.feature("i1");
      if (!chosen.equals("i1") || !"cg".equals(it.getString("linsolver"))) throw new RuntimeException("wrong solver");
      for (String tag: it.feature().tags()) {
        boolean on = it.feature(tag).isActive();
        p("CHECK,child,"+tag+","+on);
        if (on && !method.equals("imp_amg")) throw new RuntimeException("active preconditioner "+tag);
      }
      for (String key: new String[]{"maxlinit","linsolver","rhob","tol","rtol","itrestart","prefuntype","errorchk"}) {
        try {p("CHECK,param,"+key+","+it.getString(key));} catch(Exception ignored) {}
      }
      if (method.equals("imp_amg")) {
        if (!it.feature("mg1").isActive() || !"amg".equals(it.feature("mg1").getString("prefun"))) throw new RuntimeException("AMG not active");
      } else if (!fmt.equals(method.equals("imp_cg") ? "sparse" : "matrixfree")) throw new RuntimeException("wrong format");
    } else if (!chosen.equals("dDef") || !"mumps".equals(solverNode.feature(chosen).getString("linsolver"))) throw new RuntimeException("wrong direct solver");
'@

function Get-CaseCfg([string]$name) {
  if (-not ($name -match '^p_(cg|direct|dg4)_h(\d+)(?:_dt([\dp]+))?(?:_r\d+)?$')) { throw "Unexpected case name $name" }
  $method = $Matches[1]; $h = $Matches[2]; $dtTag = $Matches[3]
  if ($method -eq 'dg4') {
    if ($dtTag) { throw "A dG case takes no dt: $name" }
    return "method=exp_dg;order=4;h=$($h)e-6;tend=100e-6;notch=0"
  }
  if (-not $dtTag) { throw "An implicit case needs dt: $name" }
  return "method=imp_$method;h=$($h)e-6;dt=$($dtTag.Replace('p', '.'))e-9;tend=100e-6;notch=0"
}

function Get-CpuPct {
  $sum = 0.0
  for ($k = 0; $k -lt 3; $k++) {
    $sum += [double](Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'").PercentProcessorTime
    Start-Sleep -Milliseconds 700
  }
  return [Math]::Round($sum / 3, 1)
}

function Invoke-PlateCase([string]$name, [int]$round) {
  $cfg = Get-CaseCfg $name
  $end = 100
  $template = "LambPlate2D"
  $src = Join-Path $parent "src\$template.java.tmpl"
  $sha = (Get-FileHash -LiteralPath $src).Hash
  $dir = Join-Path $root "runs\$name"
  $rj = Join-Path $dir "runner.json"
  if (Test-Path -LiteralPath $rj) {
    $old = Get-Content -LiteralPath $rj -Raw | ConvertFrom-Json
    if ($old.status -eq 'completed' -and $old.cfg -eq $cfg -and $old.template_sha256 -eq $sha) { Write-Output "Already completed $name"; return }
  }
  if (Test-Path -LiteralPath $dir) { throw "Existing incomplete or changed case, retain separately first: $dir" }
  New-Item -Path $dir -ItemType Directory | Out-Null
  $cls = "S1222_$name"
  $s = [IO.File]::ReadAllText($src).Replace('@@CLASS@@', $cls).Replace('@@CFG@@', $cfg)
  $s = $s.Replace('set("matrixformat", "matrixfree")', 'set("matrixformat", method.equals("imp_cg") ? "sparse" : "matrixfree")')
  $s = $s.Replace('"+none,matrixfree"', '(method.equals("imp_cg") ? "+none,sparse" : "+none,matrixfree")')
  $nl = [Environment]::NewLine
  $s = $s.Replace('    String runmode =', '    if (implicit) {' + $nl + $readback + '    }' + $nl + '    String runmode =')
  if (!$s.Contains('CHECK,linear') -or !$s.Contains('+none,sparse') -or !$s.Contains('? "sparse"') -or !$s.Contains('if (implicit) {')) { throw 'Unexpected template version' }
  $java = Join-Path $dir "$cls.java"
  [IO.File]::WriteAllText($java, $s, (New-Object Text.UTF8Encoding($false)))
  $otherComsol = @(Get-Process | Where-Object { $_.ProcessName -match 'comsol' }).Count
  $cpu = Get-CpuPct
  Write-Output "$(Get-Date -Format s) round $round start $name (cpu $cpu %, other COMSOL processes $otherComsol)"
  $compile = [Diagnostics.Stopwatch]::StartNew()
  & "$bin\comsolcompile.exe" $java 1> "$dir\compile.txt" 2> "$dir\compile.err"
  $compile.Stop()
  if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath "$dir\$cls.class")) { throw "Compile failure: $dir" }
  $argsLine = '-inputfile "{0}\{1}.class" -nosave -batchlog "{0}\batch.log" -np 14' -f $dir, $cls
  $start = Get-Date -Format s
  $sw = [Diagnostics.Stopwatch]::StartNew()
  $p = Start-Process -FilePath "$bin\comsolbatch.exe" -ArgumentList $argsLine -WorkingDirectory $dir -PassThru -WindowStyle Hidden -RedirectStandardOutput "$dir\stdout.txt" -RedirectStandardError "$dir\stderr.txt"
  $null = $p.Handle
  $ws = 0L; $private = 0L; $why = ''
  while (!$p.HasExited) {
    $p.Refresh()
    try {
      $ws = [Math]::Max($ws, [long]$p.PeakWorkingSet64)
      $private = [Math]::Max($private, [long]$p.PrivateMemorySize64)
    } catch [System.InvalidOperationException] { break }
    if ($private -gt 24GB -or $sw.Elapsed.TotalMinutes -gt 45) {
      $why = 'resource limit'
      if (!$p.HasExited) { & taskkill.exe /T /F /PID $p.Id | Out-Null }
      break
    }
    Start-Sleep -Milliseconds 200
  }
  $p.WaitForExit(); $sw.Stop()
  $raw = [IO.File]::ReadAllText("$dir\stdout.txt")
  $rows = ([regex]::Matches($raw, '(?m)^SIG,')).Count
  $ok = ($p.ExitCode -eq 0 -and !$why -and $raw.Contains("META,phase,done") -and $rows -eq (16 * $end + 1) -and $raw -notmatch '(?m)^(WARN,|META,solve_failed)')
  $status = if ($ok) { 'completed' } else { 'failed' }
  $solve = ''
  $mm = [regex]::Match($raw, '(?m)^META,solve_s,([0-9.eE+-]+)')
  if ($mm.Success) { $solve = $mm.Groups[1].Value }
  $rec = [ordered]@{
    case = $name; cfg = $cfg; template = $template; template_sha256 = $sha; source_sha256 = (Get-FileHash -LiteralPath $java).Hash
    np = '14'; session = '2026-12-22'; round = $round; pre_cpu_pct = $cpu; other_comsol_before = $otherComsol
    start = $start; compile_s = $compile.Elapsed.TotalSeconds; wall_s = $sw.Elapsed.TotalSeconds; exit = $p.ExitCode
    peak_ws_mb = [Math]::Round($ws / 1MB, 1); sampled_private_mib = [Math]::Round($private / 1MB, 1); killed = $why; status = $status; rows = $rows
  }
  [IO.File]::WriteAllText($rj, ($rec | ConvertTo-Json), (New-Object Text.UTF8Encoding($false)))
  Write-Output "$(Get-Date -Format s) $status $name  solve $solve s, wall $([Math]::Round($rec.wall_s, 1)) s, $($rec.peak_ws_mb) MiB"
  if (!$ok) { throw "Check $dir" }
}

if ($DryRun) {
  foreach ($c in $cases) { "{0}  {1,-28} {2}" -f $c.round, $c.name, (Get-CaseCfg $c.name) }
  return
}
if (@(Get-Process | Where-Object { $_.ProcessName -match 'comsol' }).Count -gt 0) { throw "COMSOL is already running; not starting the batch" }
$null = New-Item -Path "$root\runs" -ItemType Directory -Force
$lock = [IO.File]::Open("$root\queue.lock", 'OpenOrCreate', 'ReadWrite', 'None')
try {
  foreach ($c in $cases) { Invoke-PlateCase $c.name $c.round; Start-Sleep -Seconds 5 }
  Write-Output "$(Get-Date -Format s) batch done"
} finally { $lock.Dispose() }
