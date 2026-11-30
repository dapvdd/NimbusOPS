[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)][string]$ProfilesFile,
  [Parameter(Mandatory=$true)][string]$Id,
  [Parameter(Mandatory=$true)][string]$IdentityFile,
  [Parameter(Mandatory=$true)][string]$KnownHosts,
  [string]$CaBundle = ''
)

# Adds one operator-owned SSH profile to the controller profile file. It stores
# only absolute path references, never key material, and refuses to overwrite
# an existing profile with different content.
if ($Id -notmatch '^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$') { throw 'Invalid profile id' }
foreach ($pair in @(@($IdentityFile,'IdentityFile'), @($KnownHosts,'KnownHosts'))) {
  if (-not (Test-Path -LiteralPath $pair[0])) { throw "$($pair[1]) not found" }
  if ((Get-Item -LiteralPath $pair[0]).LinkType) { throw "$($pair[1]) must not be a symlink" }
}
if ($CaBundle -and -not (Test-Path -LiteralPath $CaBundle)) { throw 'CaBundle not found' }

$dir = Split-Path -Parent $ProfilesFile
if (-not (Test-Path -LiteralPath $dir)) { throw 'Profiles directory not found' }
$data = @{}
if (Test-Path -LiteralPath $ProfilesFile) {
  $existing = Get-Content -LiteralPath $ProfilesFile -Raw | ConvertFrom-Json -ErrorAction Stop
  foreach ($profile in $existing.PSObject.Properties) {
    $data[$profile.Name] = @{}
    foreach ($field in $profile.Value.PSObject.Properties) {
      $data[$profile.Name][$field.Name] = $field.Value
    }
  }
}
if ($data.ContainsKey($Id)) {
  $current = $data[$Id]
  $same = $current.identity_file -ceq $IdentityFile -and $current.known_hosts -ceq $KnownHosts
  if ($CaBundle) { $same = $same -and $current.ca_bundle -ceq $CaBundle }
  else { $same = $same -and -not $current.ContainsKey('ca_bundle') }
  if ($same) { Write-Output "ALREADY_PRESENT $Id"; return }
  throw "Profile $Id already exists with different content; no change made"
}

$entry = @{identity_file = $IdentityFile; known_hosts = $KnownHosts}
if ($CaBundle) { $entry['ca_bundle'] = $CaBundle }
$data[$Id] = $entry
$temp = Join-Path $dir ('.profiles-' + [guid]::NewGuid().ToString('N'))
try {
  $json = $data | ConvertTo-Json -Depth 5
  [IO.File]::WriteAllText($temp, $json + "`n", (New-Object Text.UTF8Encoding($false)))
  Move-Item -LiteralPath $temp -Destination $ProfilesFile -Force
} finally { Remove-Item -LiteralPath $temp -Force -ErrorAction SilentlyContinue }
Write-Output "ADDED $Id identity_file=$IdentityFile known_hosts=$KnownHosts"
