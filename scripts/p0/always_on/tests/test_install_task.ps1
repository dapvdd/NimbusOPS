function Assert($condition, $message) { if (-not $condition) { throw $message } }
$tokens=$null; $errors=$null
[void][System.Management.Automation.Language.Parser]::ParseFile((Join-Path $PSScriptRoot '..\install_task.ps1'),[ref]$tokens,[ref]$errors)
if ($errors.Count) { throw ($errors | Out-String) }
$text = Get-Content (Join-Path $PSScriptRoot '..\install_task.ps1') -Raw
Assert ($text -match 'AtStartup') 'Startup trigger missing'
Assert ($text -match 'RepetitionInterval.*1') 'One-minute watchdog repetition missing'
Assert ($text -match 'S4U') 'Run whether logged on or not requires S4U, not a stored password'
Assert ($text -match '-Apply') 'Applying must be explicit'
Assert ($text -notmatch 'DavidLab-Monitoring-Tunnel') 'Unrelated scheduled task must not be touched'
Assert ($text -match 'NimbusOpsAlwaysOnSupervisor') 'Supervisor task name missing'
Assert ($text -match 'NimbusOpsAlwaysOnWatchdog') 'Watchdog task name missing'
Assert ($text -match '--loop') 'Supervisor loop entrypoint missing'
Assert ($text -match 'WorkingDirectory\s+\$RepoRoot') 'Task working directory must be the repo root'
Assert ($text -match '--tick') 'Watchdog tick entrypoint missing'
Assert ($text -match 'Highest') 'Highest run level missing'
Assert ($text -match 'MultipleInstances\s+IgnoreNew') 'IgnoreNew instance policy missing'
Assert ($text -match 'ExecutionTimeLimit.*5') '5-minute watchdog execution limit missing'
Assert ($text -match 'ExecutionTimeLimit.*Zero') 'Supervisor loop must have no execution time limit'
Assert ($text -match 'Register-ScheduledTask') 'Idempotent registration missing'
Assert ($text -notmatch '(-User|-Password)\s+\$') 'Never store a password fallback'
Write-Output 'install_task.ps1 static assertions passed'
