# API HRM TelkoNusa (FastAPI + Supabase + ngrok)

> **Sekarang HRM berjalan 24 jam di VPS**, bukan di laptop. Cara memasang, memperbarui, dan melihat log ada di
> [`deploy/README.md`](deploy/README.md). Bagian di bawah ini (jalankan.ps1 di laptop) berasal dari repo lama
> `hrm-iak` dan hanya relevan untuk sejarahnya.

Kerangka API yang menghubungkan HRM dengan CRM, SCM, dan Finance sesuai Blueprint Integrasi.
Penjelasan untuk kelompok lain ada di `../Dokumen/Rancangan Integrasi HRM.pdf` (ringkas) dan
`../Dokumen/Panduan Integrasi HRM.pdf` (rinci).

API dijalankan di laptop salah satu anggota, lalu dibuka ke internet lewat ngrok supaya kelompok
lain bisa memanggilnya. Database tetap di Supabase, jadi data tidak hilang walaupun laptop mati.
Worker pengirim event ikut berjalan di dalam proses API, jadi cukup satu perintah.

## Persiapan (sekali saja)

1. Jalankan `../supabase/01` sampai `05` di SQL Editor Supabase (`06` hanya untuk demo).
2. Salin `.env.example` menjadi `.env`, lalu isi minimal `DATABASE_URL` dan `JWT_SECRET`.
   `DATABASE_URL` diambil dari Supabase > Connect > Transaction pooler (port 6543).
3. Pasang ngrok dan sambungkan ke akun gratis (daftar di ngrok.com, ambil authtoken di dashboard):

```powershell
winget install ngrok.ngrok
ngrok config add-authtoken <TOKEN>
```

   Akun gratis ngrok mendapat satu domain tetap (lihat menu Domains di dashboard). Tulis domain itu
   di `.env` sebagai `NGROK_DOMAIN`, supaya alamat yang dibagikan ke kelompok lain tidak berubah.

## Menjalankan

```powershell
.\jalankan.ps1
```

Skrip ini membuat `.venv` kalau belum ada, menyalakan API di port 5000, menunggu sampai
`/api/v1/health` menjawab, lalu membuka tunnel ngrok. Selama skrip berjalan, laptop tidak akan
sleep. Tekan Ctrl+C untuk mematikan API dan ngrok sekaligus.

Alamat publik muncul di baris `Forwarding` ngrok, bentuknya `https://<domain>.ngrok-free.dev`.
Bagikan alamat ini ke kelompok lain. Dokumentasinya ada di `/docs`.

Kalau hanya ingin mencoba di laptop sendiri tanpa ngrok:

```powershell
.\jalankan.ps1 -Lokal
```

Lalu buka `http://127.0.0.1:5000/docs`.

Kalau PowerShell menolak menjalankan skrip, izinkan sekali untuk akun sendiri:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Hal yang perlu diingat:

- Kelompok lain hanya bisa memanggil API selama laptop menyala dan `jalankan.ps1` berjalan.
  Sebelum demo, nyalakan dulu dan buka `/api/v1/health` lewat alamat ngrok.
- Event keluar yang belum terkirim tetap tersimpan di `catatan_event` dan dikirim begitu API
  menyala lagi. Event dari kelompok lain yang datang saat API mati dikirim ulang oleh pengirimnya.
- Port 5432 Supabase sering diblokir jaringan kampus. Pakai port 6543.
- Supabase gratis mem-pause project yang seminggu tidak dipakai. Buka project-nya beberapa hari
  sebelum demo.

## Dashboard web

Dashboard dibuka di alamat yang sama dengan API: `http://127.0.0.1:5000/` di laptop, atau alamat
ngrok untuk orang lain. `/api/v1/...` tetap untuk kelompok lain, halaman lain untuk staf HR dan karyawan.
Tampilannya dirancang untuk desktop. Font memakai font bawaan sistem (Segoe UI di Windows, SF Pro di
Mac), sama seperti Notion, jadi tidak ada file font yang perlu diunduh.

Akun pertama:

```powershell
.venv\Scripts\python cli.py buat-akun EMP-0002 sari --peran KARYAWAN,MANAJER_HR
.venv\Scripts\python cli.py akun-demo    # 5 akun demo, password dari DEMO_PASSWORD
```

Selebihnya akun dibuat dari halaman Akun & peran.

### Menambah halaman modul

1. Di `web/menu.py`, cari entri menu modulnya dan kosongkan `rencana` (atau tambah entri baru).
2. Buat folder `modules/<fitur>/` berisi `__init__.py`, `services.py` (kueri SQL), `router.py` (halaman),
   dan `schemas.py` kalau ada nilai tetap atau model Pydantic:

   ```python
   # modules/<fitur>/router.py
   from fastapi import APIRouter, Depends, Request

   from web.akses import butuh_menu
   from web.tampilan import render

   from . import services

   router = APIRouter(include_in_schema=False)

   @router.get("/cuti-saya")
   def cuti_saya(request: Request, p=Depends(butuh_menu("cuti_saya"))):
       return render(request, "cuti/saya.html", aktif="cuti_saya", data=services.ambil_data(p.karyawan_id))
   ```

3. Daftarkan router-nya di `pasang_web()` (`web/__init__.py`), sebelum `placeholder`.
4. Buat template di `web/templates/<fitur>/` yang diawali `{% extends "dasar.html" %}` lalu
   `{% import "_komponen.html" as k %}`, dan pakai makro `k.pil`, `k.av`, `k.strip`, `k.kosong`, `k.kartu_h`.
5. Form POST wajib membawa `<input type="hidden" name="csrf" value="{{ csrf }}">` dan route-nya
   memanggil `cek_csrf(request, csrf)`. Setelah berhasil, kembalikan `alihkan(url, "pesan toast")`.

## Struktur folder

```
api/
  main.py              create_app(): API integrasi + dashboard dalam satu FastAPI
  cli.py               perintah di luar server (buat akun, kirim event, ekspor OpenAPI)
  jalankan.ps1         menyalakan API dan tunnel ngrok
  openapi.json         kontrak API HRM untuk repo OpenAPI bersama
  core/                dipakai semua modul
    config.py          baca .env
    db.py              pool koneksi PostgreSQL (Supabase)
    errors.py          format galat API dan GagalPutus untuk aturan bisnis
    keamanan.py        cek JWT + scope, tanda tangan HMAC webhook
    sesi.py            hash password (Argon2), token sesi dashboard, pembatas login
    waktu.py           zona waktu WIB
  integrasi_api/       endpoint /api/v1 untuk CRM, SCM, Finance
    router.py          gabungan semua endpoint + /health
    schemas.py         bentuk request dan response (Pydantic), sumber /docs
    token.py           POST /auth/token
    karyawan.py        /employees/..., /departments, /attendance
    payroll.py         /payroll-runs/{id}/summary, /payroll-runs/{id}/approval
    event.py           POST /events (webhook masuk, cek HMAC, anti dobel)
  modules/             fitur dashboard, satu folder per fitur
    auth/              masuk dan keluar
    akun/              akun & peran
    beranda/           beranda tiap peran, angka penanda menu
    karyawan/          tambah karyawan langsung, data karyawan, kontrak, offboarding
    rekrutmen/         pelamar, seleksi, terima jadi karyawan, onboarding
    absensi/           absensi saya, jadwal, kehadiran tim, shift, koreksi
    cuti/              cuti & lembur, saldo cuti
    kinerja/           KPI karyawan dan kinerja saya
    master/            data master: departemen, jabatan (tunjangan), area kerja
    persetujuan/       persetujuan atasan dan keputusan Manajer HR
    payroll/           periode, slip, komponen; hitung.py (mesin hitung), finance.py (tarik data Finance)
    integrasi/         log event; outbox.py (kirim event), klien.py (panggil API kelompok lain)
  web/                 kerangka dashboard
    __init__.py        pasang semua router modul
    akses.py           cek login, peran, dan CSRF
    menu.py            daftar menu per peran
    tampilan.py        render template dan format angka/tanggal
    templates/         HTML (Jinja2)
    static/            CSS dan JS
  scripts/uji_lokal.py menjalankan tes dengan PostgreSQL sementara
  tests/
```

Isi tiap folder `modules/<fitur>/`: `router.py` berisi route halaman, `services.py` berisi kueri SQL,
`schemas.py` berisi nilai tetap (status, tahap, pilihan), dan `models.py` hanya ada di modul yang
punya struktur data sendiri (`auth`). Skema tabel tetap di `../supabase/*.sql`, tidak memakai ORM.

Kalau ada endpoint yang diubah, perbarui `openapi.json` dengan:

```powershell
.venv\Scripts\python cli.py ekspor-openapi openapi.json
```

## Tes

```powershell
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python scripts\uji_lokal.py
```

Tes memakai PostgreSQL sementara yang diisi `supabase/01-06`, jadi Supabase asli tidak tersentuh.
Hasil saat ini: 90 tes lolos.
