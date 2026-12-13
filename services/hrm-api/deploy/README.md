# HRM di VPS

Sejak 2026-12-13 API dan dashboard HRM berjalan 24 jam di VPS, bukan di laptop. Alamat untuk kelompok
lain tidak berubah: `https://explore-gauze-overlord.ngrok-free.dev`. Selama VPS menyala, HRM bisa dipanggil
walaupun semua laptop anggota mati.

## Susunannya

```
kelompok lain ──https──> ngrok cloud ──(koneksi keluar dari VPS)──> hrm-ngrok.service
                                                                        │
                                                         127.0.0.1:8002 ▼
                                                                  hrm-api.service ──> Supabase (schema hrm)
                                                                        │
                                              outbox tiap 10 detik ─────┴──> webhook CRM / SCM / Finance
```

| Bagian | Di VPS | Keterangan |
|---|---|---|
| Kode | `/opt/hrm/repo` | clone `mirzamhy/telconusa`, sparse: hanya `services/hrm-api` |
| Python | `/opt/hrm/venv` | dibuat dari `requirements.txt`, dipasang ulang kalau file itu berubah |
| Konfigurasi | `/etc/hrm/hrm.env`, `/etc/hrm/ngrok.yml` | dibuat dari `.env` laptop oleh `vps.ps1 env`, mode 640, pemilik `root:hrm` |
| `hrm-api.service` | `127.0.0.1:8002` | user sistem `hrm`, `MemoryMax=450M`, tidak bisa membaca folder home mana pun, restart otomatis |
| `hrm-ngrok.service` | agen ngrok | domain tetap ngrok ke `127.0.0.1:8002`; API agen di `127.0.0.1:4040` dibaca halaman Koneksi |
| Database | Supabase | sama seperti sebelumnya; karena HRM selalu jalan, project Supabase tidak akan di-pause |

Tidak ada port yang dibuka di firewall VPS. ngrok hanya membuat koneksi keluar, jadi firewall Tencent dan
`ufw` tetap seperti semula (hanya SSH, Tailscale, Syncthing).

Isi `hrm.env` dipetakan dari `.env` monorepo, sama seperti `docker-compose.override.yml` dulu:

| Di VPS | Dari `.env` laptop |
|---|---|
| `DATABASE_URL` | `HRM_DATABASE_URL` |
| `JWT_SECRET` (sesi dashboard, rahasia HRM saja) | `HRM_INTERNAL_JWT_SECRET` |
| `TELCONUSA_JWT_SECRET`, `TELCONUSA_HMAC_SECRET` (bersama semua kelompok) | `JWT_SECRET`, `HMAC_WEBHOOK_SECRET` |
| `DEMO_PASSWORD`, `DEMO`, `HARI_DEMO` | `HRM_DEMO_PASSWORD`, `DEMO`, `HARI_DEMO` |
| `CLIENT_SECRET_*`, `WEBHOOK_SECRET_*` | sama |
| `NGROK_DOMAIN`; authtoken masuk ke `ngrok.yml` | `NGROK_DOMAIN`, `NGROK_AUTHTOKEN` |
| `SERVER_LOKASI=vps`, `OUTBOX_OTOMATIS=1` | tetap |
| `PUBLIC_URL` (opsional, lihat bawah) | `HRM_PUBLIC_URL` |

Alamat CRM, SCM, dan Finance tidak ada di `.env`. Isinya diambil dari tabel `hrm.service_endpoints`, yang
diisi lewat halaman **Koneksi modul**. Mengubahnya tidak perlu restart.

## Perintah dari laptop

Jalankan dari folder `services/hrm-api/deploy` di PowerShell. Butuh alias SSH `jarvis-vps` (sudah ada di
`~/.ssh/config`). Kalau PowerShell menolak skrip, pakai `powershell -ExecutionPolicy Bypass -File .\vps.ps1 ...`.

| Perintah | Untuk |
|---|---|
| `.\vps.ps1 status` | service aktif atau tidak, health, alamat publik, pemakaian RAM |
| `.\vps.ps1 log` / `.\vps.ps1 log -Ngrok` | 50 baris log terakhir |
| `.\vps.ps1 restart` | restart API dan tunnel |
| `.\vps.ps1 update` | tarik kode terbaru dari GitHub (branch `main`), pasang paket kalau berubah, restart |
| `.\vps.ps1 env` lalu `.\vps.ps1 restart` | setelah mengubah secret di `.env` laptop |
| `.\vps.ps1 buka` | tunnel SSH: dashboard VPS di `http://localhost:8002`; password demo tampil karena host-nya localhost |

Setup dari nol di VPS lain: `.\vps.ps1 env -Server alias-ssh`, lalu `.\vps.ps1 setup -Server alias-ssh`.
`setup-vps.sh` aman diulang.

## Laptop

Laptop tidak lagi menjalankan HRM untuk kelompok lain. Untuk mencoba perubahan kode sebelum di-push:

```powershell
docker compose up --build hrm-api
```

`docker-compose.override.yml` (lokal, tidak di-commit) mematikan outbox dan tidak menyalakan ngrok, karena
database-nya sama dengan VPS. Jangan menyalakan ngrok dengan domain yang sama dari laptop selama VPS jalan:
dua agen akan saling rebut domain.

## Kalau mau tanpa ngrok (domain sendiri)

ngrok gratis punya batas permintaan bulanan dan halaman peringatan untuk browser (karena itu semua pemanggil
mengirim `ngrok-skip-browser-warning: 1`). Kalau nanti ingin alamat VPS langsung:

1. Buka port 80 dan 443 di firewall Lighthouse (konsol Tencent) dan `sudo ufw allow 80,443/tcp`.
2. Caddy sudah terpasang di VPS. Isi `/etc/caddy/Caddyfile`:
   ```
   hrm.43-173-50-11.sslip.io {
       reverse_proxy 127.0.0.1:8002
   }
   ```
   lalu `sudo systemctl enable --now caddy`. Sertifikat HTTPS dibuat otomatis.
3. Tambah `HRM_PUBLIC_URL=https://hrm.43-173-50-11.sslip.io` di `.env` laptop, `.\vps.ps1 env`,
   `.\vps.ps1 restart`. Halaman Koneksi langsung menampilkan alamat itu.
4. Kirim alamat baru ke CRM, SCM, Finance. Tunnel ngrok boleh tetap jalan sampai semua kelompok pindah.

## Antar kelompok

Koneksi HRM ke kelompok lain hanya awet kalau kedua sisi awet. Yang sekarang tersimpan di Koneksi modul:
CRM lewat `trycloudflare.com` (quick tunnel, alamatnya acak dan berganti setiap restart) dan SCM lewat ngrok
tanpa domain tetap (juga berganti). Jadi yang paling berpengaruh adalah alamat mereka, bukan server HRM.

Urutan saran untuk tiap kelompok, dari yang paling awet:

1. **Server sendiri yang selalu menyala** (VPS, atau layanan gratis seperti Render/Railway/Fly) dengan alamat
   HTTPS tetap. Dari sini koneksi HRM ↔ mereka tidak putus selama kedua server menyala.
2. **Masih di laptop**: minimal pakai domain tetap ngrok gratis (satu domain per akun, `--url=...`), atau
   Cloudflare named tunnel. Alamat tidak berubah, tapi tetap putus saat laptop mati atau sleep.
3. Hindari quick tunnel (`trycloudflare.com`, ngrok tanpa domain): setiap restart alamat berganti dan harus
   diisi ulang di halaman Koneksi.

Kesepakatan yang perlu sama di semua kelompok:

| Hal | Kesepakatan |
|---|---|
| Alamat | satu base URL HTTPS per kelompok, tetap; dicatat di satu tempat bersama (mis. `tracks/STATUS.md` atau pesan tersemat di grup) |
| Health | `GET /health` atau `GET /api/v1/health` menjawab 200, supaya halaman Koneksi bisa mengecek |
| Event | `POST {base}/internal/events` dengan tanda tangan HMAC dari `HMAC_WEBHOOK_SECRET` bersama |
| Panggilan API | token layanan dari `JWT_SECRET` bersama; jangan pernah kirim secret lewat grup umum |
| Kode | ambil kode kelompok lain dari GitHub `mirzamhy/telconusa` (lihat bawah), tidak perlu dijalankan di laptop |
| Event yang gagal | HRM menyimpan event di outbox dan mengirim ulang saat tujuan hidup lagi; kelompok lain sebaiknya sama |

## Melihat kode kelompok lain tanpa clone

Checkout laptop ini sparse: hanya `services/hrm-api`, `contracts`, `docs`, `tools`, `tracks/hrm`, `.github`.
Kode CRM, SCM, Finance tetap ada di Git, hanya tidak dikeluarkan ke folder. Cara membacanya:

```powershell
git fetch origin
git show origin/main:services/crm-api/app/main.py      # satu file
git log --oneline origin/main -- services/finance-api   # riwayat
gh browse services/scm-api --repo mirzamhy/telconusa    # di browser
```

Kalau suatu saat perlu ikut mengubah folder kelompok lain: `git sparse-checkout add services/crm-api`.
Kembali ke HRM saja: `git sparse-checkout set --cone services/hrm-api contracts tracks/hrm docs tools .github`.
