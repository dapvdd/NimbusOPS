$ErrorActionPreference = 'Stop'
$tokens = $null
$errors = $null
[void][System.Management.Automation.Language.Parser]::ParseFile((Join-Path $PSScriptRoot 'tunnels.ps1'), [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw ($errors | Out-String) }
. (Join-Path $PSScriptRoot 'tunnels.ps1')
function Assert($condition, $message) { if (-not $condition) { throw $message } }
$spec = $script:TunnelSpecs[0]
$argv = @(Get-TunnelArguments $spec)
Assert ($argv -contains 'ExitOnForwardFailure=yes') 'Forward admission must fail closed'
Assert ($argv -contains '127.0.0.1:28443:127.0.0.1:28443') 'Reverse binding changed'
$process = [pscustomobject]@{ProcessId=123; ExecutablePath=$script:SshExe; CommandLine=('"' + $script:SshExe + '" ' + ($argv -join ' ')); CreationDate='fixed'}
Assert (Test-TunnelProcess $process $spec) 'Exact approved command not recognized'
$process.CommandLine += ' -L 0.0.0.0:9:localhost:9'
Assert (-not (Test-TunnelProcess $process $spec)) 'Extra forwarding accepted'
$process.CommandLine = 'ssh.exe ' + (($argv -join ' ') -replace [regex]::Escape($script:Destination),'other@192.168.56.199')
Assert (-not (Test-TunnelProcess $process $spec)) 'Different destination accepted'
$process.CommandLine = 'ssh.exe ' + (($argv -join ' ') -replace 'nimbusops-acceptance','other-key')
Assert (-not (Test-TunnelProcess $process $spec)) 'Different key accepted'
$process.CommandLine = 'ssh.exe ' + ($argv -join ' ')
$process.ExecutablePath = 'C:\other\ssh.exe'
Assert (-not (Test-TunnelProcess $process $spec)) 'Different binary accepted'

# All external effects below are mocked. Never invoke real SSH or process control.
function Start-Process {
    param($FilePath, $ArgumentList, $WindowStyle, $RedirectStandardOutput, $RedirectStandardError, [switch]$PassThru)
    Set-Content -LiteralPath $RedirectStandardOutput -Value '{"status":"ok"}'
    $p = [pscustomobject]@{ Retained = $false }
    $p | Add-Member ScriptProperty Handle { $this.Retained = $true; return 1 }
    $p | Add-Member ScriptProperty ExitCode { if ($this.Retained) { return 0 } }
    $p | Add-Member ScriptMethod WaitForExit { param($Timeout) return $true }
    $p | Add-Member ScriptMethod Dispose {}
    return $p
}
Assert (Test-ReverseHealth) 'Successful fast-exiting SSH probe was reported unhealthy'

function Get-TunnelProcesses { param($Spec) @() }
function Get-LocalListeners { param($Port) @([pscustomobject]@{OwningProcess=999; LocalAddress='127.0.0.1'}) }
function Start-Process { throw 'Unexpected process launch' }
function Stop-Process { throw 'Unexpected process termination' }
$local = $script:TunnelSpecs[1]
try { Start-Tunnel $local; throw 'Expected listener conflict' } catch {
  Assert ($_.Exception.Message -match 'occupied') 'Unknown listener was not rejected before launch'
}
Stop-Tunnel $local
$script:fake = [pscustomobject]@{ProcessId=123; ExecutablePath=$script:SshExe; CommandLine=('ssh.exe ' + ((Get-TunnelArguments $local) -join ' ')); CreationDate='fixed'}
function Get-TunnelProcesses { param($Spec) @($script:fake) }
function Test-TunnelReadiness { param($Spec, $Processes) $true }
Start-Tunnel $local
function Test-TunnelReadiness { param($Spec, $Processes) $false }
try { Start-Tunnel $local; throw 'Expected unhealthy existing rejection' } catch {
  Assert ($_.Exception.Message -match 'unhealthy') 'Existing unhealthy tunnel must not be duplicated'
}
# A PID reused between discovery and stop is not ours to terminate.
function Get-CimInstance { [pscustomobject]@{ProcessId=123; CreationDate='reused'; ExecutablePath=$script:SshExe; CommandLine=$script:fake.CommandLine} }
try { Stop-Tunnel $local; throw 'Expected identity rejection' } catch {
  Assert ($_.Exception.Message -match 'identity changed') 'PID reuse must fail closed'
}
# Forward admission failure: no success report, no retry/second launch.
$script:launches = 0
function Get-TunnelProcesses { param($Spec) @() }
function Get-LocalListeners { param($Port) @() }
function New-Item { }
function Start-Process {
    param($FilePath, $ArgumentList, $WindowStyle, $RedirectStandardOutput, $RedirectStandardError, [switch]$PassThru)
    $script:launches++
    Assert ($FilePath -eq $script:SshExe) 'Wrong executable launched'
    Assert ($ArgumentList -contains 'ExitOnForwardFailure=yes') 'Launch missing forward admission guard'
    Assert ($RedirectStandardError -ne $RedirectStandardOutput) 'Logs must be separate'
    $p = [pscustomobject]@{Id=456; HasExited=$true; ExitCode=255}
    $p | Add-Member ScriptMethod Refresh {}
    $p | Add-Member ScriptMethod Dispose {}
    return $p
}
try { Start-Tunnel $local; throw 'Expected SSH admission rejection' } catch {
    Assert ($_.Exception.Message -match 'SSH exited.*255') 'Early SSH failure must surface'
}
Assert ($script:launches -eq 1) 'Failed launch retried unexpectedly'
'PASS: parser, reverse health exit status, exact ownership, foreign listener, duplicate prevention, unhealthy existing process, PID reuse, forward admission failure'
