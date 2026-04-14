param(
  [Parameter(Mandatory = $true)][string]$Url,
  [string]$Out = "weibo_comments.xlsx",
  [string]$OutDir = "",
  [int]$MaxPages = 50,
  [int]$MaxItems = 5000,
  [int]$PageSize = 20,
  [string]$Flow = "0",
  [string]$FetchLevel = "0",
  [string]$IsMix = "0",
  [string]$StartMaxId = "",
  [string]$Id = "",
  [string]$Uid = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$pyExe = "$root\\.runtime\\python\\python.exe"
if (!(Test-Path $pyExe)) {
  throw "Python runtime not found. Run setup.ps1 first."
}

if (-not $env:WEIBO_COOKIE) {
  throw "Missing env WEIBO_COOKIE. Set it to your weibo cookie string."
}

$argsList = @("$root\\weibo_comments.py", "--url", $Url, "--out", $Out, "--max-pages", "$MaxPages", "--max-items", "$MaxItems", "--page-size", "$PageSize", "--flow", "$Flow", "--fetch-level", "$FetchLevel", "--is-mix", "$IsMix", "--start-max-id", "$StartMaxId")
if ($OutDir) { $argsList += @("--out-dir", $OutDir) }
if ($Id) { $argsList += @("--id", $Id) }
if ($Uid) { $argsList += @("--uid", $Uid) }

& $pyExe @argsList
