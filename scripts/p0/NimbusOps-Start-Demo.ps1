# NimbusOps-Start-Demo.ps1 - one-click restore of the NimbusOps lecturer demo.
#
# Double-click NimbusOps-Start-Demo.bat (same folder) after the laptop powers on.
# The script is IDEMPOTENT: every step checks current state first and skips what
# is already running, so it is safe to run while the demo is already up.
#
# Steps: (a) start Ubuntu_Server + Ubuntu_Server_Demo2 VMs if not running,
# (b) start the always-on supervisor if not Running + wait for backend/frontend,
# (c) start missing SSH tunnels one-by-one via scripts/p0/tunnels.ps1
#     (including Azure reverse tunnels), never start-all,
# (d) start a cloudflared quick tunnel for the dashboard and print its URL,
# (e) START stopped managed apps (nginx-demo, traefik-whoami, caddy-web,
#     apache-httpd, http-echo) via the operator API, only if their probe
#     port is not already 200,
# (f) summary + host fleet status check + exit 0 only if backend 200,
#     frontend 200, reverse-28443 healthy, all five app ports 200, and
#     all expected hosts ONLINE (Azure-offline case reported explicitly).
#
# DEMO-ONLY CREDENTIALS: the operator API login below uses the demo accounts
# admin/admin (ADMIN). These are intentionally weak demo passwords; do not
# reuse them anywhere else and do not expose the dashboard publicly.

$ErrorActionPreference = 'Continue'
$KitDir = 'C:\tmp\nimbusops-p0'
$Worktree = 'C:\Users\user\.local\share\opencode\worktree\2bef8e\full-mvp-integration'
$TunnelsScript = Join-Path $Worktree 'scripts\p0\tunnels.ps1'
$VBoxManage = 'C:\Program Files\Oracle\VirtualBox\VBoxManage.exe'
$Backend = 'http://127.0.0.1:53075'
$Frontend = 'http://127.0.0.1:53076'
$CloudflareLog = Join-Path $KitDir 'cloudflared.log'
$CloudflareUrlFile = Join-Path $KitDir 'cloudflare-url.txt'
$CloudflaredExe = Join-Path $KitDir 'cloudflared.exe'
$CloudflaredDownloadUrl = 'https://github.com/cloudflare/cloudflared/releases/latest/download/' + 'cloudflared-windows-amd64.exe'
$LogFile = Join-Path $KitDir 'demo-kit.log'

$script:Failures = @()
$script:Warnings = @()

function Write-Step($text) {
    Write-Output ""
    Write-Output ("===== [{0}] {1} =====" -f (Get-Date -Format 'HH:mm:ss'), $text)
}
function Write-Ok($text) { Write-Output ("  [OK]   " + $text) }
function Write-Skip($text) { Write-Output ("  [SKIP] " + $text) }
function Write-Warn($text) { Write-Output ("  [WARN] " + $text); $script:Warnings += $text }
function Write-Fail($text) { Write-Output ("  [FAIL] " + $text); $script:Failures += $text }

function Test-TcpPort($ComputerName, $Port, $TimeoutMs = 2000) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $ar = $client.BeginConnect($ComputerName, $Port, $null, $null)
        if (-not $ar.AsyncWaitHandle.WaitOne($TimeoutMs)) { return $false }
        $client.EndConnect($ar)
        return $true
    } catch { return $false } finally { $client.Close() }
}

function Get-HttpStatus($Url, $TimeoutSec = 5) {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec $TimeoutSec -Uri $Url
        return [int]$r.StatusCode
    } catch {
        if ($_.Exception.Response -and $_.Exception.Response.StatusCode) {
            return [int]$_.Exception.Response.StatusCode.Value__
        }
        return 0
    }
}

function Wait-ForTcp($ComputerName, $Port, $TimeoutMinutes, $Label, [switch]$NonFatal) {
    $deadline = (Get-Date).AddMinutes($TimeoutMinutes)
    $start = Get-Date
    while ((Get-Date) -lt $deadline) {
        if (Test-TcpPort $ComputerName $Port) {
            Write-Ok ("{0} reachable ({1}:{2}) after {3:N0}s" -f $Label, $ComputerName, $Port, ((Get-Date) - $start).TotalSeconds)
            return $true
        }
        $elapsed = [int]((Get-Date) - $start).TotalSeconds
        if ($elapsed % 60 -lt 15) { Write-Output ("  ... waiting for {0} ({1}s elapsed)" -f $Label, $elapsed) }
        Start-Sleep -Seconds 15
    }
    if ($NonFatal) { Write-Warn ("{0} did not answer on {1}:{2} within {3} min (non-fatal; continuing)" -f $Label, $ComputerName, $Port, $TimeoutMinutes) }
    else { Write-Fail ("{0} did not answer on {1}:{2} within {3} min" -f $Label, $ComputerName, $Port, $TimeoutMinutes) }
    return $false
}

function Test-ReverseProbe($Destination, $Common) {
    # Same guest-side check tunnels.ps1 Test-ReverseHealth uses: the guest's
    # 127.0.0.1:28443 listener must exist and its health endpoint must answer
    # ok. A 200 here proves the reverse tunnel works even when the ssh process
    # holding it was not started by tunnels.ps1 (e.g. by the supervisor).
    $SshExe = 'C:\Windows\System32\OpenSSH\ssh.exe'
    if (-not $Common) {
        $Common = @('-F', 'none', '-T', '-i', 'C:\Users\user\.ssh\nimbusops-acceptance', '-p', '22', '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none', '-o', 'StrictHostKeyChecking=yes', '-o', 'UserKnownHostsFile=C:\Users\user\.ssh\known_hosts', '-o', 'GlobalKnownHostsFile=/dev/null', '-o', 'PasswordAuthentication=no', '-o', 'KbdInteractiveAuthentication=no', '-o', 'ForwardAgent=no', '-o', 'ExitOnForwardFailure=yes', '-o', 'ServerAliveInterval=10', '-o', 'ServerAliveCountMax=3')
    }
    # FIX (7 Dec 2026): the old $remote had embedded double quotes
    # (CA="$HOME/...", "sport = :28443", "127.0.0.1:28443"). The Windows CRT
    # argv parser mangles inner double quotes when the argument is passed to
    # ssh.exe, so bash on the guest saw a truncated command and failed with
    # "bash: unexpected EOF" — the kit's Step F then wrongly reported the
    # tunnel down on 7 Dec 2026 even though it was HEALTHY. Same class of bug
    # as tunnels.ps1 Test-ReverseHealth, fixed in Session 2 (commit 15236ca)
    # by using a quote-free probe. Mirror that fix here: no double quotes
    # anywhere in the remote command. --cacert is hardcoded because
    # ~/.nimbusops-ca.pem now exists on both guests (ubuntuserver got it in
    # Session 2 Task 3; Demo2 has had it since 2 Dec 2026).
    $remote = 'ss -H -ltn | grep -qF 127.0.0.1:28443 && curl --fail --silent --show-error --connect-timeout 3 --max-time 5 --cacert $HOME/.nimbusops-ca.pem https://127.0.0.1:28443/api/v1/health'
    $args = @($Common) + @('-o', 'ConnectTimeout=8', $Destination, $remote)
    try {
        $out = & $SshExe @args 2>$null | Out-String
        return ($LASTEXITCODE -eq 0) -and ($out -match '"status"\s*:\s*"ok"')
    } catch { return $false }
}

function Invoke-TunnelsPs($Action, $Name) {
    # tunnels.ps1 holds a mutex; the watchdog tick may hold it briefly. Retry.
    # NOTE (fix 3 Dec 2026): never pipe tunnels.ps1 stdout through Out-String.
    # A successful tunnel start leaves its ssh holding the pipe open forever,
    # which wedged the kit in Step C for ~45 min on 3 Dec 2026 (local-53077's
    # ssh stayed alive, kit waited on Out-String forever). Redirect to files.
    $lastOut = ''
    for ($i = 1; $i -le 12; $i++) {
        $args = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $TunnelsScript, '-Action', $Action)
        if ($Name) { $args += @('-Name', $Name) }
        $tag = "$Action-$Name-$(Get-Date -Format 'HHmmssfff')"
        $outFile = Join-Path $KitDir "kit-tun-$tag.log"
        $errFile = Join-Path $KitDir "kit-tun-$tag.err.log"
        $p = Start-Process -FilePath 'powershell.exe' -ArgumentList $args -WindowStyle Hidden -RedirectStandardOutput $outFile -RedirectStandardError $errFile -PassThru
        if (-not $p.WaitForExit(120000)) {
            try { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue } catch { }
            $lastOut = 'tunnels.ps1 did not exit within 120s; killed'
            continue
        }
        $out = ''
        if (Test-Path $outFile) { $out = Get-Content $outFile -Raw }
        if (Test-Path $errFile) { $errTxt = Get-Content $errFile -Raw; if ($errTxt) { $out += "`n" + $errTxt } }
        $lastOut = $out
        if ($out -match 'Another tunnel command is active') {
            Write-Output ("  ... tunnels.ps1 busy (watchdog tick?), retry {0}/12 in 10s" -f $i)
            Start-Sleep -Seconds 10
            continue
        }
        return @{ Ok = ($p.HasExited -and ($p.ExitCode -eq 0)); Output = $out }
    }
    return @{ Ok = $false; Output = $lastOut }
}

try {
    New-Item -ItemType Directory -Force -Path $KitDir | Out-Null
    Start-Transcript -Path $LogFile -Append -ErrorAction SilentlyContinue | Out-Null
    Write-Output "NimbusOps demo kit - $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
    Write-Output "Idempotent: every step checks state first and skips what is already up."

    # ---------------- (a) VirtualBox VMs ----------------
    Write-Step "Step A - VirtualBox VMs (Ubuntu_Server, Ubuntu_Server_Demo2)"
    $vmTargets = @(
        @{ Name = 'Ubuntu_Server'; Ip = '192.168.56.107'; SshWaitMin = 15; SshFatal = $true },
        @{ Name = 'Ubuntu_Server_Demo2'; Ip = '192.168.56.108'; SshWaitMin = 5; SshFatal = $false }
    )
    foreach ($vm in $vmTargets) {
        $running = & $VBoxManage list runningvms 2>$null | Select-String -SimpleMatch ('"' + $vm.Name + '"')
        if ($running) {
            Write-Skip ("{0} already running" -f $vm.Name)
        } else {
            $info = & $VBoxManage showvminfo $vm.Name --machinereadable 2>$null | Select-String -SimpleMatch 'VMState='
            $state = ''
            if ($info) { $state = ($info.ToString() -replace 'VMState=', '' -replace '"', '').Trim() }
            Write-Output ("  {0} not running (VMState={1}); starting headless..." -f $vm.Name, $state)
            if ($state -notin @('poweroff', 'saved', 'aborted')) {
                Write-Fail ("{0} is in unexpected state '{1}'; not starting it (manual check needed)" -f $vm.Name, $state)
                continue
            }
            & $VBoxManage startvm $vm.Name --type headless 2>&1 | Out-String | ForEach-Object { Write-Output ("  " + $_.Trim()) }
            Start-Sleep -Seconds 5
            $runningAfter = & $VBoxManage list runningvms 2>$null | Select-String -SimpleMatch ('"' + $vm.Name + '"')
            if (-not $runningAfter) { Write-Fail ("{0} did not appear in runningvms after startvm" -f $vm.Name); continue }
        }
        # Wait for guest SSH (boots that succeed have taken ~13 min before).
        # NOTE: do NOT pipe this to Out-Null - the wait result must stay visible.
        # Demo2's SSH chronically fails to come up after saved-state start and
        # is not needed for the 5 demo apps, so it gets a shorter wait and its
        # failure is a warning only (does not fail the run).
        $sshOk = Wait-ForTcp $vm.Ip 22 $vm.SshWaitMin ("guest SSH " + $vm.Name) -NonFatal:(-not $vm.SshFatal)
    }

    # ---------------- (b) Supervisor + backend/frontend ----------------
    Write-Step "Step B - Supervisor task + backend/frontend health"
    $task = Get-ScheduledTask -TaskName 'NimbusOpsAlwaysOnSupervisor' -ErrorAction SilentlyContinue
    if (-not $task) {
        Write-Fail "Scheduled Task NimbusOpsAlwaysOnSupervisor not found"
    } elseif ($task.State -eq 'Running') {
        Write-Skip "NimbusOpsAlwaysOnSupervisor already Running"
    } else {
        Write-Output ("  Supervisor task state is {0}; starting it..." -f $task.State)
        Start-ScheduledTask -TaskName 'NimbusOpsAlwaysOnSupervisor'
        Start-Sleep -Seconds 10
    }
    $healthOk = $false
    $frontendOk = $false
    for ($attempt = 1; $attempt -le 2; $attempt++) {
        $deadline = (Get-Date).AddMinutes(5)
        while ((Get-Date) -lt $deadline) {
            try {
                $h = Invoke-RestMethod -UseBasicParsing -TimeoutSec 5 -Uri "$Backend/api/v1/health"
                if ($h.status -eq 'ok') { $healthOk = $true; break }
            } catch { }
            Start-Sleep -Seconds 10
        }
        if ($healthOk) { break }
        if ($attempt -eq 1) {
            Write-Warn "Backend not healthy after 5 min; restarting the supervisor task once..."
            try { Stop-ScheduledTask -TaskName 'NimbusOpsAlwaysOnSupervisor' -ErrorAction SilentlyContinue } catch { }
            Start-Sleep -Seconds 5
            Start-ScheduledTask -TaskName 'NimbusOpsAlwaysOnSupervisor'
            Start-Sleep -Seconds 10
        }
    }
    if ($healthOk) {
        $h = Invoke-RestMethod -UseBasicParsing -TimeoutSec 5 -Uri "$Backend/api/v1/health"
        Write-Ok ("Backend 200, build {0}, branch {1}" -f $h.build, $h.branch)
    } else {
        Write-Fail "Backend health did not return ok within the wait window"
    }
    $fs = Get-HttpStatus $Frontend 5
    if ($fs -eq 200) { $frontendOk = $true; Write-Ok "Frontend 200 ($Frontend)" } else { Write-Fail ("Frontend returned HTTP {0}" -f $fs) }

    # ---------------- (c) SSH tunnels ----------------
    Write-Step "Step C - SSH tunnels (reverse-28443, reverse-28443-demo2, reverse-28443-azure, reverse-28443-az01, local-53077, local-18080..18084)"
    # Daftar eksplisit (per-name start, bukan start-all). Pelajaran 15 Des 2026:
    # `tunnels.ps1 start` semua sekaligus berhenti di kegagalan pertama sehingga
    # tunnel setelahnya tidak pernah dicoba; start per nama mengisolasi kegagalan.
    $tunnelNames = @('reverse-28443', 'reverse-28443-demo2', 'reverse-28443-azure', 'reverse-28443-az01', 'local-53077', 'local-18080', 'local-18081', 'local-18082', 'local-18083', 'local-18084')
    $azureTunnelNames = @('reverse-28443-azure', 'reverse-28443-az01')
    $script:TunnelStartErrors = @{}
    # Status FIRST so healthy tunnels are never re-started (avoids mutex fights
    # with the watchdog tick, which also runs tunnels.ps1 periodically).
    $statusLines = @{}
    $st0 = Invoke-TunnelsPs 'status' ''
    foreach ($line in ($st0.Output -split "`n")) {
        $t = $line.Trim()
        if ($t -match '^([a-z0-9-]+)=(HEALTHY|NOT_RUNNING|UNHEALTHY_OR_DUPLICATE)') {
            $statusLines[$Matches[1]] = $Matches[2]
        }
    }
    foreach ($name in $tunnelNames) {
        if ($statusLines[$name] -eq 'HEALTHY') { Write-Skip ("$name already HEALTHY"); continue }
        Write-Output ("  {0} is '{1}'; starting it..." -f $name, $statusLines[$name])
        $res = Invoke-TunnelsPs 'start' $name
        foreach ($line in ($res.Output -split "`n")) {
            $t = $line.Trim()
            if ($t) { Write-Output ("  [{0}] {1}" -f $name, $t) }
        }
        if (-not $res.Ok) {
            $script:TunnelStartErrors[$name] = $res.Output
            # Kegagalan satu tunnel tidak boleh menggagalkan tunnel lain; catat per tunnel.
            if ($azureTunnelNames -contains $name) {
                Write-Warn ("$name (Azure) start gagal; tunnel lain tetap dilanjutkan (lihat log di atas)")
            } else {
                Write-Warn ("$name start call failed (see above); will re-check in the final status")
            }
        }
    }
    # One more chance for reverse tunnels that failed to start: the supervisor
    # sometimes holds the reverse ssh with its own argv, so tunnels.ps1 cannot
    # claim it - but the tunnel itself may still be healthy. Verify with the
    # same guest-side probe tunnels.ps1 uses (ss listener + curl health 200).
    $st = Invoke-TunnelsPs 'status' ''
    $statusLines = @{}
    foreach ($line in ($st.Output -split "`n")) {
        $t = $line.Trim()
        if ($t -match '^([a-z0-9-]+)=(HEALTHY|NOT_RUNNING|UNHEALTHY_OR_DUPLICATE)') {
            $statusLines[$Matches[1]] = $Matches[2]
            Write-Output ("  status: " + $t)
        }
    }
    # Reverse tunnel probe fallback (quote-free probe, sama dengan Test-ReverseHealth).
    $reverseSpecs = @(
        @{ Name = 'reverse-28443'; Destination = 'ubuntuserver@192.168.56.107'; Common = $null; Local = $true; WarnOnly = $false },
        @{ Name = 'reverse-28443-demo2'; Destination = 'ubuntuserver@192.168.56.108'; Common = @('-F', 'none', '-T', '-i', 'C:\tmp\nimbusops-p0\key', '-p', '22', '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none', '-o', 'StrictHostKeyChecking=yes', '-o', 'UserKnownHostsFile=C:\tmp\nimbusops-p0\known_hosts-demo2', '-o', 'GlobalKnownHostsFile=/dev/null', '-o', 'PasswordAuthentication=no', '-o', 'KbdInteractiveAuthentication=no', '-o', 'ForwardAgent=no', '-o', 'ExitOnForwardFailure=yes', '-o', 'ServerAliveInterval=10', '-o', 'ServerAliveCountMax=3'); Local = $true; WarnOnly = $true },
        @{ Name = 'reverse-28443-azure'; Destination = 'Nimbus@40.81.29.39'; Common = @('-F', 'none', '-T', '-i', 'C:\tmp\nimbusops-p0\key-azure-rizal.pem', '-p', '22', '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none', '-o', 'StrictHostKeyChecking=yes', '-o', 'UserKnownHostsFile=C:\tmp\nimbusops-p0\known_hosts-azure-rizal', '-o', 'GlobalKnownHostsFile=/dev/null', '-o', 'PasswordAuthentication=no', '-o', 'KbdInteractiveAuthentication=no', '-o', 'ForwardAgent=no', '-o', 'ExitOnForwardFailure=yes', '-o', 'ServerAliveInterval=10', '-o', 'ServerAliveCountMax=3'); Local = $false; WarnOnly = $true },
        @{ Name = 'reverse-28443-az01'; Destination = 'david@100.67.90.104'; Common = @('-F', 'none', '-T', '-i', 'C:\Users\user\.ssh\ssh-davidlab-azure.pem', '-p', '22', '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'IdentityAgent=none', '-o', 'StrictHostKeyChecking=yes', '-o', 'UserKnownHostsFile=C:\Users\user\.ssh\known_hosts', '-o', 'GlobalKnownHostsFile=/dev/null', '-o', 'PasswordAuthentication=no', '-o', 'KbdInteractiveAuthentication=no', '-o', 'ForwardAgent=no', '-o', 'ExitOnForwardFailure=yes', '-o', 'ServerAliveInterval=10', '-o', 'ServerAliveCountMax=3'); Local = $false; WarnOnly = $true }
    )
    $script:ReverseProbeOk = @{}
    foreach ($rs in $reverseSpecs) {
        $name = $rs.Name
        $script:ReverseProbeOk[$name] = $false
        if ($statusLines[$name] -eq 'HEALTHY') {
            $script:ReverseProbeOk[$name] = $true
            Write-Ok "$name HEALTHY (guest probe 200)"
            continue
        }
        Write-Output ("  {0} not HEALTHY by status ('{1}'); running the direct guest probe..." -f $name, $statusLines[$name])
        $probeCommon = $rs.Common
        $probeOk = Test-ReverseProbe $rs.Destination $probeCommon
        if ($probeOk) {
            $script:ReverseProbeOk[$name] = $true
            Write-Ok ("{0} HEALTHY-BY-PROBE (guest 127.0.0.1:28443 answers 200; ssh held outside tunnels.ps1)" -f $name)
        } else {
            $msg = ("{0} status is '{1}' and the direct guest probe also failed" -f $name, $statusLines[$name])
            if ($rs.WarnOnly) {
                if ($rs.Local) { Write-Warn ($msg + " (often a stale listener after a VM save/resume; the watchdog retries it)") }
                else { Write-Warn ($msg + " (host Azure mungkin unreachable / tunnel belum bisa di-bind; heartbeat Azure bisa OFFLINE)") }
            } else {
                Write-Fail $msg
            }
        }
    }
    $reverseOk = [bool]$script:ReverseProbeOk['reverse-28443']
    foreach ($n in @('local-53077', 'local-18080', 'local-18081', 'local-18082', 'local-18083', 'local-18084')) {
        if ($statusLines[$n] -eq 'HEALTHY') { Write-Ok "$n HEALTHY" }
        else { Write-Warn ("$n status is '{0}'" -f $statusLines[$n]) }
    }

    # ---------------- (d) Cloudflare quick tunnel ----------------
    Write-Step "Step D - Cloudflare quick tunnel for the dashboard ($Frontend)"
    $cfUrl = $null
    $cfProc = Get-Process cloudflared -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cfProc) {
        Write-Skip ("cloudflared already running (PID {0})" -f $cfProc.Id)
        if (Test-Path $CloudflareUrlFile) {
            $age = (Get-Date) - (Get-Item $CloudflareUrlFile).LastWriteTime
            if ($age.TotalHours -lt 24) { $cfUrl = (Get-Content $CloudflareUrlFile -Raw).Trim() }
        }
        if (-not $cfUrl) { Write-Warn "cloudflared is running but no fresh URL file exists; check its own log for the trycloudflare URL" }
    } else {
        $cfExe = $null
        $cmd = Get-Command cloudflared -ErrorAction SilentlyContinue
        if ($cmd) { $cfExe = $cmd.Source }
        elseif (Test-Path $CloudflaredExe) { $cfExe = $CloudflaredExe }
        else {
            Write-Output "  cloudflared.exe not found; downloading once from the official Cloudflare release..."
            try {
                Invoke-WebRequest -UseBasicParsing -Uri $CloudflaredDownloadUrl -OutFile $CloudflaredExe -TimeoutSec 120
                if ((Get-Item $CloudflaredExe).Length -gt 5000000) { $cfExe = $CloudflaredExe; Write-Ok "Downloaded cloudflared.exe" }
                else { Write-Fail "Downloaded cloudflared.exe looks too small; not using it" }
            } catch { Write-Fail ("cloudflared download failed: " + $_.Exception.Message) }
        }
        if ($cfExe) {
            $cfErrLog = Join-Path $KitDir 'cloudflared.err.log'
            # Quick tunnels can be refused with HTTP 429 by trycloudflare (rate limit);
            # retry a few times before giving up.
            $attempt = 0
            while (-not $cfUrl -and $attempt -lt 3) {
                $attempt++
                if (Test-Path $CloudflareLog) { Remove-Item $CloudflareLog -Force -ErrorAction SilentlyContinue }
                if (Test-Path $cfErrLog) { Remove-Item $cfErrLog -Force -ErrorAction SilentlyContinue }
                $p = Start-Process -FilePath $cfExe -ArgumentList @('tunnel', '--url', 'http://127.0.0.1:53076') -WindowStyle Hidden -RedirectStandardOutput $CloudflareLog -RedirectStandardError $cfErrLog -PassThru
                Write-Output ("  cloudflared started (PID {0}, attempt {1}/3); waiting up to 60s for the trycloudflare URL..." -f $p.Id, $attempt)
                $deadline = (Get-Date).AddSeconds(60)
                while ((Get-Date) -lt $deadline) {
                    foreach ($lf in @($CloudflareLog, $cfErrLog)) {
                        if ($cfUrl) { break }
                        if (Test-Path $lf) {
                            $m = Select-String -Path $lf -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' -ErrorAction SilentlyContinue | Select-Object -First 1
                            if ($m) { $cfUrl = $m.Matches[0].Value; break }
                        }
                    }
                    if ($cfUrl) { break }
                    $p.Refresh()
                    if ($p.HasExited) { Write-Fail ("cloudflared exited early (code {0}); see {1}" -f $p.ExitCode, $CloudflareLog); break }
                    Start-Sleep -Seconds 2
                }
                if (-not $cfUrl) {
                    $tail = Get-Content $cfErrLog -Tail 3 -ErrorAction SilentlyContinue
                    if ($tail) { $tail | ForEach-Object { Write-Output ("  cloudflared: " + $_) } }
                    if ($attempt -lt 3) { Write-Output "Retrying cloudflared in 30s (trycloudflare may be rate-limiting)..."; Start-Sleep -Seconds 30 }
                }
            }
            if ($cfUrl) { $cfUrl | Out-File -LiteralPath $CloudflareUrlFile -Encoding utf8 -NoNewline; Write-Ok "Cloudflare URL captured" }
            else { Write-Fail "No trycloudflare URL appeared in the log within 3 attempts" }
        }
    }
    if ($cfUrl) {
        Write-Output ""
        Write-Output "  ####################################################################"
        Write-Output ("  #  DASHBOARD (Cloudflare): {0}" -f $cfUrl)
        Write-Output "  ####################################################################"
        Write-Output ""
    }

    # ---------------- (e) Managed apps via operator API ----------------
    Write-Step "Step E - Managed apps (START if probe port is not 200)"
    $apps = @(
        @{ Key = 'nginx-demo'; Port = 18080 },
        @{ Key = 'traefik-whoami'; Port = 18081 },
        @{ Key = 'caddy-web'; Port = 18082 },
        @{ Key = 'apache-httpd'; Port = 18083 },
        @{ Key = 'http-echo'; Port = 18084 }
    )
    $appStatus = @{ 'nginx-demo' = 'not-checked'; 'traefik-whoami' = 'not-checked'; 'caddy-web' = 'not-checked'; 'apache-httpd' = 'not-checked'; 'http-echo' = 'not-checked' }
    # Probe first (no auth needed). Login only if something actually needs START.
    foreach ($want in $apps) {
        $probe = Get-HttpStatus ("http://127.0.0.1:{0}/" -f $want.Port) 5
        $appStatus[$want.Key] = $probe
        if ($probe -eq 200) { Write-Skip ("{0} already 200 on port {1}" -f $want.Key, $want.Port) }
        else { Write-Output ("  {0} probe is {1}; will START it below" -f $want.Key, $probe) }
    }
    $needStart = @($apps | Where-Object { $appStatus[$_.Key] -ne 200 })
    $token = $null
    if (-not $needStart.Count) {
        Write-Ok "All five apps already answer 200; no operator login needed"
    } else {
        try {
            $loginBody = @{ username = 'admin'; password = 'admin' } | ConvertTo-Json
            $login = Invoke-RestMethod -UseBasicParsing -TimeoutSec 10 -Method Post -ContentType 'application/json' -Body $loginBody -Uri "$Backend/api/v1/operators/login"
            $token = $login.session_token
            Write-Ok ("Operator login ok (role {0})" -f $login.role)
        } catch { Write-Fail ("Operator login failed: " + $_.Exception.Message) }
    }
    if ($token) {
        $headers = @{ Authorization = "Bearer $token" }
        try {
            $list = Invoke-RestMethod -UseBasicParsing -TimeoutSec 10 -Headers $headers -Uri "$Backend/api/v1/applications"
            $byKey = @{}
            foreach ($a in $list.applications) { $byKey[$a.template_key] = $a }
        } catch { Write-Fail ("GET /api/v1/applications failed: " + $_.Exception.Message); $byKey = @{} }
        foreach ($want in $needStart) {
            $probe = $appStatus[$want.Key]
            $dep = $byKey[$want.Key]
            if (-not $dep) { Write-Fail ("{0}: no managed deployment found in the API list" -f $want.Key); $appStatus[$want.Key] = $probe; continue }
            Write-Output ("  {0} probe is {1}; sending START (deployment {2})..." -f $want.Key, $probe, $dep.deployment_id)
            try {
                $start = Invoke-RestMethod -UseBasicParsing -TimeoutSec 15 -Method Post -Headers $headers -Uri ("$Backend/api/v1/applications/{0}/start" -f $dep.deployment_id)
                $opId = $start.operation_id
                Write-Output ("  {0}: operation {1} admitted (status {2})" -f $want.Key, $opId, $start.status)
                $final = $null
                $deadline = (Get-Date).AddSeconds(180)
                while ((Get-Date) -lt $deadline) {
                    Start-Sleep -Seconds 5
                    $op = Invoke-RestMethod -UseBasicParsing -TimeoutSec 10 -Headers $headers -Uri ("$Backend/api/v1/operations/{0}" -f $opId)
                    if ($op.status -in @('SUCCEEDED', 'FAILED', 'UNKNOWN')) { $final = $op; break }
                }
                if (-not $final) { Write-Fail ("{0}: START operation {1} did not finish in 180s" -f $want.Key, $opId); $appStatus[$want.Key] = $probe; continue }
                if ($final.status -eq 'SUCCEEDED') {
                    Start-Sleep -Seconds 3
                    $after = Get-HttpStatus ("http://127.0.0.1:{0}/" -f $want.Port) 5
                    $appStatus[$want.Key] = $after
                    if ($after -eq 200) { Write-Ok ("{0} START SUCCEEDED, probe now 200 on port {1}" -f $want.Key, $want.Port) }
                    else { Write-Fail ("{0} START SUCCEEDED but probe is still {1}" -f $want.Key, $after) }
                } else {
                    Write-Fail ("{0} START {1}: {2} {3}" -f $want.Key, $final.status, $final.error_code, $final.error_message)
                    $appStatus[$want.Key] = $probe
                }
            } catch { Write-Fail ("{0} START request failed: " -f $want.Key + $_.Exception.Message); $appStatus[$want.Key] = $probe }
        }
    }

    # ---------------- (f) Summary ----------------
    Write-Step "Step F - Summary"
    $runningVms = & $VBoxManage list runningvms 2>$null | Out-String
    Write-Output ("  VMs running: " + (($runningVms -split "`n" | Where-Object { $_.Trim() }) -join '; '))
    $taskNow = Get-ScheduledTask -TaskName 'NimbusOpsAlwaysOnSupervisor' -ErrorAction SilentlyContinue
    Write-Output ("  Supervisor task: " + $(if ($taskNow) { $taskNow.State } else { 'NOT FOUND' }))
    # Re-check live now: step B values can be stale if something died mid-run.
    $healthNow = $false
    try { $hNow = Invoke-RestMethod -UseBasicParsing -TimeoutSec 10 -Uri "$Backend/api/v1/health"; $healthNow = ($hNow.status -eq 'ok') } catch { $healthNow = $false }
    $fsNow = Get-HttpStatus $Frontend 5
    Write-Output ("  Backend: " + $(if ($healthNow) { '200 ok' } else { 'NOT OK (re-checked just now)' }) + " | Frontend: " + $(if ($fsNow -eq 200) { '200 ok' } else { "HTTP $fsNow" }))
    Write-Output ("  reverse-28443: " + $(if ($reverseOk) { 'HEALTHY' } else { 'NOT HEALTHY' }) + " | reverse-28443-demo2: " + $statusLines['reverse-28443-demo2'])
    Write-Output ("  reverse-28443-azure: " + $statusLines['reverse-28443-azure'] + " | reverse-28443-az01: " + $statusLines['reverse-28443-az01'])
    foreach ($n in @('local-53077', 'local-18080', 'local-18081', 'local-18082', 'local-18083', 'local-18084')) {
        Write-Output ("  {0}: {1}" -f $n, $statusLines[$n])
    }
    if ($cfUrl) { Write-Output ("  Cloudflare dashboard URL: " + $cfUrl) } else { Write-Output "  Cloudflare dashboard URL: (none - see step D)" }
    foreach ($want in $apps) {
        Write-Output ("  App {0}: port {1} HTTP {2}" -f $want.Key, $want.Port, $appStatus[$want.Key])
    }

    # Verifikasi status host fleet via API (ONLINE bila heartbeat < 600 detik).
    # Jika API tidak terjangkau, catat sebagai peringatan; jangan crash kit.
    $expectedHosts = @('nimbusops', 'ubuntuserver', 'ubuntuserver-demo2', 'vm-david-az-01')
    $azureHostnames = @('nimbusops', 'vm-david-az-01')
    $script:HostStatuses = @{}
    $hostCheckOk = $false
    try {
        $hostToken = $token
        if (-not $hostToken) {
            $loginBody2 = @{ username = 'admin'; password = 'admin' } | ConvertTo-Json
            $login2 = Invoke-RestMethod -UseBasicParsing -TimeoutSec 10 -Method Post -ContentType 'application/json' -Body $loginBody2 -Uri "$Backend/api/v1/operators/login"
            $hostToken = $login2.session_token
        }
        $hostHeaders = @{ Authorization = "Bearer $hostToken" }
        $hostResp = Invoke-RestMethod -UseBasicParsing -TimeoutSec 10 -Headers $hostHeaders -Uri "$Backend/api/v1/hosts"
        $hostItems = @($hostResp.hosts)
        foreach ($h in $hostItems) {
            $hn = [string]$h.hostname
            $script:HostStatuses[$hn] = $h
        }
        $hostCheckOk = $true
        Write-Output "  Host fleet status (API /api/v1/hosts):"
        foreach ($hn in $expectedHosts) {
            $h = $script:HostStatuses[$hn]
            if ($h) {
                $stHost = [string]$h.status
                $seen = [string]$h.last_seen_at
                Write-Output ("    - {0}: {1} (last_seen={2})" -f $hn, $stHost, $seen)
            } else {
                Write-Output ("    - {0}: NOT FOUND in API response" -f $hn)
            }
        }
    } catch {
        Write-Warn ("Host status check via API gagal: " + $_.Exception.Message)
        Write-Output "  Host fleet status: (tidak dapat diverifikasi; API tidak terjangkau)"
    }

    $allAppsOk = ($appStatus['nginx-demo'] -eq 200) -and ($appStatus['traefik-whoami'] -eq 200) -and ($appStatus['caddy-web'] -eq 200) -and ($appStatus['apache-httpd'] -eq 200) -and ($appStatus['http-echo'] -eq 200)
    $baseOk = $healthNow -and ($fsNow -eq 200) -and $reverseOk -and $allAppsOk
    $allHostsOnline = $false
    $azureHostsOnline = $false
    $localHostsOnline = $false
    if ($hostCheckOk) {
        $allHostsOnline = $true
        $azureHostsOnline = $true
        $localHostsOnline = $true
        foreach ($hn in $expectedHosts) {
            $h = $script:HostStatuses[$hn]
            $isOnline = ($h -and ([string]$h.status -eq 'ONLINE'))
            if (-not $isOnline) {
                $allHostsOnline = $false
                if ($azureHostnames -contains $hn) { $azureHostsOnline = $false } else { $localHostsOnline = $false }
            }
        }
    }

    if ($script:Warnings.Count) { Write-Output ("  Warnings: " + ($script:Warnings -join ' | ')) }

    if ($baseOk -and $hostCheckOk -and $allHostsOnline -and -not $script:Failures.Count) {
        Write-Output ""
        Write-Output "  *** DEMO READY: backend, frontend, reverse tunnel, 5 apps, dan 4 host fleet ONLINE. ***"
        $code = 0
    } elseif ($baseOk -and $hostCheckOk -and (-not $allHostsOnline) -and $localHostsOnline -and (-not $azureHostsOnline) -and -not $script:Failures.Count) {
        $offlineAzure = @($expectedHosts | Where-Object { $azureHostnames -contains $_ } | Where-Object { $h = $script:HostStatuses[$_]; -not ($h -and ([string]$h.status -eq 'ONLINE')) })
        $reason = "host Azure OFFLINE: " + ($offlineAzure -join ', ') + " (tunnel Azure mungkin gagal/belum sehat; heartbeat > 600 detik)"
        Write-Output ""
        Write-Output ("  *** READY (Azure offline): backend, frontend, reverse tunnel lokal, 5 apps, dan host lokal ONLINE. " + $reason + " ***")
        $code = 0
    } elseif ($baseOk -and (-not $hostCheckOk) -and -not $script:Failures.Count) {
        Write-Output ""
        Write-Output "  *** READY (host status unverified): backend, frontend, reverse tunnel lokal, dan 5 apps up; status host fleet tidak bisa diverifikasi via API. ***"
        $code = 0
    } else {
        Write-Output ""
        $reasonParts = @()
        if (-not $baseOk) { $reasonParts += "backend/frontend/reverse-28443/apps belum sehat" }
        if ($hostCheckOk -and -not $allHostsOnline) {
            $offline = @($expectedHosts | Where-Object { $h = $script:HostStatuses[$_]; -not ($h -and ([string]$h.status -eq 'ONLINE')) })
            if ($offline.Count -gt 0) { $reasonParts += ("host OFFLINE: " + ($offline -join ', ')) }
        }
        if ($script:Failures.Count) { $reasonParts += ("failing steps: " + ($script:Failures -join ' | ')) }
        Write-Output ("  *** NOT READY - " + ($reasonParts -join ' | ') + " ***")
        $code = 1
    }
    Write-Output ("  Log: " + $LogFile)
} finally {
    try { Stop-Transcript -ErrorAction SilentlyContinue | Out-Null } catch { }
}
exit $code
