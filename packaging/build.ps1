# Build WeekCard.exe (launcher) and Uninstall.exe (uninstaller)
# Uses the C# compiler shipped with Windows - no toolchain needed.
# Run: powershell -ExecutionPolicy Bypass -File packaging\build.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$out = Join-Path $root "dist"
New-Item -ItemType Directory -Force -Path $out | Out-Null

$csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $csc)) {
    $csc = Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe"
}
if (-not (Test-Path $csc)) { throw "csc.exe not found (.NET Framework 4.x required)" }

& $csc /nologo /target:winexe /optimize+ /platform:anycpu `
      "/out:$out\WeekCard.exe" `
      /reference:System.Windows.Forms.dll `
      (Join-Path $PSScriptRoot "Launcher.cs")
if ($LASTEXITCODE -ne 0) { throw "build WeekCard.exe failed" }

& $csc /nologo /target:winexe /optimize+ /platform:anycpu `
      "/out:$out\Uninstall.exe" `
      /reference:System.Windows.Forms.dll `
      /reference:System.Management.dll `
      (Join-Path $PSScriptRoot "Uninstall.cs")
if ($LASTEXITCODE -ne 0) { throw "build Uninstall.exe failed" }

Get-ChildItem $out | Select-Object Name, Length | Format-Table -AutoSize
Write-Host "done: $out"
