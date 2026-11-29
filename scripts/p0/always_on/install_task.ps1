param([switch]$Apply)

$ErrorActionPreference = 'Stop'

$SupervisorScript = (Resolve-Path (Join-Path $PSScriptRoot 'supervise.py')).Path
$WatchdogScript = (Resolve-Path (Join-Path $PSScriptRoot 'tunnel_watchdog.py')).Path
$Python = (Get-Command python -ErrorAction Stop).Source
$Account = "$env:USERDOMAIN\$env:USERNAME"

$Principal = New-ScheduledTaskPrincipal -UserId $Account -LogonType S4U -RunLevel Highest
$Settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
# ponytail: --loop must outlive the 5-minute tick limit; zero means no execution time limit.
$SupervisorSettings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero)

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
$SupervisorAction = New-ScheduledTaskAction -Execute $Python -Argument ('"{0}" --loop' -f $SupervisorScript) -WorkingDirectory $RepoRoot
$SupervisorTrigger = New-ScheduledTaskTrigger -AtStartup
$Supervisor = New-ScheduledTask -Action $SupervisorAction -Trigger $SupervisorTrigger -Principal $Principal -Settings $SupervisorSettings

# ponytail: 10-year repetition duration stands in for indefinite; edit the task XML only if a truly open-ended trigger is required.
$WatchdogAction = New-ScheduledTaskAction -Execute $Python -Argument ('"{0}" --tick' -f $WatchdogScript) -WorkingDirectory $RepoRoot
$WatchdogTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 1) -RepetitionDuration (New-TimeSpan -Days 3650)
$Watchdog = New-ScheduledTask -Action $WatchdogAction -Trigger $WatchdogTrigger -Principal $Principal -Settings $Settings

if (-not $Apply) {
    Write-Output 'DRY RUN - no scheduled task was registered.'
    Write-Output 'Task: NimbusOpsAlwaysOnSupervisor'
    $Supervisor | Format-List | Out-String | Write-Output
    Write-Output 'Task: NimbusOpsAlwaysOnWatchdog'
    $Watchdog | Format-List | Out-String | Write-Output
    Write-Output 'Re-run with -Apply to register both tasks.'
    exit 0
}

Register-ScheduledTask -TaskName 'NimbusOpsAlwaysOnSupervisor' -InputObject $Supervisor -Force | Out-Null
Register-ScheduledTask -TaskName 'NimbusOpsAlwaysOnWatchdog' -InputObject $Watchdog -Force | Out-Null
Write-Output 'Registered NimbusOpsAlwaysOnSupervisor and NimbusOpsAlwaysOnWatchdog.'
