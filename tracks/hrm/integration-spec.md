# Spesifikasi integrasi HRM (upstream `raphaeladikara/hrm-iak`)

Status: **terpasang** 2026-12-11. Kode, skema, compose, kontrak, dan CI sudah diubah di working
tree; status `LIVE` di `tracks/hrm.md` menunggu PR di-merge. Pemilik: Kelompok HRM. Dokumen ini
milik track HRM, bukan area bersama. Selisih antara rencana awal dan hasil akhir dicatat di
bagian 12.

Sumber implementasi: <https://github.com/raphaeladikara/hrm-iak>
Commit yang dipakai: `062e1d4b5017a0535ca0d04be886c1482be66c21` (2026-12-11 14:03 +07).

Repo itu sudah ditulis terhadap `contracts/openapi/hrm.yaml` di repo ini. Karena itu pekerjaannya
bukan menulis ulang HRM, melainkan memindahkan kode ke dalam repo, menyambungkan database dan
container, lalu menutup selisih kontrak dan event.

## 0. Ringkasan keputusan

| # | Keputusan | Alasan |
|---|---|---|
| 1 | Vendor `api/` upstream menjadi `services/hrm-api/` | Kontrak sudah cocok; menjalankannya dari luar repo memutus `docker compose up`, CI, dan demo satu perintah |
| 2 | Tambah layanan `postgres:16` di `docker-compose.yml` | Implementasi memakai fitur PostgreSQL (`jsonb`, `on conflict`, trigger plpgsql, `::timestamptz`); port ke MySQL = tulis ulang |
| 3 | Dashboard Jinja upstream menggantikan `apps/hrm-web` | Semua fitur karyawan/cuti/payroll ada di dashboard itu; `apps/hrm-web` hanya lima halaman kosong |
| 4 | Lingkup = kontrak + 7 kriteria penerimaan + permintaan SCM/Finance | Fitur rekrutmen/absensi tetap ada di dashboard, tidak dikontrakkan |
| 5 | Nama event baru tegas + jembatan event lama di sisi terima HRM | CRM hari ini masih mengirim `workorder.*`; HRM harus tetap bisa dipakai tanpa menunggu migrasi CRM |
| 6 | Kontrak login ditambah `401` (dan `404` untuk referral) | Implementasi sudah mengembalikan 401 untuk kredensial salah; 409 untuk akun nonaktif |
| 7 | CI menjalankan tes HRM dengan Postgres | Tanpa database, 83 dari 104 tes di-skip sehingga `LIVE` tidak jujur |
| 8 | `git subtree` + `tracks/hrm/integration-spec.md` + `GLOSSARY.md` | Upstream masih berubah; butuh jalur sinkronisasi yang jelas |

Perubahan pada `docker-compose.yml`, `.env.example`, `.github/`, `contracts/`, dan `mysql/init/`
adalah **area bersama** dan harus lewat PR terpisah yang disetujui empat track (lihat bagian 11).

## 1. Bukti yang sudah dijalankan

Dijalankan 2026-12-11 di repo ini setelah integrasi (PostgreSQL 16, stack compose penuh).

| Pemeriksaan | Hasil |
|---|---|
| `supabase/01..08.sql` di PostgreSQL 16 kosong | semua lolos, tanpa error |
| `pytest services/hrm-api/tests` dengan `TEST_DATABASE_URL` (DB baru) | **108 passed** |
| `pytest services/hrm-api/tests` tanpa database | 21 passed, **83 skipped** |
| `REQUIRE_HRM_DB=1` tanpa `TEST_DATABASE_URL` | gagal saat konfigurasi, bukan lolos |
| `POST /api/v1/auth/login` (sari, HR_MANAGER) | 200, `user{code,name,email,role,department,city_code}` |
| login dengan password salah | 401 `INVALID_CREDENTIALS` |
| `GET /api/v1/auth/me` | 200, bentuk sama dengan login |
| `GET /api/v1/employees/available?role=TECHNICIAN&city_code=JKT` token `svc:crm` | 200; `is_busy`, `open_tickets`, `kpi_score`, `shift_name` |
| endpoint yang sama dengan token pengguna biasa / scope salah | 403 |
| `GET /api/v1/employees/EMP-0042` | 200 `{employee_code, full_name, role, department_code, cost_center_code, city_code, status}`; kode tak dikenal 404 |
| `GET /api/v1/referrals/REF-EMP0047` (publik) | 200 `{code, employee_name, is_active}` tanpa angka pemakaian |
| `POST /api/v1/referrals` | 201; duplikat 409; karyawan non-sales 422 |
| `POST /internal/events` tanpa tanda tangan | 401 |
| `ticket.assigned` bertanda tangan | 200, `is_busy=true open_tickets=1`; `ticket.resolved` membebaskan |
| `referral.used`, `technician.rated` | 200; baris masuk; kiriman ulang `duplicate_ignored`; rating 9 → 422; karyawan tak dikenal → 422 |
| event dengan `source` di luar CRM/SCM/FINANCE | 422 |
| `employee.hired/updated/terminated/offboarding`, `leave.approved`, `payroll.approved` | trigger menulis envelope lengkap ke `hrm.catatan_event` |
| CRM order dengan kode referral → `hrm.pemakaian_referral` | baris tercatat `ORD-2026-000127`, `SUB-000004` |
| CRM assign → `is_busy=true`; complete → `is_busy=false` | lewat jembatan `workorder.assigned` / `kit.reconciled` |
| HRM approve `PAY-2026-11` → jurnal Finance | `PAYROLL PAY-2026-11` balance: debit 7.374.515 = kredit 7.374.515 |

## 2. Bentuk akhir di repo

```
services/hrm-api/
  main.py core/ integrasi_api/ modules/ web/ tests/
  db/01_skema.sql … 08_telconusa.sql      # dari upstream supabase/
  requirements.txt openapi.json
  Dockerfile
apps/hrm-web/                              # dihapus (service, bukan folder bersama)
tracks/hrm/integration-spec.md             # dokumen ini
```

`services/shared/` tidak dipakai HRM lagi: upstream membawa auth, outbox, dan penerima event
sendiri. Yang wajib sama hanyalah **secret** dan **bentuk pesan**, bukan kode.

## 3. Topologi runtime

| Layanan | Image | Port | Catatan |
|---|---|---|---|
| `postgres` | `postgres:16` | internal 5432 | database `telconusa_hrm`, schema `hrm` |
| `hrm-api` | `python:3.12-slim` | 8002 | API + dashboard di port yang sama |
| `hrm-web` | – | – | dihapus dari compose; port 3002 tidak dipakai lagi |

`hrm-api` tetap di 8002 supaya `HRM_API_URL_INTERNAL` dan seluruh pemanggil tidak berubah.

### 3.1 Layanan `postgres` (area bersama)

```yaml
  postgres:
    image: postgres:16
    container_name: telconusa-postgres
    restart: unless-stopped
    environment:
      POSTGRES_USER: telconusa
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-telconusa123}
      POSTGRES_DB: telconusa_hrm
    volumes:
      - postgres_hrm_data:/var/lib/postgresql/data
      - ./services/hrm-api/db:/docker-entrypoint-initdb.d:ro
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U telconusa -d telconusa_hrm"]
      interval: 5s
      timeout: 3s
      retries: 20
```

`volumes:` di akar compose ditambah `postgres_hrm_data:`.

Catatan: `/docker-entrypoint-initdb.d` hanya berjalan pada volume kosong. Untuk mengubah skema
sesudah demo pertama: `docker compose down -v` (hapus data) atau jalankan file SQL yang berubah
manual. `07` dan `08` idempoten, `01–06` tidak.

### 3.2 `hrm-api`

```yaml
  hrm-api:
    build: { context: ./services, dockerfile: hrm-api/Dockerfile }
    container_name: telconusa-hrm-api
    restart: unless-stopped
    ports: ["8002:8002"]
    environment:
      DATABASE_URL: postgresql://telconusa:${POSTGRES_PASSWORD:-telconusa123}@postgres:5432/telconusa_hrm
      JWT_SECRET: ${JWT_SECRET:?JWT_SECRET is required - run tools/setup-env.sh}
      TELCONUSA_JWT_SECRET: ${JWT_SECRET:?JWT_SECRET is required - run tools/setup-env.sh}
      TELCONUSA_HMAC_SECRET: ${HMAC_WEBHOOK_SECRET:?HMAC_WEBHOOK_SECRET is required - run tools/setup-env.sh}
      DEMO_PASSWORD: ${HRM_DEMO_PASSWORD:?HRM_DEMO_PASSWORD is required - run tools/setup-env.sh}
      OUTBOX_OTOMATIS: "1"
      WEBHOOK_URL_CRM: http://crm-api:8001/internal/events
      WEBHOOK_URL_SCM: http://scm-api:8003/internal/events
      WEBHOOK_URL_FINANCE: http://finance-api:8004/internal/events
      BASE_URL_CRM: http://crm-api:8001
      BASE_URL_SCM: http://scm-api:8003
      BASE_URL_FINANCE: http://finance-api:8004
      CORS_ORIGINS: http://localhost:3000,http://localhost:3001,http://localhost:3003,http://localhost:3004
      HARI_DEMO: ${HARI_DEMO:-}
    depends_on:
      postgres: { condition: service_healthy }
```

Tidak ada nilai bawaan untuk `JWT_SECRET`, `HMAC_WEBHOOK_SECRET`, atau `DEMO_PASSWORD`
(mengikuti aturan repo). `HRM_DEMO_PASSWORD` ditambahkan ke `.env.example` kosong dan diisi
`tools/setup-env.sh`.

`JWT_SECRET` dipakai dua kali dengan sengaja: `JWT_SECRET` untuk sesi dashboard, `TELCONUSA_JWT_SECRET`
untuk token layanan. Keduanya harus sama dengan secret monorepo supaya token yang dibuat HRM
diterima CRM/SCM/Finance, dan sebaliknya.

### 3.3 Dockerfile

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY hrm-api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY hrm-api/ .
ENV PYTHONPATH=/app
EXPOSE 8002
CMD ["sh", "-c", "python cli.py akun-demo && python cli.py akun-mitra && uvicorn main:create_app --factory --host 0.0.0.0 --port 8002"]
```

Seeding akun idempoten (melewati yang sudah ada) sehingga aman dijalankan setiap start.

## 4. Kontrak: kesesuaian per operasi

Semua operasi diverifikasi langsung, bukan hanya dibaca dari kode.

| Operasi kontrak | Implementasi | Status | Catatan |
|---|---|---|---|
| `POST /api/v1/auth/login` | `integrasi_api/telconusa.py:login` | ✅ | 401 kredensial salah, 429 setelah percobaan berulang, 403 karyawan nonaktif |
| `GET /api/v1/auth/me` | `integrasi_api/telconusa.py:saya` | ✅ | menerima semua role pengguna (kontrak mendaftar role; lebih longgar, tidak memutus) |
| `GET /api/v1/employees/available` | `integrasi_api/karyawan.py` → `telconusa.karyawan_tersedia` | ✅ | scope `employees:read`; `is_busy` dari `hrm.tugas_tiket` |
| `GET /api/v1/employees/{employee_code}` | `telconusa.detail_karyawan` | ✅ | 404 `EMPLOYEE_NOT_FOUND` |
| `GET /api/v1/referrals/{code}` | `telconusa.cek_referral` | ✅ | publik; `employee_code` ikut dikirim supaya CRM bisa mengisi `sales_employee_id` |
| `POST /api/v1/referrals` | `telconusa.buat_referral` | ✅ | role DIRECTOR/HR_MANAGER/HR_STAFF; 409 duplikat; 422 non-sales |
| `POST /internal/events` | `telconusa.terima_event` | ✅ | HMAC wajib; `event_id` ganda diabaikan |

Selisih kontrak yang harus diperbaiki (PR area bersama, `contracts/`):

1. `POST /auth/login`: tambahkan `401` (kredensial salah) dan `429` (pembatasan percobaan). `409` tetap untuk akun nonaktif.
2. `GET /referrals/{code}`: tambahkan `404`.
3. `POST /referrals`: tambahkan `422`.
4. Tidak ada perubahan bentuk respons.

## 5. Event

### 5.1 Masuk (CRM → HRM), envelope `shared/schemas.py`

| Event | Efek | Status |
|---|---|---|
| `ticket.assigned` | `hrm.tugas_tiket` `DITUGASKAN` → `is_busy=true` | ✅ |
| `ticket.resolved` | `hrm.tugas_tiket` `SELESAI` → teknisi bebas | ✅ |
| `referral.used` | baris `hrm.pemakaian_referral` | ✅ (konsumen), ❌ belum ada pengirim |
| `technician.rated` | `hrm.rating_teknisi`, satu rating per tiket | ✅, tetapi payload CRM belum sesuai (lihat 5.3) |
| `workorder.assigned`, `workorder.completed`, `kit.reconciled`, `ticket.created`, `subscription.terminated` | dicatat, tanpa efek | ✅ tidak menggagalkan |

Aturan yang sudah berlaku: signature `X-TelcoNusa-Signature` HMAC-SHA256 hex dari body mentah;
`event_id` ganda → `duplicate_ignored`; sumber hanya `crm`, `scm`, `finance`; `correlation_id`
diteruskan ke baris event.

### 5.2 Keluar (HRM → modul lain)

| Event | Tujuan | Payload (terverifikasi dari SQL trigger) |
|---|---|---|
| `employee.hired` | SEMUA | profil karyawan (`fn_json_karyawan`) |
| `employee.updated` | SEMUA | profil + `changed_fields` |
| `employee.terminated`, `employee.offboarding` | SEMUA | profil |
| `leave.approved` | CRM | `leave_id`, `employee_id`, `leave_type`, `start_date`, `end_date`, `days`, `half_day` |
| `payroll.approved` | FINANCE | `payroll_run_id`, `pay_date`, `currency`, `cost_centers[]` |

Outbox: tabel `hrm.catatan_event`, worker di proses API, ulang 1/5/15 menit, lalu `DEAD_LETTER`.
Alamat tujuan dari `WEBHOOK_URL_<MODUL>`; event tanpa alamat tetap `MENUNGGU`, tidak dihitung gagal.

**Dua tautan ini belum nyambung dan harus diperbaiki** (lihat 6 dan 11):

- `payroll.approved`: HRM mengirim `payroll_run_id/cost_centers[]`, Finance membaca
  `payroll_period/total_gross/total_bpjs_company/total_pph21/total_net`
  (`services/finance-api/app/main.py:412`). Akibatnya jurnal payroll tidak pernah terposting.
- `payroll.paid`: HRM sudah bisa menerima, Finance belum pernah mengirim.

### 5.3 Jembatan event lama (sisi terima HRM)

Sudah terpasang di `integrasi_api/event.py` sebagai handler tambahan, diuji
`services/hrm-api/tests/test_jembatan_legacy.py`. Tidak ada perubahan nama event di CRM.
Selain itu `services/shared/events.py` sekarang merutekan `kit.reconciled` ke HRM juga
(sebelumnya hanya SCM), karena CRM memakai event itu sebagai penanda selesai.

| Diterima | Dipetakan ke | Aturan |
|---|---|---|
| `workorder.assigned` | `ticket.assigned` | `ticket_code = work_order_code`; wajib `technician_employee_id` |
| `kit.reconciled` | `ticket.resolved` | `ticket_code = work_order_code`; teknisi diambil dari `hrm.tugas_tiket` yang sudah ada; tanpa baris → diabaikan |
| `technician.rated` | `technician.rated` | bila `ticket_code` kosong, pakai `work_order_code`; `rated_at` diisi `occurred_at` |
| `referral.used` | `referral.used` | tidak perlu jembatan: CRM sekarang mengirim event ini saat order dengan kode referral dibuat |

Aturan jembatan hanya untuk nama lama; nama kontrak tetap jalur utama dan menang bila keduanya tiba.

## 6. Yang harus diminta ke track lain

Ditulis sebagai PR ke `tracks/<track>.md` bagian **Requests**; HRM tidak mengedit folder mereka.

**CRM**

1. Kirim `ticket.assigned` `{ticket_code, technician_employee_id, subscription_code, city_code, assigned_by, assigned_at}` saat penugasan (hari ini `workorder.assigned`; jembatan HRM sudah menangani).
2. Kirim `ticket.resolved` `{ticket_code, technician_employee_id, type, subscription_code, resolved_at}` saat tiket selesai (hari ini `kit.reconciled`; jembatan HRM sudah menangani).
3. ~~Kirim `referral.used`~~ **selesai 2026-12-11**: CRM membuat baris `Subscription` (`SUB-...`, status `PENDING`) di alur order dan mengirim `referral.used` bila kode referral valid.
4. `technician.rated` wajib memuat `ticket_code` dan `rated_at` (kontrak `contracts/events/technician.rated.schema.json`); jembatan HRM menerima `work_order_code` sampai CRM pindah.

**Finance**

5. Kirim `payroll.paid` `{payroll_run_id, payments:[{employee_id, status, payment_ref, paid_at, reason}]}` setelah transfer gaji (skema `status` = `PAID|FAILED`).
6. ~~Sepakati bentuk `payroll.approved`~~ **selesai 2026-12-11**: HRM sekarang mengirim `payroll_period/total_gross/total_bpjs_company/total_pph21/total_net` di samping `cost_centers[]`; Finance memposting jurnal PAYROLL tanpa diubah.
7. Deklarasikan `payroll.approved` dan `payroll.paid` di `contracts/events/` (belum dikerjakan; di luar kontrak baseline).

**SCM** — tidak ada permintaan baru. Permintaan 2026-12-02 sudah terpenuhi: `dewi` (EMP-0008,
`PROCUREMENT_STAFF`) dan `wulan` (EMP-0048, `WAREHOUSE_STAFF`), departemen `DEP-SCM`.

## 7. Akun dan data demo

| Akun | Karyawan | Role JWT | Login |
|---|---|---|---|
| `sari` | EMP-0002 | HR_MANAGER, ADMIN_SISTEM | dashboard HRM |
| `lina` | EMP-0010 | HR_STAFF | dashboard HRM |
| `dimas` | EMP-0003 | PAYROLL_STAFF | dashboard HRM |
| `teguh` | EMP-0007 | CRM_MANAGER | crm-web, dashboard |
| `rina` | EMP-0042 | TECHNICIAN | crm-web, dashboard |
| `hendra` | EMP-0001 | DIRECTOR | semua aplikasi internal |
| `maya` | EMP-0004 | FINANCE_MANAGER | finance-web |
| `agus` | EMP-0006 | SCM_MANAGER | scm-web |
| `dewi` | EMP-0008 | PROCUREMENT_STAFF | scm-web |
| `wulan` | EMP-0048 | WAREHOUSE_STAFF | scm-web |
| `nadia` | EMP-0046 | CS_AGENT | crm-web |

Semua memakai `HRM_DEMO_PASSWORD` dari `.env` (dibuat `tools/setup-env.sh`). `fajar` (EMP-0005) berstatus `RESIGNED`; login ditolak 403 —
dipakai sebagai kasus uji negatif.

Jadwal shift di seed hanya 2026-11-24…27. Tanpa `HARI_DEMO` di rentang itu `shift_name` selalu
`OFF`. Untuk demo: `HARI_DEMO=2026-11-24`.

## 8. Rencana verifikasi

### 8.1 Tes otomatis (dipindahkan apa adanya)

- `services/hrm-api/tests/` = `api/tests/` upstream (104 tes) + `test_jembatan_legacy.py` (4 tes) = 108 tes dengan database.
- Tes memutasi data dan mengasumsikan basis data baru; CI membuat DB kosong setiap run, jadi jangan jalankan dua kali pada DB yang sama.
- `conftest.py` diubah: bila `REQUIRE_HRM_DB=1` dan `TEST_DATABASE_URL` kosong → **gagal**, bukan skip.
- CI: job `tests` mendapat service `postgres:16`, menjalankan `services/hrm-api/db/01..08.sql`,
  lalu `pytest services/hrm-api/tests` dengan `TEST_DATABASE_URL` dan `REQUIRE_HRM_DB=1`.

### 8.2 Matriks konektivitas ERP (yang diminta: "semua terhubung")

| # | Tautan | Verifikasi | Kondisi hari ini |
|---|---|---|---|
| 1 | CRM → Finance `order.confirmed` | order → invoice | ✅ jalan |
| 2 | Finance → CRM `invoice.issued/paid` | status order | ✅ jalan |
| 3 | CRM → HRM `ticket.assigned` | `is_busy` | ⚠ hanya lewat jembatan `workorder.assigned` |
| 4 | CRM → HRM `ticket.resolved` | teknisi bebas | ⚠ hanya lewat jembatan `kit.reconciled` |
| 5 | CRM → HRM `technician.rated` | rating tersimpan | ✅ lewat jembatan (`work_order_code`) |
| 6 | CRM → HRM `referral.used` | roster referral | ✅ CRM mengirim, HRM mencatat |
| 7 | HRM → Finance `payroll.approved` | jurnal payroll | ✅ total cocok, jurnal balance |
| 8 | Finance → HRM `payroll.paid` | slip gaji | ❌ tidak ada pengirim |
| 9 | HRM login untuk crm/scm/finance-web | sesi internal | ✅ jalan |
| 10 | CRM → SCM `ticket.created/assigned/items_reported` | permintaan barang | ✅ CRM mengirim event kontrak, SCM memproses |
| 11 | SCM → CRM `stockrequest.*/stock.*` | status material tiket | ✅ `materials_status` berpindah READY → ISSUED → RETURNED |
| 12 | SCM → Finance `po.approved/goods.received` | jurnal | ⚠ SCM sudah mengirim; Finance belum punya konsumen |

Baris 1–9 dapat diuji sekarang: jalankan `mysql`, `postgres`, `hrm-api`, `crm-api`, `finance-api`,
lalu skrip `tools/send_fixture.py` untuk event yang belum punya pengirim. Baris 10–12 dicatat
sebagai ketergantungan track lain dan tidak menghalangi status `LIVE` HRM.

### 8.3 Pemeriksaan manual setelah pasang

```bash
tools/setup-env.sh                                   # JWT_SECRET, HMAC_WEBHOOK_SECRET, HRM_DEMO_PASSWORD
docker compose up -d --build postgres hrm-api
curl -s localhost:8002/api/v1/health                 # {"status":"ok","module":"hrm","database":"ok"}
curl -s -X POST localhost:8002/api/v1/auth/login \
  -H 'content-type: application/json' \
  -d '{"email":"sari@telkonusa.test","password":"telconusa123"}'
```

Log masuk dashboard `http://localhost:8002/` (atau `http://localhost:3002/login`) dengan `sari` /
nilai `HRM_DEMO_PASSWORD` di `.env`; halaman
Karyawan, Cuti, Payroll, dan Integrasi harus terbuka.

## 9. Kriteria `LIVE` untuk track HRM

Satu `provided` baru berstatus `LIVE` hanya bila:

1. Tes dengan path nyata lulus di CI, bukan skip.
2. Endpoint menjawab `contracts/openapi/hrm.yaml` yang sudah diperbaiki (bagian 4).
3. Event yang dikonsumsi terbukti mengubah data (matriks 8.2 baris 3–6).
4. `python tools/check_contracts.py` lolos setelah front matter `tracks/hrm.md` diperbarui.

## 10. Pembagian PR

| PR | Pemilik | Isi | Status |
|---|---|---|---|
| A | HRM | vendor `services/hrm-api`, `db/`, `tests/`, Dockerfile, jembatan event, `tracks/hrm.md` | ✅ di working tree |
| B | Area bersama | `docker-compose.yml` (postgres + hrm-api), `.env.example` + `tools/setup-env.sh` (`HRM_DEMO_PASSWORD`), `.github/workflows/ci.yml` (postgres), `services/shared/events.py` (rute `kit.reconciled`) | ✅ di working tree |
| C | Area bersama | `contracts/openapi/hrm.yaml` (401/429/404/422, `employee_code`) | ✅ di working tree |
| D | CRM | `referral.used` + baris `Subscription` di alur order | ✅ di working tree |
| E | Finance | `payroll.paid` (masih belum ada) + deklarasi kontrak payroll | ❌ tersisa |

PR B tidak bisa merge tanpa persetujuan empat track; A boleh jalan lebih dulu dengan
`DATABASE_URL` Supabase sementara di `.env` lokal.

## 11. Risiko

| Risiko | Dampak | Mitigasi |
|---|---|---|
| Volume Postgres lama tidak menjalankan `01–08` | API 500 saat start | dokumentasikan `down -v`; healthcheck + pesan `cek-db` sudah ada |
| Upstream berubah harian | konflik saat `git subtree pull` | pin commit; tarik hanya saat rencana integrasi; tes 104 jadi gerbang |
| Upstream tanpa LICENSE | status hukum pemakaian tidak jelas | minta izin tertulis pemilik repo sebelum merge ke `main` |
| Dua mesin database (MySQL + PostgreSQL) | operasional demo lebih berat | ADR-0001 mencatat alasan; MySQL `telconusa_hrm` dibiarkan tidak dipakai, penghapusan terpisah |
| `employee.*` dikirim ke konsumen yang belum ada | event menumpuk `MENUNGGU` | tidak berbahaya; `WEBHOOK_URL` hanya diisi untuk modul yang hidup |
| Dashboard butuh `DEMO_PASSWORD` | akun tidak bisa login | blok `:?` di compose; `setup-env.sh` mengisi |
| Token HRM lebih panjang (480 menit) dari monorepo | sesi internal hidup lebih lama | set `TELCONUSA_JWT_MENIT=60` agar setara |

## 12. Selisih dari rencana awal

| Rencana | Hasil |
|---|---|
| `git subtree` | salinan vendor dengan commit dipin + `services/hrm-api/UPSTREAM.md` (rsync); subtree tidak dipakai karena hanya `api/` dan `supabase/` yang masuk, bukan seluruh repo |
| `apps/hrm-web` dihapus, port 3002 hilang | `hrm-api` juga dipublikasikan di 3002 dan `/login` dialihkan ke `/masuk`, supaya tautan aplikasi divisi tetap hidup tanpa mengedit track lain |
| Skema Postgres lewat init container | `/docker-entrypoint-initdb.d` pada volume kosong; mengubah skema = `docker compose down -v` atau jalankan SQL manual |
| `payroll.approved` diubah di Finance | diubah di pengirim HRM (superset), Finance tidak disentuh |
| Tes HRM 104 | 108 (4 tes jembatan event lama) |
