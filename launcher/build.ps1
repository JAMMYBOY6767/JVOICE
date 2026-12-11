# Builds Jarvis.exe into the jammyvoice folder with the C# compiler that comes with Windows.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$icon = Join-Path $root 'assets\jarvis-app.ico'
if (-not (Test-Path $icon)) {
    & (Join-Path $root '.venv\Scripts\python.exe') -c "from jammyvoice.ui.shortcuts import HUB_ICON; from jammyvoice.ui.icon import write_ico; write_ico(HUB_ICON, accent='#4FD8FF')"
}
& $csc /nologo /target:winexe /optimize+ "/win32icon:$icon" "/out:$(Join-Path $root 'Jarvis.exe')" `
    /reference:System.Windows.Forms.dll (Join-Path $PSScriptRoot 'Jarvis.cs')
if ($LASTEXITCODE -ne 0) { throw "build failed" }
"built $(Join-Path $root 'Jarvis.exe')"
