function Assert($condition, $message) { if (-not $condition) { throw $message } }
$tokens=$null; $errors=$null
[void][System.Management.Automation.Language.Parser]::ParseFile((Join-Path $PSScriptRoot '..\configure_time.ps1'),[ref]$tokens,[ref]$errors)
if ($errors.Count) { throw ($errors | Out-String) }
$text = Get-Content (Join-Path $PSScriptRoot '..\configure_time.ps1') -Raw
Assert ($text -match 'time\.windows\.com') 'Primary NTP peer missing'
Assert ($text -match 'pool\.ntp\.org') 'Fallback NTP peer missing'
Assert ($text -match '-Apply') 'Service change must be explicit'
Assert ($text -notmatch 'w32tm\s+/config.*/syncfromflags:domhier') 'Do not silently use domain hierarchy'
Assert ($text -match '/manualpeerlist:"time\.windows\.com pool\.ntp\.org"') 'Exact approved peer list missing'
Assert ($text -match '/syncfromflags:manual') 'Manual sync flag missing'
Assert ($text -match '/reliable:no') 'Reliable flag must be no'
Assert ($text -match '/update') 'Config update flag missing'
Assert ($text -match 'Start-Service\s+W32Time') 'Service start missing'
Assert ($text -match 'w32tm\s+/resync') 'Resync command missing'
Assert ($text -match 'w32tm\s+/query\s+/status') 'Status query missing'
Assert ($text -notmatch 'net\s+stop\s+w32time') 'Never stop W32Time'
Assert ($text -notmatch '(reg\s+add|Set-ItemProperty|New-ItemProperty)') 'No registry bypass'
Assert ($text -notmatch '(timedatectl|ntpq|chrony|guest)') 'No guest NTP change'
Write-Output 'configure_time.ps1 static assertions passed'
