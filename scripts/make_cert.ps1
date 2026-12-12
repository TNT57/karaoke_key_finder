# Make an HTTPS certificate so phones on the same Wi-Fi can use the microphone.
# Run once (and again if the laptop's Wi-Fi IP changes):   powershell -ExecutionPolicy Bypass -File scripts\make_cert.ps1
# It does NOT run "mkcert -install" (that would change Windows trust settings). Phones show a warning once;
# tap "Advanced" -> "Proceed".
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$certs = Join-Path $root "certs"
New-Item -ItemType Directory -Force $certs | Out-Null

$ips = Get-NetIPAddress -AddressFamily IPv4 |
  Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" -and $_.PrefixOrigin -ne "WellKnown" } |
  Select-Object -ExpandProperty IPAddress
if (-not $ips) { Write-Warning "No Wi-Fi IP found. Connect to Wi-Fi first." }

$names = @("localhost", "127.0.0.1") + $ips
Write-Host "Making a certificate for: $($names -join ', ')"
mkcert -cert-file (Join-Path $certs "cert.pem") -key-file (Join-Path $certs "key.pem") @names
if ($LASTEXITCODE -ne 0) { throw "mkcert failed" }
Write-Host "Done. Files are in $certs (gitignored)."
