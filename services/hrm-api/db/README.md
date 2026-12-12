# Database HRMS TelkoNusa di Supabase

## Urutan menjalankan

Buka Supabase, pilih **SQL Editor**, lalu jalankan file satu per satu sesuai urutan:

| File | Isi | Wajib? |
|---|---|---|
| `01_skema.sql` | 35 tabel di schema `hrm`, constraint, index | Ya |
| `02_aturan_dan_trigger.sql` | Pemisahan tugas, alur status payroll, kunci payroll setelah disetujui | Ya |
| `03_view_dan_fungsi.sql` | View dan fungsi untuk endpoint API, outbox event otomatis | Ya |
| `04_keamanan.sql` | Menutup schema `hrm` dari `anon` dan `authenticated`, menyalakan RLS di semua tabel | Ya |
| `05_data_master.sql` | Departemen, jabatan, area, shift, jenis cuti, komponen gaji, matriks approval | Ya |
| `06_data_contoh.sql` | Data karyawan contoh dan payroll Rina (EMP-0042) dari blueprint | Untuk demo saja |
| `07_event_tambahan.sql` | Hanya untuk database lama yang dibuat sebelum event `employee.updated` dan `leave.approved` ada. Aman dijalankan berulang | Sekali, di Supabase yang sudah jalan |
| `08_telconusa.sql` | Tabel untuk kontrak monorepo TelcoNusa: kode referral, pemakaian referral, tiket teknisi, rating teknisi. Aman dijalankan berulang | Sekali, sesudah 06 |
| `09_hapus_sertifikat.sql` | Menghapus tabel sertifikat dan disiplin dari database lama. Aman dijalankan berulang | Sekali, di Supabase yang sudah jalan |

Semua file sudah dites berurutan di PostgreSQL (PGlite). Hasil payroll Rina sama dengan
contoh blueprint: bruto 6.760.115, gaji bersih 6.432.209, total biaya perusahaan 7.374.515.

## Endpoint API dan query di belakangnya

| Endpoint HRM | Query |
|---|---|
| `GET /employees/{id}` | `select hrm.fn_json_karyawan(%s)` (bentuk JSON-nya sama dengan event `employee.*`) |
| `GET /employees/{id}/payee` (khusus Finance) | `select * from hrm.v_penerima_gaji where karyawan_id = %s` |
| `GET /employees/available?role=&area=&date=&shift=` | `select * from hrm.fn_karyawan_tersedia(%s, %s, %s, %s)` |
| `GET /employees/{id}/approvers?doc_type=&amount=` | `select * from hrm.fn_rantai_penyetuju(%s, %s, %s)` |
| `GET /departments` | `select * from hrm.v_departemen` |
| `GET /payroll-runs/{id}/summary` | `select * from hrm.v_ringkasan_payroll where kode_periode = %s` |
| `POST /payroll-runs/{id}/approval` | `insert into hrm.persetujuan_payroll (..., tahap = 'FINANCE', ...)`. Status periode berubah lewat trigger |

## Event keluar (outbox)

Trigger otomatis mengisi `hrm.catatan_event` (arah `KELUAR`, status `MENUNGGU`) untuk
`employee.hired`, `employee.updated`, `employee.offboarding`, `employee.terminated` (ke semua modul),
`leave.approved` (ke CRM), dan `payroll.approved` (ke Finance).
Worker outbox di API (`python cli.py kirim-event` dari folder `api/`) melakukan langkah berikut:

1. Ambil event: `select ... where arah='KELUAR' and status_proses='MENUNGGU' and (coba_lagi_pada is null or coba_lagi_pada <= now())`.
2. Kirim payload ke webhook modul tujuan, ditandatangani HMAC.
3. Kalau berhasil, ubah status menjadi `TERKIRIM`. Kalau gagal, tambah `jumlah_percobaan` dan coba lagi setelah 1, 5, lalu 15 menit. Setelah itu ubah status menjadi `DEAD_LETTER`.

Event masuk (mis. `payroll.paid`) dicatat dengan `event_id` dari pengirim sebagai PK.
Kalau event yang sama datang dua kali, insert akan bentrok, jadi event itu tidak diproses lagi.

## Gambar ERD

`gambar_erd.py` membaca `01_skema.sql` lalu menggambar ulang `../Dokumen/ERD HRM (revisi 2).pdf`.
Kalau skema diubah, jalankan perintah berikut supaya ERD tetap sama dengan database:

    py gambar_erd.py 01_skema.sql "../Dokumen/ERD HRM (revisi 2).pdf"
