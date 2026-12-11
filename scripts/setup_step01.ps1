# Step 0.1 - Check the laptop and install tools (Karaoke Key Finder)
#
# What it does:
#   1. Shows Windows, CPU, RAM, disk, GPU (nvidia-smi) and the Wi-Fi network type.
#   2. Installs missing tools with winget: Git, ffmpeg, Deno, mkcert, uv, Node.js LTS.
#      Tools that are already installed are left alone.
#   3. Prints a report, saves it to %USERPROFILE%\karaoke_setup_report.txt
#      and copies it to the clipboard (just paste it to Claude).
#
# Safe to run more than once. It does not change any Windows settings.

$ErrorActionPreference = 'Continue'
$report = New-Object System.Collections.Generic.List[string]
function Say([string]$line) { Write-Host $line; $report.Add($line) }

function Refresh-Path {
    # New installs add themselves to PATH, but this window does not see it yet.
    $machine = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $user = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = "$machine;$user"
}

function First-Line([scriptblock]$cmd) {
    try {
        $out = & $cmd 2>&1 | Select-Object -First 1
        if ($null -eq $out) { return '(no output)' }
        return "$out".Trim()
    } catch { return "ERROR: $($_.Exception.Message)" }
}

Say '=== Karaoke Key Finder - Step 0.1 report ==='
Say ("Date: " + (Get-Date -Format 'yyyy-MM-dd HH:mm'))

# ---------- 1. System ----------
Say ''
Say '--- System ---'
try {
    $os = Get-CimInstance Win32_OperatingSystem
    Say ("Windows: {0} (version {1}, build {2})" -f $os.Caption, $os.Version, $os.BuildNumber)
    Say ("RAM: {0:N1} GB" -f ($os.TotalVisibleMemorySize / 1MB))
} catch { Say "Windows: could not read ($($_.Exception.Message))" }
try {
    $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
    Say ("CPU: {0} ({1} cores, {2} threads)" -f $cpu.Name.Trim(), $cpu.NumberOfCores, $cpu.NumberOfLogicalProcessors)
} catch { Say 'CPU: could not read' }
try {
    $c = Get-PSDrive C -ErrorAction Stop
    Say ("Disk C: {0:N0} GB free" -f ($c.Free / 1GB))
} catch { Say 'Disk C: could not read' }
try {
    $profiles = Get-NetConnectionProfile -ErrorAction Stop
    foreach ($p in $profiles) { Say ("Network: '{0}' is {1}" -f $p.Name, $p.NetworkCategory) }
} catch { Say 'Network: could not read' }

# ---------- 2. GPU ----------
Say ''
Say '--- GPU ---'
$smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if (-not $smi -and (Test-Path 'C:\Windows\System32\nvidia-smi.exe')) { $smi = 'C:\Windows\System32\nvidia-smi.exe' }
if ($smi) {
    $gpu = & nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader 2>&1
    Say "GPU: $gpu"
    $cudaLine = (& nvidia-smi 2>&1 | Select-String 'CUDA Version' | Select-Object -First 1)
    if ($cudaLine) {
        $m = [regex]::Match("$cudaLine", 'CUDA Version:\s*([0-9.]+)')
        if ($m.Success) { Say ("Driver supports CUDA up to: " + $m.Groups[1].Value) }
    }
} else {
    Say 'GPU: nvidia-smi NOT found -> NVIDIA driver may be missing (install it from the NVIDIA app or nvidia.com)'
}

# ---------- 3. Tools ----------
Say ''
Say '--- Tools ---'
$winget = Get-Command winget -ErrorAction SilentlyContinue
if (-not $winget) {
    Say 'winget: NOT found -> install "App Installer" from the Microsoft Store, then run this script again.'
}

# name, command to check, winget id, how to print the version
$tools = @(
    @{ Name = 'Git';     Cmd = 'git';    Id = 'Git.Git';            Ver = { git --version } },
    @{ Name = 'ffmpeg';  Cmd = 'ffmpeg'; Id = 'Gyan.FFmpeg';        Ver = { ffmpeg -hide_banner -version } },
    @{ Name = 'Deno';    Cmd = 'deno';   Id = 'DenoLand.Deno';      Ver = { deno --version } },
    @{ Name = 'mkcert';  Cmd = 'mkcert'; Id = 'FiloSottile.mkcert'; Ver = { mkcert -version } },
    @{ Name = 'uv';      Cmd = 'uv';     Id = 'astral-sh.uv';       Ver = { uv --version } },
    @{ Name = 'Node.js'; Cmd = 'node';   Id = 'OpenJS.NodeJS.LTS';  Ver = { node --version } }
)

foreach ($t in $tools) {
    $status = 'already installed'
    if (-not (Get-Command $t.Cmd -ErrorAction SilentlyContinue)) {
        if ($winget) {
            Write-Host "Installing $($t.Name) ($($t.Id))... (a Windows permission popup may appear: click Yes)"
            winget install --id $t.Id -e --silent --accept-source-agreements --accept-package-agreements | Out-Host
            Refresh-Path
            if (Get-Command $t.Cmd -ErrorAction SilentlyContinue) { $status = 'INSTALLED NOW' }
            else { $status = 'install FAILED or needs a new terminal (winget exit code ' + $LASTEXITCODE + ')' }
        } else {
            $status = 'MISSING (no winget)'
        }
    }
    if (Get-Command $t.Cmd -ErrorAction SilentlyContinue) {
        Say ("{0}: {1} -> {2}" -f $t.Name, $status, (First-Line $t.Ver))
    } else {
        Say ("{0}: {1}" -f $t.Name, $status)
    }
}
if (Get-Command npm -ErrorAction SilentlyContinue) { Say ("npm: " + (First-Line { npm --version })) }

# ---------- 4. Save + clipboard ----------
Say ''
Say '=== End of report ==='
$path = Join-Path $env:USERPROFILE 'karaoke_setup_report.txt'
$report | Out-File -FilePath $path -Encoding utf8
try { $report -join "`r`n" | Set-Clipboard; $clip = 'and COPIED to your clipboard' } catch { $clip = '(could not copy to clipboard)' }
Write-Host ''
Write-Host "Report saved to $path $clip." -ForegroundColor Green
Write-Host 'Paste it to Claude.' -ForegroundColor Green
