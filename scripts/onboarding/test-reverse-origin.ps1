$ErrorActionPreference = 'Stop'

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$repo = Split-Path -Parent (Split-Path -Parent $here)
$reversePath = Join-Path $here 'reverse-origin.ps1'
$profilePath = Join-Path $here 'add-ssh-profile.ps1'

function Assert-Match {
  param([string]$Text, [string]$Pattern, [string]$Label, [switch]$Negate)
  $found = $Text -match $Pattern
  if ($Negate) { $found = -not $found }
  if (-not $found) { throw "FAIL: $Label" }
}

foreach ($path in @($reversePath, $profilePath)) {
  $tokens = $null
  $errors = $null
  [void][System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errors)
  if ($errors.Count) { throw "FAIL: parse errors in $path : $($errors[0])" }
}

$reverse = Get-Content -LiteralPath $reversePath -Raw
Assert-Match $reverse "GatewayPorts=no" 'reverse origin disables gateway ports'
Assert-Match $reverse "localforward\|dynamicforward\|remoteforward" 'reverse origin rejects config-declared forwardings'
Assert-Match $reverse "function ConvertTo-WinArg" 'reverse origin has Windows argument quoting helper'
Assert-Match $reverse "function Join-WinArgs" 'reverse origin joins quoted arguments'
Assert-Match $reverse "Join-WinArgs" 'reverse origin uses quoted arguments for Start-Process'
Assert-Match $reverse '\$args\s*=' 'reverse origin no longer shadows the automatic $args variable' -Negate
# Proven with `ssh -G`: ClearAllForwardings=yes also clears a command-line -R.
Assert-Match $reverse "'ClearAllForwardings=yes'" 'reverse origin keeps its command-line reverse forward' -Negate

$profile = Get-Content -LiteralPath $profilePath -Raw
Assert-Match $profile '-AsHashtable' 'profile helper stays compatible with Windows PowerShell 5.1' -Negate

Write-Output 'PASS: reverse-origin and add-ssh-profile static checks'
