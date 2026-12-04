[CmdletBinding()]
param(
    [ValidateSet('status','start','stop')][string]$Action = 'status',
    [string]$Name = ''
)

$script:SshExe = 'C:\Windows\System32\OpenSSH\ssh.exe'
$script:LogDir = 'C:\tmp\nimbusops-p0\tunnel-logs'
$script:Destination = 'ubuntuserver@192.168.56.107'
$script:Common = @(
    '-F','none','-N','-T','-i','C:\Users\user\.ssh\nimbusops-acceptance','-p','22',
    '-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none',
    '-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile=C:\Users\user\.ssh\known_hosts',
    '-o','GlobalKnownHostsFile=/dev/null','-o','PasswordAuthentication=no',
    '-o','KbdInteractiveAuthentication=no','-o','ForwardAgent=no',
    '-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=10','-o','ServerAliveCountMax=3'
)
$script:BuiltinTunnelNames = @('reverse-28443','local-53077','reverse-28443-demo2','local-18080','local-18081')
$script:TunnelSpecs = @(
    @{Name='reverse-28443'; Args=@('-R','127.0.0.1:28443:127.0.0.1:28443'); Port=28443},
    @{Name='local-53077'; Args=@('-L','127.0.0.1:53077:127.0.0.1:18080'); Port=53077},
    @{Name='reverse-28443-demo2'; Args=@('-R','127.0.0.1:28443:127.0.0.1:28443'); Port=28443; Destination='ubuntuserver@192.168.56.108'; Common=@('-F','none','-N','-T','-i','C:\tmp\nimbusops-p0\key','-p','22','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile=C:\tmp\nimbusops-p0\known_hosts-demo2','-o','GlobalKnownHostsFile=/dev/null','-o','PasswordAuthentication=no','-o','KbdInteractiveAuthentication=no','-o','ForwardAgent=no','-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=10','-o','ServerAliveCountMax=3')},
    # App probe URLs are per-deployment in-guest loopbacks (localhost:18080 nginx,
    # localhost:18081 whoami). These two forwards make the same URLs open the right
    # container from the operator's laptop browser. Appended at the end on purpose:
    # test-tunnels.ps1 addresses specs [0] and [1] by index.
    @{Name='local-18080'; Args=@('-L','127.0.0.1:18080:127.0.0.1:18080'); Port=18080},
    @{Name='local-18081'; Args=@('-L','127.0.0.1:18081:127.0.0.1:18081'); Port=18081}
)
function Get-DynamicTunnelSpecs {
    $path = if ($env:NIMBUSOPS_TUNNEL_SPECS_FILE) { $env:NIMBUSOPS_TUNNEL_SPECS_FILE }
        elseif ($env:NIMBUSOPS_SSH_TARGETS_FILE) { Join-Path (Split-Path -Parent $env:NIMBUSOPS_SSH_TARGETS_FILE) 'tunnel-specs.json' }
        else { 'C:\tmp\nimbusops-p0\tunnel-specs.json' }
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return @() }
    try { $raw = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json } catch { return @() }
    $items = @()
    foreach ($prop in $raw.PSObject.Properties) {
        $name = [string]$prop.Name
        if ($script:BuiltinTunnelNames -contains $name) { continue }
        if ($name -notmatch '^[a-z0-9][a-z0-9-]{0,47}$') { continue }
        $v = $prop.Value
        $dest = [string]$v.destination; $id = [string]$v.identity_file; $kh = [string]$v.known_hosts
        if ($dest -notmatch '^[a-zA-Z0-9_.-]+@[0-9A-Fa-f:.]+$') { continue }
        $port = if ($v.port) { [int]$v.port } else { 22 }
        $rp = if ($v.remote_port) { [int]$v.remote_port } else { 28443 }
        $lp = if ($v.local_port) { [int]$v.local_port } else { $rp }
        $common = @('-F','none','-N','-T','-i',$id,'-p',"$port",
            '-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none',
            '-o','StrictHostKeyChecking=yes','-o',"UserKnownHostsFile=$kh",
            '-o','GlobalKnownHostsFile=/dev/null','-o','PasswordAuthentication=no',
            '-o','KbdInteractiveAuthentication=no','-o','ForwardAgent=no',
            '-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=10','-o','ServerAliveCountMax=3')
        $items += @{Name=$name; Args=@('-R',"127.0.0.1:${rp}:127.0.0.1:${lp}"); Port=$rp; Destination=$dest; Common=$common}
    }
    return @($items)
}
function Get-AllTunnelSpecs {
    $all = @($script:TunnelSpecs) + @(Get-DynamicTunnelSpecs)
    if ($Name) { $all = @($all | Where-Object { $_.Name -eq $Name }) }
    return @($all)
}
function Get-TunnelArguments {
    param($Spec)
    $common = if ($Spec.Common) { @($Spec.Common) } else { @($script:Common) }
    $destination = if ($Spec.Destination) { $Spec.Destination } else { $script:Destination }
    return @($common) + @($Spec.Args) + @($destination)
}
function Test-TunnelProcess {
    param($Process, $Spec)
    if ($Process.ExecutablePath -ne $script:SshExe -or -not $Process.CommandLine) { return $false }
    # Approved arguments contain no embedded quotes. Reject additions, omissions and reordering.
    $parts = @([regex]::Matches($Process.CommandLine, '"[^"]*"|\S+') | ForEach-Object { $_.Value.Trim('"') })
    $expected = @(Get-TunnelArguments $Spec)
    if ($parts.Count -ne $expected.Count + 1) { return $false }
    for ($i=0; $i -lt $expected.Count; $i++) {
        if ($parts[$i+1] -cne $expected[$i]) { return $false }
    }
    return $true
}
function Get-TunnelProcesses {
    param($Spec)
    @(Get-CimInstance Win32_Process -Filter "Name='ssh.exe'" -ErrorAction Stop | Where-Object { Test-TunnelProcess $_ $Spec })
}
function Get-LocalListeners {
    param($Port)
    @(Get-NetTCPConnection -State Listen -ErrorAction Stop | Where-Object { $_.LocalPort -eq $Port })
}
function Test-ReverseHealth {
    param($Spec)
    # This separate, bounded SSH connection only reads the VM listener and TLS health endpoint.
    $tag = [guid]::NewGuid().ToString('N')
    $out = Join-Path ([IO.Path]::GetTempPath()) "nimbusops-status-$tag.out.log"
    $err = Join-Path ([IO.Path]::GetTempPath()) "nimbusops-status-$tag.err.log"
    $probe = $null
    try {
        $common = if ($Spec -and $Spec.Common) { @($Spec.Common) } else { @($script:Common) }
        $destination = if ($Spec -and $Spec.Destination) { $Spec.Destination } else { $script:Destination }
        # Start-Process cannot carry nested double quotes through the Windows command
        # line (the inner quotes toggle CRT quoting and mangle the remote command), so
        # the probe is written quote-free: `ss` output is filtered with grep -F, and the
        # CA is passed as two unquoted words (`--cacert $HOME/.nimbusops-ca.pem`).
        $remote = 'ss -H -ltn | grep -qF 127.0.0.1:28443 && curl --fail --silent --show-error --connect-timeout 3 --max-time 5 --cacert $HOME/.nimbusops-ca.pem https://127.0.0.1:28443/api/v1/health'
        $sshArgs = @($common | Where-Object { $_ -ne '-N' }) + @('-o','ConnectTimeout=5', $destination, $remote)
        $probe = Start-Process -FilePath $script:SshExe -ArgumentList $sshArgs -WindowStyle Hidden -RedirectStandardOutput $out -RedirectStandardError $err -PassThru
        # Windows PowerShell needs a retained handle to read the exit code after SSH exits.
        $null = $probe.Handle
        if (-not $probe.WaitForExit(12000)) { $probe.Kill(); return $false }
        if ($probe.ExitCode -ne 0) { return $false }
        $health = Get-Content $out -Raw | ConvertFrom-Json
        return $health.status -eq 'ok'
    } catch { return $false }
    finally {
        Remove-Item $out,$err -Force -ErrorAction SilentlyContinue
        if ($probe) { $probe.Dispose() }
    }
}
function Test-TunnelReadiness {
    param($Spec, $Processes)
    if (@($Processes).Count -ne 1) { return $false }
    if ($Spec.Name -like 'reverse-28443*') { return Test-ReverseHealth $Spec }
    $listeners = @(Get-LocalListeners $Spec.Port)
    return @($listeners | Where-Object { $_.LocalAddress -eq '127.0.0.1' -and $_.OwningProcess -eq $Processes[0].ProcessId }).Count -eq 1
}
function Start-Tunnel {
    param($Spec)
    $existing = @(Get-TunnelProcesses $Spec)
    if ($existing.Count) {
        if (Test-TunnelReadiness $Spec $existing) { Write-Output "$($Spec.Name)=ALREADY_HEALTHY pid=$($existing[0].ProcessId)"; return }
        throw "$($Spec.Name): existing tunnel is duplicate or unhealthy; inspect status/logs, no additional process started."
    }
    if ($Spec.Name -eq 'local-53077' -and @(Get-LocalListeners $Spec.Port).Count) {
        throw "$($Spec.Name): port occupied by an unrecognized listener; left untouched."
    }
    New-Item -ItemType Directory -Force -Path $script:LogDir | Out-Null
    $tag = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssfffZ') + '-' + [guid]::NewGuid().ToString('N')
    $out = Join-Path $script:LogDir "$($Spec.Name)-$tag.out.log"
    $err = Join-Path $script:LogDir "$($Spec.Name)-$tag.err.log"
    $proc = Start-Process -FilePath $script:SshExe -ArgumentList (Get-TunnelArguments $Spec) -WindowStyle Hidden -RedirectStandardOutput $out -RedirectStandardError $err -PassThru
    try {
        $deadline = [DateTime]::UtcNow.AddSeconds(30)
        do {
            $proc.Refresh()
            if ($proc.HasExited) { throw "$($Spec.Name): SSH exited ($($proc.ExitCode)); forwarding was not admitted. Inspect $err" }
            $current = @(Get-TunnelProcesses $Spec)
            if ((Test-TunnelReadiness $Spec $current) -and -not $proc.HasExited) {
                Write-Output "$($Spec.Name)=HEALTHY pid=$($proc.Id) out=$out err=$err"; return
            }
            Start-Sleep -Milliseconds 500
        } while ([DateTime]::UtcNow -lt $deadline)
        throw "$($Spec.Name): readiness timed out; newly launched process will be stopped. Inspect $err"
    } catch {
        # Only the process handle returned by our own launch may be cleaned up here.
        if (-not $proc.HasExited) { $proc.Kill() }
        throw
    } finally { $proc.Dispose() }
}
function Stop-Tunnel {
    param($Spec)
    foreach ($found in @(Get-TunnelProcesses $Spec)) {
        $current = Get-CimInstance Win32_Process -Filter "ProcessId=$($found.ProcessId)" -ErrorAction Stop
        if (-not $current) { continue }
        if ($current.CreationDate -ne $found.CreationDate -or -not (Test-TunnelProcess $current $Spec)) {
            throw "$($Spec.Name): process identity changed; left untouched."
        }
        Stop-Process -Id $current.ProcessId -ErrorAction Stop
        Write-Output "$($Spec.Name)=STOPPED pid=$($current.ProcessId)"
    }
}
function Invoke-Tunnels {
    param($Action)
    $mutex = New-Object Threading.Mutex($false, 'Local\NimbusOpsP0ApprovedTunnels')
    $locked = $false
    try {
        try { $locked = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
        if (-not $locked) { throw 'Another tunnel command is active; retry after it finishes.' }
        $specs = @(Get-AllTunnelSpecs)
        if ($Name -and -not $specs.Count) { throw "Unknown tunnel name: $Name" }
        foreach ($spec in $specs) {
            switch ($Action) {
                start { Start-Tunnel $spec }
                stop { Stop-Tunnel $spec }
                status {
                    $processes = @(Get-TunnelProcesses $spec)
                    $healthy = Test-TunnelReadiness $spec $processes
                    $state = if ($healthy) { 'HEALTHY' } elseif ($processes.Count) { 'UNHEALTHY_OR_DUPLICATE' } else { 'NOT_RUNNING' }
                    Write-Output "$($spec.Name)=$state matched_pids=$($processes.ProcessId -join ',')"
                    if ($spec.Name -eq 'local-53077') {
                        Get-LocalListeners $spec.Port | ForEach-Object { Write-Output "local_listener=$($_.LocalAddress):53077 owner_pid=$($_.OwningProcess)" }
                    }
                }
            }
        }
    } finally { if ($locked) { $mutex.ReleaseMutex() }; $mutex.Dispose() }
}
# Dot-sourcing is a side-effect-free test seam; direct execution defaults to status.
if ($MyInvocation.InvocationName -ne '.') {
    $ErrorActionPreference = 'Stop'
    try { Invoke-Tunnels $Action } catch { Write-Error $_; exit 1 }
}
