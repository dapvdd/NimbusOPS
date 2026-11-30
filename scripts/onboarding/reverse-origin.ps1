[CmdletBinding()]
param(
  [ValidateSet('status','start','stop')][string]$Action = 'status',
  [Parameter(Mandatory=$true)][string]$Alias,
  [ValidateRange(1,65535)][int]$RemotePort = 28443,
  [ValidateRange(1,65535)][int]$LocalPort = 28443,
  [string]$CaBundle = ''
)

# One reusable, loopback-only reverse forward: from the target to a controller
# listener. It creates no public listener and performs no enrollment.
$script:SshExe = 'C:\Windows\System32\OpenSSH\ssh.exe'
$script:Config = Join-Path $env:USERPROFILE '.ssh\config'
$script:KnownHosts = Join-Path $env:USERPROFILE '.ssh\known_hosts'
$script:LogDir = Join-Path $env:TEMP 'nimbusops-reverse-origin'
if (-not (Test-Path -LiteralPath $script:Config)) { throw "SSH config not found: $($script:Config)" }
if (-not (Test-Path -LiteralPath $script:KnownHosts)) { throw "known_hosts not found: $($script:KnownHosts)" }
if ($Alias -notmatch '^[A-Za-z0-9_.-]+$') { throw 'Invalid SSH alias' }
if ($CaBundle -and $CaBundle -notmatch '^/[A-Za-z0-9_./-]+$') { throw 'Invalid target CA bundle path' }

# -F is needed to resolve the alias, so reject aliases that already declare
# forwardings. This keeps this helper loopback-only without using
# ClearAllForwardings=yes, which would also clear our command-line -R.
$resolved = & $script:SshExe -F $script:Config -G $Alias 2>$null
if ($LASTEXITCODE -ne 0) { throw "Could not resolve SSH alias '$Alias'." }
$configuredForwards = @($resolved | Where-Object { $_ -match '^(localforward|dynamicforward|remoteforward)\s' })
if ($configuredForwards.Count) {
  throw "SSH alias '$Alias' declares forwardings; use a clean alias for this helper."
}

$script:Common = @(
  '-F', $script:Config, '-N', '-T',
  '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none',
  '-o', 'StrictHostKeyChecking=yes', '-o', "UserKnownHostsFile=$($script:KnownHosts)",
  '-o', 'GlobalKnownHostsFile=/dev/null', '-o', 'PasswordAuthentication=no',
  '-o', 'KbdInteractiveAuthentication=no', '-o', 'ForwardAgent=no',
  '-o', 'GatewayPorts=no', '-o', 'ExitOnForwardFailure=yes',
  '-o', 'ServerAliveInterval=10', '-o', 'ServerAliveCountMax=3'
)

function ConvertTo-WinArg {
  param([string]$Value)
  if ($Value -notmatch '[\s"]') { return $Value }
  $escaped = [regex]::Replace($Value, '(\\*)"', '$1$1\"')
  $escaped = [regex]::Replace($escaped, '(\\*)$', '$1$1')
  return '"' + $escaped + '"'
}
function Join-WinArgs {
  param([string[]]$Values)
  (@($Values | ForEach-Object { ConvertTo-WinArg $_ })) -join ' '
}
$script:Forward = @('-R', "127.0.0.1:${RemotePort}:127.0.0.1:${LocalPort}")
$script:Expected = @($script:Common) + @($script:Forward) + @($Alias)

function Get-Args {
  param($Process)
  @([regex]::Matches($Process.CommandLine, '"[^"]*"|\S+') | ForEach-Object { $_.Value.Trim('"') })
}
function Find-Tunnel {
  @(Get-CimInstance Win32_Process -Filter "Name='ssh.exe'" -ErrorAction Stop | Where-Object {
    $_.ExecutablePath -ceq $script:SshExe -and $_.CommandLine -and
    (@(Get-Args $_).Count -eq @($script:Expected).Count + 1) -and
    -not [bool](Compare-Object -ReferenceObject @($script:Expected) -DifferenceObject @((Get-Args $_)[1..(@($script:Expected).Count)]) -SyncWindow 0)
  })
}
function Test-Health {
  $out = Join-Path ([IO.Path]::GetTempPath()) "nimbusops-origin-$([guid]::NewGuid().ToString('N')).out"
  $err = Join-Path ([IO.Path]::GetTempPath()) "nimbusops-origin-$([guid]::NewGuid().ToString('N')).err"
  $probe = $null
  try {
    $probeArgs = @($script:Common | Where-Object { $_ -ne '-N' }) + @('-o', 'ConnectTimeout=5', $Alias)
    $cacert = if ($CaBundle) { " --cacert '$CaBundle'" } else { '' }
    $remote = "ss -H -ltn 'sport = :$RemotePort' | grep -q '127.0.0.1:$RemotePort' && curl --fail --silent --show-error$cacert --connect-timeout 3 --max-time 5 https://127.0.0.1:$RemotePort/api/v1/health"
    $probeArgs += $remote
    $probe = Start-Process -FilePath $script:SshExe -ArgumentList (Join-WinArgs $probeArgs) -WindowStyle Hidden -RedirectStandardOutput $out -RedirectStandardError $err -PassThru
    $null = $probe.Handle
    if (-not $probe.WaitForExit(12000)) { $probe.Kill(); return $false }
    if ($probe.ExitCode -ne 0) { return $false }
    return ((Get-Content $out -Raw | ConvertFrom-Json).status -eq 'ok')
  } catch { return $false }
  finally { Remove-Item $out,$err -Force -ErrorAction SilentlyContinue; if ($probe) { $probe.Dispose() } }
}

$mutex = New-Object Threading.Mutex($false, "Local\NimbusOpsReverseOrigin-$Alias-$RemotePort")
$locked = $false
try {
  try { $locked = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
  if (-not $locked) { throw 'Another reverse-origin command is active.' }
  $found = @(Find-Tunnel)
  switch ($Action) {
    'status' {
      Write-Output "ALIAS=$Alias REMOTE=127.0.0.1:$RemotePort LOCAL=127.0.0.1:$LocalPort PROCESSES=$($found.Count) HEALTHY=$(Test-Health)"
    }
    'start' {
      if ($found.Count -gt 1) { throw 'Duplicate tunnel processes found; no process started.' }
      if ($found.Count -eq 1) {
        if (Test-Health) { Write-Output "ALREADY_HEALTHY pid=$($found[0].ProcessId)"; return }
        throw 'Existing tunnel is not healthy; inspect status before starting another.'
      }
      New-Item -ItemType Directory -Force -Path $script:LogDir | Out-Null
      $tag = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfffZ') + '-' + [guid]::NewGuid().ToString('N')
      $out = Join-Path $script:LogDir "reverse-$tag.out.log"
      $err = Join-Path $script:LogDir "reverse-$tag.err.log"
      $proc = Start-Process -FilePath $script:SshExe -ArgumentList (Join-WinArgs $script:Expected) -WindowStyle Hidden -RedirectStandardOutput $out -RedirectStandardError $err -PassThru
      try {
        $deadline = [DateTime]::UtcNow.AddSeconds(30)
        do {
          $proc.Refresh()
          if ($proc.HasExited) { throw "SSH exited ($($proc.ExitCode)); forwarding was not admitted. Inspect $err" }
          if ((@(Find-Tunnel).Count -eq 1) -and (Test-Health)) {
            Write-Output "HEALTHY pid=$($proc.Id) out=$out err=$err"; return
          }
          Start-Sleep -Milliseconds 500
        } while ([DateTime]::UtcNow -lt $deadline)
        throw "Readiness timed out; newly launched process will be stopped. Inspect $err"
      } catch {
        if (-not $proc.HasExited) { $proc.Kill() }
        throw
      } finally { $proc.Dispose() }
    }
    'stop' {
      foreach ($p in $found) {
        $current = Get-CimInstance Win32_Process -Filter "ProcessId=$($p.ProcessId)" -ErrorAction Stop
        if (-not $current -or $current.CreationDate -ne $p.CreationDate) { throw 'Process identity changed; left untouched.' }
        Stop-Process -Id $current.ProcessId -ErrorAction Stop
        Write-Output "STOPPED pid=$($current.ProcessId)"
      }
    }
  }
} finally { if ($locked) { $mutex.ReleaseMutex() }; $mutex.Dispose() }
