<#
Kendali HRM di VPS dari laptop (PowerShell). Butuh akses SSH ke VPS (alias di ~/.ssh/config).

  .\vps.ps1 env       Buat hrm.env + ngrok.yml dari ..\..\..\.env laptop lalu kirim ke /etc/hrm di VPS
  .\vps.ps1 setup     Pasang/perbarui semuanya (jalankan setup-vps.sh di VPS). Branch: -Branch nama
  .\vps.ps1 update    Tarik kode terbaru dari GitHub lalu restart (sama dengan setup)
  .\vps.ps1 status    Status service, health, dan alamat publik
  .\vps.ps1 log       50 baris log terakhir hrm-api (tambah -Ngrok untuk log tunnel)
  .\vps.ps1 restart   Restart hrm-api dan hrm-ngrok
  .\vps.ps1 buka      Tunnel SSH: dashboard VPS di http://localhost:8002 (password demo tampil di sana)

Ganti VPS:  .\vps.ps1 status -Server nama-alias-ssh
#>
param(
    [Parameter(Position = 0)][ValidateSet('env', 'setup', 'update', 'status', 'log', 'restart', 'buka')]
    [string]$Perintah = 'status',
    [string]$Server = 'jarvis-vps',
    [string]$Branch = 'main',
    [switch]$Ngrok
)
$ErrorActionPreference = 'Stop'
$repo = Resolve-Path (Join-Path $PSScriptRoot '..\..\..')

function Baca-Env {
    $f = Join-Path $repo '.env'
    if (-not (Test-Path $f)) { throw ".env tidak ada di $repo" }
    $h = @{}
    foreach ($b in Get-Content $f -Encoding UTF8) {
        if ($b -match '^\s*([A-Z0-9_]+)\s*=\s*(.*)$') { $h[$Matches[1]] = $Matches[2].Trim().Trim('"', "'") }
    }
    $h
}

function Kirim-Env {
    $e = Baca-Env
    foreach ($k in 'HRM_DATABASE_URL', 'HRM_INTERNAL_JWT_SECRET', 'JWT_SECRET', 'HMAC_WEBHOOK_SECRET', 'NGROK_AUTHTOKEN', 'NGROK_DOMAIN') {
        if (-not $e[$k]) { throw "$k kosong di .env laptop" }
    }
    # Pemetaan sama dengan docker-compose.override.yml (hrm-api), minus alamat container mock.
    $peta = [ordered]@{
        DATABASE_URL          = $e.HRM_DATABASE_URL
        JWT_SECRET            = $e.HRM_INTERNAL_JWT_SECRET
        TELCONUSA_JWT_SECRET  = $e.JWT_SECRET
        TELCONUSA_HMAC_SECRET = $e.HMAC_WEBHOOK_SECRET
        TELCONUSA_JWT_MENIT   = $(if ($e.TELCONUSA_JWT_MENIT) { $e.TELCONUSA_JWT_MENIT } else { '60' })
        DEMO_PASSWORD         = $e.HRM_DEMO_PASSWORD
        DEMO                  = $(if ($e.DEMO) { $e.DEMO } else { '0' })
        HARI_DEMO             = $e.HARI_DEMO
        DEMO_PASSWORD_PUBLIK  = $(if ($e.DEMO_PASSWORD_PUBLIK) { $e.DEMO_PASSWORD_PUBLIK } else { '0' })
        OUTBOX_OTOMATIS       = '1'
        NGROK_DOMAIN          = $e.NGROK_DOMAIN
        NGROK_API_URL         = 'http://127.0.0.1:4040'
        PUBLIC_URL            = $e.HRM_PUBLIC_URL
        SERVER_LOKASI         = 'vps'
        CORS_ORIGINS          = 'http://localhost:3000,http://localhost:3001,http://localhost:3002,http://localhost:3003,http://localhost:3004,http://127.0.0.1:3000,http://127.0.0.1:3001,http://127.0.0.1:3002,http://127.0.0.1:3003,http://127.0.0.1:3004'
    }
    foreach ($m in 'CRM', 'SCM', 'FINANCE') {
        foreach ($p in 'CLIENT_SECRET', 'WEBHOOK_SECRET', 'HRM_CLIENT_SECRET_DI', 'KONTRAK') {
            if ($e["${p}_$m"]) { $peta["${p}_$m"] = $e["${p}_$m"] }
        }
    }
    $isi = ($peta.GetEnumerator() | Where-Object { $_.Value } | ForEach-Object { "$($_.Key)=$($_.Value)" }) -join "`n"
    $ngrok = @"
version: "3"
agent:
  authtoken: $($e.NGROK_AUTHTOKEN)
  web_addr: 127.0.0.1:4040
tunnels:
  hrm:
    proto: http
    addr: 127.0.0.1:8002
    domain: $($e.NGROK_DOMAIN -replace '^https://', '')
"@
    # Semua isi dikirim lewat stdin SSH sebagai skrip bash (heredoc ber-kutip, tanpa ekspansi),
    # jadi secret tidak muncul di argumen perintah atau daftar proses.
    $sh = @"
set -e
umask 077
mkdir -p /etc/hrm
cat > /etc/hrm/hrm.env <<'__HRM_ENV__'
$isi
__HRM_ENV__
cat > /etc/hrm/ngrok.yml <<'__HRM_NGROK__'
$($ngrok -replace "`r", '')
__HRM_NGROK__
chmod 640 /etc/hrm/hrm.env /etc/hrm/ngrok.yml
if id hrm >/dev/null 2>&1; then chown root:hrm /etc/hrm /etc/hrm/hrm.env /etc/hrm/ngrok.yml; chmod 750 /etc/hrm; fi
echo "hrm.env: `$(grep -c = /etc/hrm/hrm.env) variabel, ngrok.yml siap"
"@
    Kirim-Skrip $sh -Sudo
}

function Kirim-Skrip([string]$Skrip, [switch]$Sudo, [string]$Arg = '') {
    # PowerShell bisa menyisipkan BOM dan CRLF di pipa ke ssh; dibuang dulu di VPS sebelum masuk bash.
    $bash = if ($Sudo) { "sudo bash -s -- $Arg" } else { "bash -s -- $Arg" }
    $Skrip | ssh $Server "tr -d '\r' | sed '1s/^\xef\xbb\xbf//' | $bash"
    if ($LASTEXITCODE) { throw "Perintah di VPS gagal (exit $LASTEXITCODE)" }
}

function Jalankan-Setup {
    $skrip = Join-Path $PSScriptRoot 'setup-vps.sh'
    # Pakai versi skrip dari laptop, supaya setup pertama tidak bergantung pada branch yang sudah di-merge.
    Kirim-Skrip (Get-Content $skrip -Raw) -Sudo -Arg $Branch
}

switch ($Perintah) {
    'env' { Kirim-Env }
    'setup' { Jalankan-Setup }
    'update' { Jalankan-Setup }
    'status' {
        Kirim-Skrip @'
echo "service : $(systemctl is-active hrm-api) (api), $(systemctl is-active hrm-ngrok) (ngrok)"
curl -s -o /dev/null -w "health  : HTTP %{http_code}, %{time_total}s\n" http://127.0.0.1:8002/api/v1/health
echo "publik  : $(curl -s http://127.0.0.1:4040/api/tunnels | grep -o 'https://[^"]*' | head -1)"
echo "memori  : hrm-api $(systemctl show hrm-api -p MemoryCurrent --value | awk '{printf "%d", $1/1048576}') MB, VPS $(free -m | awk '/Mem/{print $3"/"$2}') MB"
'@
    }
    'log' {
        $u = if ($Ngrok) { 'hrm-ngrok' } else { 'hrm-api' }
        ssh $Server "sudo journalctl -u $u -n 50 --no-pager"
    }
    'restart' { Kirim-Skrip 'systemctl restart hrm-api hrm-ngrok; systemctl is-active hrm-api hrm-ngrok' -Sudo }
    'buka' {
        Write-Host 'Dashboard VPS: http://localhost:8002  (Ctrl+C untuk menutup tunnel)'
        Start-Process 'http://localhost:8002/masuk'
        ssh -N -L 8002:127.0.0.1:8002 $Server
    }
}
