$ErrorActionPreference = "Stop"

function Download-File {
  param(
    [Parameter(Mandatory = $true)][string]$Url,
    [Parameter(Mandatory = $true)][string]$OutFile
  )
  Write-Host "Downloading $Url -> $OutFile"
  Invoke-WebRequest -Uri $Url -OutFile $OutFile -UseBasicParsing
}

function Ensure-Dir {
  param([Parameter(Mandatory = $true)][string]$Path)
  if (!(Test-Path $Path)) { New-Item -ItemType Directory -Path $Path | Out-Null }
}

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

Ensure-Dir "$root\\.runtime"
Ensure-Dir "$root\\.runtime\\python"

$pyExe = "$root\\.runtime\\python\\python.exe"
if (!(Test-Path $pyExe)) {
  $zip = "$root\\.runtime\\python-embed.zip"
  if (Test-Path $zip) { Remove-Item -Force $zip }

  # Use a stable, archived version to avoid breaking changes.
  $pyUrl = "https://www.python.org/ftp/python/3.12.3/python-3.12.3-embed-amd64.zip"
  Download-File -Url $pyUrl -OutFile $zip

  Write-Host "Extracting python embed..."
  Expand-Archive -Path $zip -DestinationPath "$root\\.runtime\\python" -Force
  Remove-Item -Force $zip

  # Enable site-packages by editing the _pth file
  $pth = Get-ChildItem "$root\\.runtime\\python" -Filter "*._pth" | Select-Object -First 1
  if ($null -eq $pth) { throw "Cannot find python _pth file in embed distribution." }
  $lines = Get-Content $pth.FullName
  $newLines = @()
  foreach ($l in $lines) {
    if ($l -match "^#import site") { $newLines += "import site"; continue }
    $newLines += $l
  }
  Set-Content -Path $pth.FullName -Value $newLines -Encoding ASCII

  # Bootstrap pip
  $getPip = "$root\\.runtime\\get-pip.py"
  Download-File -Url "https://bootstrap.pypa.io/get-pip.py" -OutFile $getPip
  & $pyExe $getPip --no-warn-script-location
  Remove-Item -Force $getPip
}

Write-Host "Installing requirements..."
& $pyExe -m pip install -r "$root\\requirements.txt"

Write-Host "Done."
Write-Host "Python: $pyExe"
Write-Host "Next: set WEIBO_COOKIE env and run run_weibo.ps1"

