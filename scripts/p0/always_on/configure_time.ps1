param([switch]$Apply)

$ErrorActionPreference = 'Stop'

$Config = 'w32tm /config /manualpeerlist:"time.windows.com pool.ntp.org" /syncfromflags:manual /reliable:no /update'

if (-not $Apply) {
    Write-Output 'DRY RUN - no W32Time change was applied.'
    Write-Output $Config
    Write-Output 'Start-Service W32Time'
    Write-Output 'w32tm /resync'
    Write-Output 'w32tm /query /status'
    Write-Output 'Re-run with -Apply to configure and resync W32Time.'
    exit 0
}

# The drift gate stays fail-closed until w32tm status proves synchronization; no bypass is added here.
& w32tm /config /manualpeerlist:"time.windows.com pool.ntp.org" /syncfromflags:manual /reliable:no /update
if ($LASTEXITCODE -ne 0) { throw "w32tm /config failed with exit code $LASTEXITCODE" }

Start-Service W32Time

& w32tm /resync
if ($LASTEXITCODE -ne 0) { throw "w32tm /resync failed with exit code $LASTEXITCODE" }

& w32tm /query /status
