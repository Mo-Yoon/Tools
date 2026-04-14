$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$pyExe = "$root\\.runtime\\python\\python.exe"
if (!(Test-Path $pyExe)) {
  throw "Python runtime not found. Run setup.ps1 first."
}

$hostAddr = "127.0.0.1"
$port = "8787"
$env:UI_HOST = $hostAddr
$env:UI_PORT = $port

Start-Process "http://$hostAddr`:$port"
& $pyExe "$root\\ui_server.py"

