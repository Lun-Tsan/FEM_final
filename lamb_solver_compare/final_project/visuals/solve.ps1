param([ValidateSet('Notched','Pristine','Both','Plate3D')]$Plate='Both')
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$bin='C:\Program Files\COMSOL\COMSOL64\Multiphysics\bin\win64'
$tmpl=[IO.File]::ReadAllText((Join-Path $root '..\..\src\LambPlate2D.java.tmpl'))
$start=$tmpl.IndexOf('    if (outdir.length() > 0)')
$end=$tmpl.IndexOf('    p("META,phase,done");')
if($start -lt 0 -or $end -lt $start){throw 'Unexpected base template'}
$code=$tmpl.Substring(0,$start)+[IO.File]::ReadAllText("$root\field.java.inc")+$tmpl.Substring($end)
if($Plate -eq 'Plate3D'){
  $tmpl=[IO.File]::ReadAllText((Join-Path $root '..\..\src\LambPlate3D.java.tmpl'))
  $start=$tmpl.IndexOf('    if (outdir.length() > 0')
  $end=$tmpl.IndexOf('    p("META,phase,done");')
  if($start -lt 0 -or $end -lt $start){throw 'Unexpected 3D template'}
  $code=$tmpl.Substring(0,$start)+[IO.File]::ReadAllText("$root\top.java.inc")+$tmpl.Substring($end)
}
foreach($name in @('Notched','Pristine','Plate3D')) {
  if($Plate -eq 'Both' -and $name -eq 'Plate3D'){continue}
  if($Plate -ne 'Both' -and $Plate -ne $name){continue}
  $notch=if($name -eq 'Notched'){1}else{0}
  $dir=Join-Path $root $name
  if(Test-Path -LiteralPath $dir){throw "Refusing to overwrite existing $dir"}
  New-Item -ItemType Directory -Path $dir | Out-Null
  $cfg="method=imp_direct;h=250e-6;dt=62.5e-9;tend=100e-6;dtout=250e-9;notch=$notch;store=all;outdir="+$dir.Replace('\','\\')
  $shape='VIEW,shape,401,18009'
  if($name -eq 'Plate3D'){
    $cfg="method=imp_direct;h=1000e-6;dt=250e-9;tend=50e-6;dtout=250e-9;notch=0;store=all;outdir="+$dir.Replace('\','\\')
    $shape='VIEW,shape,201,8601'
  }
  $cls="Lamb$name"
  $s=$code.Replace('@@CLASS@@',$cls).Replace('@@CFG@@',$cfg).Replace('@@NAME@@',$name)
  [IO.File]::WriteAllText("$dir\$cls.java",$s,(New-Object Text.UTF8Encoding($false)))
  & "$bin\comsolcompile.exe" "$dir\$cls.java" 1> "$dir\compile.txt" 2> "$dir\compile.err"
  if($LASTEXITCODE -ne 0 -or !(Test-Path "$dir\$cls.class")){Get-Content "$dir\compile*";throw 'Compile failed'}
  $a='-inputfile "{0}\{1}.class" -batchlog "{0}\batch.log" -np 14 -nosave' -f $dir,$cls
  $p=Start-Process -FilePath "$bin\comsolbatch.exe" -ArgumentList $a -WorkingDirectory $dir -PassThru -WindowStyle Hidden -RedirectStandardOutput "$dir\out.txt" -RedirectStandardError "$dir\err.txt"
  $null=$p.Handle
  $p.WaitForExit()
  $meta=Get-Content "$dir\out.txt" | Where-Object {$_ -match '^(VIEW,|WARN,|META,phase|META,solve_s)'}
  Write-Output $meta
  if($p.ExitCode -ne 0 -or 'META,phase,done' -notin $meta -or 'VIEW,saved,1' -notin $meta -or $shape -notin $meta){throw "Verify $dir"}
}
