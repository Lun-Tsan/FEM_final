<#
  Overnight queue:
    1. 2D pristine sweep (accuracy set for experiments 1-3, plus optional 7)
    2. thread scaling (experiment 4)
    3. 3D pristine sweep (experiment 5, optional 6 at the end)
    4. summary with the three references: 2D pristine, 2D notched, 3D pristine
  Every sweep is resumable, so this script can simply be started again after an interruption.

    powershell -NoProfile -ExecutionPolicy Bypass -File overnight.ps1
#>
$root = $PSScriptRoot
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'sweep_2d_pristine.ps1')
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'sweep_threads.ps1')
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root 'sweep_3d.ps1')
python -I (Join-Path $root 'collect.py') --ref p_dg4_h250 --ref dg4_h250 --ref d3_dg4_h1000 | Out-Null
python -I (Join-Path $root 'analyze.py') | Out-Null
Write-Output "$(Get-Date -Format s)  overnight queue done; summary in results\summary.csv"
