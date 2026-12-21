param([string]$Only="")
$ErrorActionPreference="Stop"
$bin="C:\Program Files\COMSOL\COMSOL64\Multiphysics\bin\win64"
$root=$PSScriptRoot
$parent=Split-Path $root
$cases=@(
  'p_cg_h500_dt125','p_direct_h500_dt62p5','p_mf_h500_dt62p5','p_amg_h500_dt62p5',
  'p_cg_h250_dt62p5','p_direct_h125_dt62p5','p_cg_h250_dt31p25',
  'p_amg_h250_dt31p25','p_mf_h250_dt31p25','p_direct_h250_dt15p625','d3_cg_h1000_dt250'
)
if ($Only) { if ($Only -notin $cases) {throw 'Unknown case'}; $cases=@($Only) }
$readback=@'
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
function Invoke-PlateCase([string]$name) {
  if ($name -notmatch '^(p|d3)_(cg|amg|direct|mf)_h(\d+)_dt([\dp]+)$') { throw $name }
  $dim=if($Matches[1] -eq "p"){2}else{3}
  $method=$Matches[2]; $h=$Matches[3]; $dt=$Matches[4].Replace("p",".")
  $end=if($dim -eq 2){100}else{50}
  $cfg="method=imp_$method;h=$($h)e-6;dt=$($dt)e-9;tend=$($end)e-6;notch=0"
  $template="LambPlate$($dim)D"
  $src=Join-Path $parent "src\$template.java.tmpl"
  $sha=(Get-FileHash -LiteralPath $src).Hash
  $dir=Join-Path $root "runs\$name"
  $rj=Join-Path $dir "runner.json"
  if (Test-Path -LiteralPath $rj) {
    $old=Get-Content -LiteralPath $rj -Raw | ConvertFrom-Json
    if($old.status -eq 'completed' -and $old.cfg -eq $cfg -and $old.template_sha256 -eq $sha) { Write-Output "Already completed $name"; return }
  }
  if(Test-Path -LiteralPath $dir) { throw "Existing incomplete or changed case, retain separately first: $dir" }
  New-Item -Path $dir -ItemType Directory | Out-Null
  $cls="FP_$name"
  $s=[IO.File]::ReadAllText($src).Replace('@@CLASS@@',$cls).Replace('@@CFG@@',$cfg)
  $s=$s.Replace('set("matrixformat", "matrixfree")','set("matrixformat", method.equals("imp_cg") ? "sparse" : "matrixfree")')
  $s=$s.Replace('"+none,matrixfree"','(method.equals("imp_cg") ? "+none,sparse" : "+none,matrixfree")')
  $s=$s.Replace('    String runmode =', $readback + [Environment]::NewLine + '    String runmode =')
  if(!$s.Contains('CHECK,linear') -or !$s.Contains('+none,sparse') -or !$s.Contains('? "sparse"')) { throw 'Unexpected template version' }
  $java=Join-Path $dir "$cls.java"
  [IO.File]::WriteAllText($java,$s,(New-Object Text.UTF8Encoding($false)))
  Write-Output "$(Get-Date -Format s) Starting $name"
  $compile=[Diagnostics.Stopwatch]::StartNew()
  & "$bin\comsolcompile.exe" $java 1> "$dir\compile.txt" 2> "$dir\compile.err"
  $compile.Stop()
  if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath "$dir\$cls.class")) {throw "Compile failure: $dir"}
  $argsLine='-inputfile "{0}\{1}.class" -nosave -batchlog "{0}\batch.log" -np 14' -f $dir,$cls
  $start=Get-Date -Format s
  $sw=[Diagnostics.Stopwatch]::StartNew()
  $p=Start-Process -FilePath "$bin\comsolbatch.exe" -ArgumentList $argsLine -WorkingDirectory $dir -PassThru -WindowStyle Hidden -RedirectStandardOutput "$dir\stdout.txt" -RedirectStandardError "$dir\stderr.txt"
  $null=$p.Handle
  $ws=0L; $private=0L; $why=''
  while(!$p.HasExited) {
    $p.Refresh()
    try {
      $ws=[Math]::Max($ws,[long]$p.PeakWorkingSet64)
      $private=[Math]::Max($private,[long]$p.PrivateMemorySize64)
    } catch [System.InvalidOperationException] {break}
    if ($private -gt 24GB -or $sw.Elapsed.TotalMinutes -gt 45) {
      $why='resource limit'
      if(!$p.HasExited){$p.Kill($true)}
      break
    }
    Start-Sleep -Milliseconds 200
  }
  $p.WaitForExit(); $sw.Stop()
  $raw=[IO.File]::ReadAllText("$dir\stdout.txt")
  $rows=([regex]::Matches($raw,'(?m)^SIG,')).Count
  $ok=($p.ExitCode -eq 0 -and !$why -and $raw.Contains("META,phase,done") -and $rows -eq (16*$end+1) -and $raw -notmatch '(?m)^(WARN,|META,solve_failed)')
  $status=if($ok){'completed'}else{'failed'}
  $rec=[ordered]@{case=$name;cfg=$cfg;template=$template;template_sha256=$sha;source_sha256=(Get-FileHash -LiteralPath $java).Hash;np='14';start=$start;compile_s=$compile.Elapsed.TotalSeconds;wall_s=$sw.Elapsed.TotalSeconds;exit=$p.ExitCode;peak_ws_mb=[Math]::Round($ws/1MB,1);sampled_private_mib=[Math]::Round($private/1MB,1);killed=$why;status=$status;rows=$rows}
  $rec | ConvertTo-Json | Set-Content -LiteralPath $rj -Encoding utf8
  Write-Output "$(Get-Date -Format s) $status $name  $rows rows, $($rec.wall_s) s, $($rec.peak_ws_mb) MiB"
  if(!$ok){throw "Check $dir"}
}
$null=New-Item -Path "$root\runs" -ItemType Directory -Force
$lock=[IO.File]::Open("$root\queue.lock",'OpenOrCreate','ReadWrite','None')
try {foreach($name in $cases){Invoke-PlateCase $name}} finally {$lock.Dispose()}
