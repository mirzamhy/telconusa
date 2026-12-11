-- HRMS PT TelkoNusa Digital - skema database (PostgreSQL / Supabase)
-- File 1 dari 6. Jalankan berurutan: 01 -> 06.
--
-- Aturan yang dipakai di seluruh file:
--   * Semua tabel ada di schema "hrm", bukan "public", supaya tidak
--     otomatis terbuka lewat REST API bawaan Supabase.
--   * Uang disimpan sebagai BIGINT rupiah bulat (sesuai blueprint).
--   * Waktu disimpan sebagai TIMESTAMPTZ; API mengirimnya dalam +07:00.
--   * Modul lain (CRM, SCM, Finance) TIDAK punya foreign key ke sini.
--     Nomor dari modul lain (TKT-..., COM-..., jurnal) disimpan sebagai TEXT.

create schema if not exists hrm;
set search_path to hrm, public;

-- 01 DATA INDUK, AKSES & SIKLUS KARYAWAN

create table hrm.departemen (
  departemen_id integer generated always as identity primary key,
  kode text not null unique check (kode ~ '^DEP-[0-9]{2}$'),
  kode_pusat_biaya text not null unique,
  nama_departemen text not null
);

create table hrm.jabatan (
  jabatan_id integer generated always as identity primary key,
  kode text not null unique check (kode ~ '^POS-[0-9]{2}$'),
  departemen_id integer not null references hrm.departemen (departemen_id),
  nama_jabatan text not null unique,
  kelompok_kerja text not null check (kelompok_kerja in ('KANTOR','TEKNISI','SUPPORT','GUDANG')),
  tunjangan_jabatan bigint not null default 0 check (tunjangan_jabatan >= 0)
);

create table hrm.area_kerja (
  area_id integer generated always as identity primary key,
  kode text not null unique,
  nama_area text not null,
  kota text not null,
  jenis_lokasi text not null check (jenis_lokasi in ('KANTOR','GUDANG','AREA_LAYANAN')),
  latitude double precision not null check (latitude between -90 and 90),
  longitude double precision not null check (longitude between -180 and 180),
  radius_meter integer not null default 200 check (radius_meter > 0)
);

create table hrm.pelamar (
  pelamar_id integer generated always as identity primary key,
  jabatan_id integer not null references hrm.jabatan (jabatan_id),
  nama_lengkap text not null,
  email text not null,
  no_telepon text null,
  tgl_melamar date not null default current_date,
  status_lamaran text not null default 'BARU' check (status_lamaran in ('BARU','SELEKSI','DITAWARI','DITERIMA','DITOLAK','MUNDUR'))
);

create table hrm.seleksi_pelamar (
  seleksi_id integer generated always as identity primary key,
  pelamar_id integer not null references hrm.pelamar (pelamar_id),
  tahap_seleksi text not null check (tahap_seleksi in ('BERKAS','TES','WAWANCARA','PENAWARAN')),
  tgl_seleksi date not null,
  hasil_seleksi text not null default 'MENUNGGU' check (hasil_seleksi in ('MENUNGGU','LULUS','TIDAK_LULUS')),
  catatan text null,
  unique (pelamar_id, tahap_seleksi)
);

create table hrm.karyawan (
  karyawan_id text primary key check (karyawan_id ~ '^EMP-[0-9]{4}$'),
  nik text null unique check (nik ~ '^[0-9]{16}$'),
  nama_lengkap text not null,
  jabatan_id integer not null references hrm.jabatan (jabatan_id),
  area_id integer null references hrm.area_kerja (area_id),
  atasan_id text null references hrm.karyawan (karyawan_id),
  pelamar_id integer null unique references hrm.pelamar (pelamar_id),
  email_kantor text null unique,
  no_telepon text null,
  tgl_masuk date not null,
  tgl_keluar date null,
  status_kerja text not null default 'ONBOARDING' check (status_kerja in ('ONBOARDING','PROBATION','AKTIF','SUSPENDED','RESIGNED','TERMINATED')),
  gaji_pokok bigint not null check (gaji_pokok >= 0),
  npwp text null,
  status_ptkp text null check (status_ptkp in ('TK/0','TK/1','TK/2','TK/3','K/0','K/1','K/2','K/3')),
  no_bpjs_kesehatan text null,
  no_bpjs_ketenagakerjaan text null,
  nama_bank text null,
  nomor_rekening text null,
  foto_profil_url text null,
  dibuat_pada timestamptz not null default now(),
  check (atasan_id is null or atasan_id <> karyawan_id),
  check (tgl_keluar is null or tgl_keluar >= tgl_masuk)
);

create table hrm.kontrak_kerja (
  kontrak_id integer generated always as identity primary key,
  karyawan_id text not null references hrm.karyawan (karyawan_id),
  jenis_kontrak text not null check (jenis_kontrak in ('PROBATION','PKWT','PKWTT')),
  tgl_mulai date not null,
  tgl_akhir date null,
  dokumen_url text null,
  disetujui_oleh_id text null references hrm.karyawan (karyawan_id),
  check (tgl_akhir is null or tgl_akhir >= tgl_mulai),
  check (disetujui_oleh_id is null or disetujui_oleh_id <> karyawan_id)
);

create table hrm.onboarding (
  onboarding_id integer generated always as identity primary key,
  karyawan_id text not null unique references hrm.karyawan (karyawan_id),
  tgl_mulai date not null,
  tgl_selesai date null,
  status_proses text not null default 'BERJALAN' check (status_proses in ('BERJALAN','SELESAI'))
);

create table hrm.offboarding (
  offboarding_id integer generated always as identity primary key,
  karyawan_id text not null references hrm.karyawan (karyawan_id),
  jenis_keluar text not null check (jenis_keluar in ('RESIGN','PHK','KONTRAK_HABIS')),
  tgl_pengajuan date not null,
  tgl_efektif date not null,
  alasan text not null,
  status_proses text not null default 'DIAJUKAN' check (status_proses in ('DIAJUKAN','DIPROSES','SELESAI','DIBATALKAN')),
  check (tgl_efektif >= tgl_pengajuan)
);

create table hrm.pengguna (
  pengguna_id integer generated always as identity primary key,
  karyawan_id text not null unique references hrm.karyawan (karyawan_id),
  username text not null unique,
  password_hash text not null,
  is_aktif boolean not null default true,
  login_terakhir timestamptz null
);

create table hrm.peran (
  peran_id integer generated always as identity primary key,
  nama_peran text not null unique
);

create table hrm.pengguna_peran (
  pengguna_id integer not null references hrm.pengguna (pengguna_id) on delete cascade,
  peran_id integer not null references hrm.peran (peran_id),
  primary key (pengguna_id, peran_id)
);

-- 02 ABSENSI & SHIFT

create table hrm.shift (
  shift_id integer generated always as identity primary key,
  kode text not null unique check (kode ~ '^SFT-'),
  nama_shift text not null,
  jam_mulai time not null,
  jam_selesai time not null,
  lintas_hari boolean not null default false,
  toleransi_menit integer not null default 15 check (toleransi_menit >= 0)
);

create table hrm.jadwal_shift (
  jadwal_id integer generated always as identity primary key,
  karyawan_id text not null references hrm.karyawan (karyawan_id),
  shift_id integer not null references hrm.shift (shift_id),
  tanggal date not null,
  lokasi_tugas text null,
  status_jadwal text not null default 'TERJADWAL' check (status_jadwal in ('TERJADWAL','LIBUR','DIGANTI','BATAL')),
  unique (karyawan_id, tanggal)
);

create table hrm.absensi (
  absensi_id integer generated always as identity primary key,
  karyawan_id text not null references hrm.karyawan (karyawan_id),
  jadwal_id integer null unique references hrm.jadwal_shift (jadwal_id),
  tgl_absensi date not null,
  jam_masuk timestamptz null,
  jam_pulang timestamptz null,
  metode_absensi text not null check (metode_absensi in ('WEB','MOBILE_GPS','KOREKSI')),
  status_absensi text not null check (status_absensi in ('HADIR','TERLAMBAT','SETENGAH_HARI','ALPA','CUTI','SAKIT','IZIN','LIBUR')),
  menit_terlambat integer not null default 0 check (menit_terlambat >= 0),
  latitude double precision null,
  longitude double precision null,
  lokasi_valid boolean null,
  foto_bukti_url text null,
  unique (karyawan_id, tgl_absensi),
  check (jam_pulang is null or jam_masuk is null or jam_pulang >= jam_masuk)
);

create table hrm.koreksi_absensi (
  koreksi_id integer generated always as identity primary key,
  karyawan_id text not null references hrm.karyawan (karyawan_id),
  tanggal date not null,
  absensi_id integer null references hrm.absensi (absensi_id),
  pengaju_id text not null references hrm.karyawan (karyawan_id),
  penyetuju_id text null references hrm.karyawan (karyawan_id),
  jenis_koreksi text not null check (jenis_koreksi in ('LUPA_ABSEN','LUPA_MASUK','LUPA_PULANG','UBAH_STATUS')),
  jam_masuk_usulan timestamptz null,
  jam_pulang_usulan timestamptz null,
  alasan text not null,
  status_koreksi text not null default 'DIAJUKAN' check (status_koreksi in ('DIAJUKAN','DISETUJUI','DITOLAK')),
  tgl_pengajuan timestamptz not null default now(),
  check (penyetuju_id is null or penyetuju_id <> pengaju_id)
);

-- 03 CUTI, LEMBUR & PERSETUJUAN

create table hrm.jenis_cuti (
  jenis_cuti_id integer generated always as identity primary key,
  kode text not null unique,
  nama_jenis text not null unique,
  mengurangi_saldo boolean not null,
  perlu_dokumen boolean not null default false,
  hak_hari_default numeric(4,1) null
);

create table hrm.saldo_cuti (
  saldo_id integer generated always as identity primary key,
  karyawan_id text not null references hrm.karyawan (karyawan_id),
  jenis_cuti_id integer not null references hrm.jenis_cuti (jenis_cuti_id),
  tahun integer not null,
  hak_hari numeric(4,1) not null check (hak_hari >= 0),
  terpakai_hari numeric(4,1) not null default 0 check (terpakai_hari >= 0),
  unique (karyawan_id, jenis_cuti_id, tahun)
);

create table hrm.cuti (
  cuti_id integer generated always as identity primary key,
  karyawan_id text not null references hrm.karyawan (karyawan_id),
  jenis_cuti_id integer not null references hrm.jenis_cuti (jenis_cuti_id),
  tgl_mulai date not null,
  tgl_akhir date not null,
  durasi_hari numeric(4,1) not null check (durasi_hari > 0),
  bagian_hari text null check (bagian_hari in ('PAGI','SIANG')),
  alasan text null,
  dokumen_url text null,
  status_pengajuan text not null default 'DIAJUKAN' check (status_pengajuan in ('DIAJUKAN','DISETUJUI_TAHAP_1','DISETUJUI','DITOLAK','DIBATALKAN')),
  tgl_pengajuan timestamptz not null default now(),
  check (tgl_akhir >= tgl_mulai)
);

create table hrm.persetujuan_cuti (
  persetujuan_cuti_id integer generated always as identity primary key,
  cuti_id integer not null references hrm.cuti (cuti_id),
  urutan_tahap smallint not null check (urutan_tahap in (1, 2)),
  penyetuju_id text not null references hrm.karyawan (karyawan_id),
  atas_nama_id text null references hrm.karyawan (karyawan_id),
  keputusan text not null default 'MENUNGGU' check (keputusan in ('MENUNGGU','DISETUJUI','DITOLAK')),
  batas_waktu timestamptz null,
  waktu_keputusan timestamptz null,
  catatan text null,
  unique (cuti_id, urutan_tahap)
);

create table hrm.lembur (
  lembur_id integer generated always as identity primary key,
  karyawan_id text not null references hrm.karyawan (karyawan_id),
  tanggal date not null,
  jam_mulai timestamptz not null,
  jam_selesai timestamptz not null,
  total_jam numeric(4,2) not null check (total_jam > 0 and total_jam <= 4),
  jenis_hari text not null default 'KERJA' check (jenis_hari in ('KERJA','LIBUR')),
  alasan text not null,
  darurat boolean not null default false,
  tiket_id text null check (tiket_id ~ '^TKT-'),
  status_pengajuan text not null default 'DIAJUKAN' check (status_pengajuan in ('DIAJUKAN','DISETUJUI','DITOLAK','DIBATALKAN')),
  periode_payroll_id integer null,
  check (jam_selesai > jam_mulai),
  check (not darurat or tiket_id is not null)
);

create table hrm.persetujuan_lembur (
  persetujuan_lembur_id integer generated always as identity primary key,
  lembur_id integer not null unique references hrm.lembur (lembur_id),
  penyetuju_id text not null references hrm.karyawan (karyawan_id),
  atas_nama_id text null references hrm.karyawan (karyawan_id),
  keputusan text not null default 'MENUNGGU' check (keputusan in ('MENUNGGU','DISETUJUI','DITOLAK')),
  waktu_keputusan timestamptz null,
  catatan text null
);

create table hrm.delegasi_persetujuan (
  delegasi_id integer generated always as identity primary key,
  pemberi_id text not null references hrm.karyawan (karyawan_id),
  pengganti_id text not null references hrm.karyawan (karyawan_id),
  tgl_mulai date not null,
  tgl_akhir date null,
  status_aktif boolean not null default true,
  check (pemberi_id <> pengganti_id),
  check (tgl_akhir is null or tgl_akhir >= tgl_mulai)
);

-- Matriks approval untuk semua modul (dibaca lewat
-- GET /employees/{id}/approvers?doc_type=&amount=).
-- Rentang nilai: nilai > nilai_min dan nilai <= nilai_max (NULL = tanpa batas).
create table hrm.aturan_persetujuan (
  aturan_id integer generated always as identity primary key,
  jenis_dokumen text not null check (jenis_dokumen in ('CUTI','LEMBUR','PAYROLL','KARYAWAN_BARU','PURCHASE_ORDER','PEMBAYARAN_VENDOR','CREDIT_NOTE','DISKON_PENJUALAN','KONTRAK_B2B')),
  modul_pemilik text not null check (modul_pemilik in ('HRM','CRM','SCM','FINANCE')),
  satuan_nilai text not null check (satuan_nilai in ('RUPIAH','HARI','PERSEN','TANPA')),
  nilai_min numeric null,
  nilai_max numeric null,
  urutan smallint not null check (urutan between 1 and 3),
  tipe_penyetuju text not null check (tipe_penyetuju in ('ATASAN_LANGSUNG','JABATAN','OTOMATIS')),
  jabatan_penyetuju_id integer null references hrm.jabatan (jabatan_id),
  batas_waktu_hari smallint null,
  keterangan text null,
  is_aktif boolean not null default true,
  check ((tipe_penyetuju = 'JABATAN') = (jabatan_penyetuju_id is not null)),
  check (nilai_min is null or nilai_max is null or nilai_max > nilai_min)
);

-- 04 FITUR PENDUKUNG & AUDIT INTEGRASI

create table hrm.sertifikat (
  sertifikat_id integer generated always as identity primary key,
  karyawan_id text not null references hrm.karyawan (karyawan_id),
  jenis_sertifikat text not null check (jenis_sertifikat in ('K3_KETINGGIAN','FIBER_OPTIK','LISTRIK','LAINNYA')),
  nama_sertifikat text not null,
  nomor_sertifikat text not null unique,
  tgl_terbit date not null,
  tgl_kedaluwarsa date null,
  dokumen_url text null,
  status_sertifikat text not null default 'AKTIF' check (status_sertifikat in ('AKTIF','DICABUT')),
  check (tgl_kedaluwarsa is null or tgl_kedaluwarsa > tgl_terbit)
);

create table hrm.penilaian_kinerja (
  penilaian_id integer generated always as identity primary key,
  karyawan_id text not null references hrm.karyawan (karyawan_id),
  penilai_id text not null references hrm.karyawan (karyawan_id),
  tahun integer not null,
  kuartal smallint not null check (kuartal between 1 and 4),
  nilai_kpi numeric(5,2) not null check (nilai_kpi between 0 and 100),
  nilai_perilaku numeric(5,2) not null check (nilai_perilaku between 0 and 100),
  nilai_kehadiran numeric(5,2) not null check (nilai_kehadiran between 0 and 100),
  skor_akhir numeric(5,2) generated always as (round(0.60 * nilai_kpi + 0.25 * nilai_perilaku + 0.15 * nilai_kehadiran, 2)) stored,
  sumber_kpi text not null check (sumber_kpi in ('CRM','SCM','INTERNAL')),
  referensi_kpi_external text null,
  unique (karyawan_id, tahun, kuartal),
  check (penilai_id <> karyawan_id)
);

create table hrm.disiplin (
  disiplin_id integer generated always as identity primary key,
  karyawan_id text not null references hrm.karyawan (karyawan_id),
  penetap_id text not null references hrm.karyawan (karyawan_id),
  jenis_sanksi text not null check (jenis_sanksi in ('TEGURAN_LISAN','SP1','SP2','SP3','SKORSING')),
  alasan text not null,
  tgl_mulai date not null,
  tgl_akhir date null,
  status_sanksi text not null default 'AKTIF' check (status_sanksi in ('AKTIF','SELESAI','DICABUT')),
  check (penetap_id <> karyawan_id)
);

-- Inbox + outbox event. Event masuk: event_id dari pengirim (anti dobel).
-- Event keluar: ditulis dalam transaksi yang sama dengan perubahan datanya,
-- lalu dikirim oleh worker dan diulang 1, 5, 15 menit sebelum DEAD_LETTER.
create table hrm.catatan_event (
  event_id text primary key,
  arah text not null check (arah in ('MASUK','KELUAR')),
  jenis_event text not null,
  versi integer not null default 1,
  modul_mitra text not null check (modul_mitra in ('CRM','SCM','FINANCE','SEMUA')),
  correlation_id text null,
  referensi_entitas text null,
  referensi_id text null,
  payload jsonb not null,
  status_proses text not null default 'MENUNGGU' check (status_proses in ('MENUNGGU','TERKIRIM','DIPROSES','GAGAL','DEAD_LETTER','DIABAIKAN')),
  jumlah_percobaan integer not null default 0,
  coba_lagi_pada timestamptz null,
  pesan_galat text null,
  dibuat_pada timestamptz not null default now(),
  diproses_pada timestamptz null
);

-- Idempotency-Key untuk POST penting yang diterima HRM
-- (mis. POST /payroll-runs/{id}/approval dari Finance).
create table hrm.idempotensi_api (
  idempotency_key text primary key,
  modul_pemanggil text not null check (modul_pemanggil in ('CRM','SCM','FINANCE')),
  endpoint text not null,
  hash_body text not null,
  kode_respons integer not null,
  body_respons jsonb not null,
  dibuat_pada timestamptz not null default now()
);

-- 05 PAYROLL HRM
-- Alur status: DRAFT -> CALCULATED -> HR_APPROVED -> FINANCE_APPROVED
--              -> PAID -> LOCKED  (ditolak kembali ke DRAFT)
-- Transfer gaji dilakukan Finance; HRM hanya mencatat hasilnya
-- dari event payroll.paid.

create table hrm.periode_payroll (
  periode_payroll_id integer generated always as identity primary key,
  kode_periode text not null unique check (kode_periode ~ '^PAY-[0-9]{4}-[0-9]{2}$'),
  periode_mulai date not null,
  periode_akhir date not null,
  tgl_bayar_rencana date not null,
  status_periode text not null default 'DRAFT' check (status_periode in ('DRAFT','CALCULATED','HR_APPROVED','FINANCE_APPROVED','PAID','LOCKED')),
  dibuat_oleh_id text not null references hrm.karyawan (karyawan_id),
  dihitung_oleh_id text null references hrm.karyawan (karyawan_id),
  tgl_dihitung timestamptz null,
  catatan_selisih text null,
  ref_jurnal_finance text null,
  tgl_dikunci timestamptz null,
  check (periode_akhir > periode_mulai),
  check (tgl_bayar_rencana >= periode_akhir)
);

alter table hrm.lembur
  add constraint lembur_periode_payroll_fk
  foreign key (periode_payroll_id) references hrm.periode_payroll (periode_payroll_id);

create table hrm.komponen_gaji (
  komponen_id integer generated always as identity primary key,
  kode_komponen text not null unique,
  nama_komponen text not null,
  jenis_komponen text not null check (jenis_komponen in ('PENDAPATAN','POTONGAN','BEBAN_PERUSAHAAN')),
  tetap boolean not null,
  sumber_komponen text not null check (sumber_komponen in ('KONTRAK','JABATAN','ABSENSI','LEMBUR','FINANCE','KINERJA','KALENDER','PERHITUNGAN')),
  masuk_dasar_pph21 boolean not null default false,
  urutan_tampil smallint not null default 0
);

create table hrm.payroll_karyawan (
  payroll_karyawan_id integer generated always as identity primary key,
  periode_payroll_id integer not null references hrm.periode_payroll (periode_payroll_id),
  karyawan_id text not null references hrm.karyawan (karyawan_id),
  departemen_id integer not null references hrm.departemen (departemen_id),
  gaji_pokok_snapshot bigint not null,
  status_ptkp_snapshot text null,
  hari_kerja integer not null default 0,
  hari_hadir integer not null default 0,
  total_pendapatan bigint not null default 0,
  total_potongan bigint not null default 0,
  total_beban_perusahaan bigint not null default 0,
  gaji_bersih bigint not null default 0,
  status_perhitungan text not null default 'DRAFT' check (status_perhitungan in ('DRAFT','CALCULATED','CORRECTED')),
  unique (periode_payroll_id, karyawan_id),
  check (gaji_bersih = total_pendapatan - total_potongan)
);

create table hrm.detail_payroll (
  detail_payroll_id integer generated always as identity primary key,
  payroll_karyawan_id integer not null references hrm.payroll_karyawan (payroll_karyawan_id) on delete cascade,
  komponen_id integer not null references hrm.komponen_gaji (komponen_id),
  nominal bigint not null check (nominal >= 0),
  kuantitas numeric(8,2) null,
  tarif numeric(12,4) null,
  dasar_perhitungan bigint null,
  ref_sumber_external text null,
  keterangan text null
);

create table hrm.persetujuan_payroll (
  persetujuan_id integer generated always as identity primary key,
  periode_payroll_id integer not null references hrm.periode_payroll (periode_payroll_id),
  tahap text not null check (tahap in ('HR','FINANCE')),
  penyetuju_id text not null references hrm.karyawan (karyawan_id),
  keputusan text not null check (keputusan in ('DISETUJUI','DITOLAK')),
  waktu_keputusan timestamptz not null default now(),
  catatan text null,
  check (keputusan = 'DISETUJUI' or catatan is not null)
);

create table hrm.slip_gaji (
  slip_id integer generated always as identity primary key,
  payroll_karyawan_id integer not null unique references hrm.payroll_karyawan (payroll_karyawan_id),
  nomor_slip text not null unique,
  tgl_terbit timestamptz null,
  dokumen_url text null,
  status_terbit text not null default 'BELUM_TERBIT' check (status_terbit in ('BELUM_TERBIT','TERBIT','DIKOREKSI'))
);

-- Ringkasan per pusat biaya: satu-satunya data payroll yang dikirim ke
-- Finance (tanpa gaji per orang). Dibekukan saat HR_APPROVED.
create table hrm.ringkasan_biaya (
  ringkasan_id integer generated always as identity primary key,
  periode_payroll_id integer not null references hrm.periode_payroll (periode_payroll_id),
  departemen_id integer not null references hrm.departemen (departemen_id),
  kode_pusat_biaya text not null,
  jumlah_karyawan integer not null,
  total_bruto bigint not null,
  total_beban_bpjs_perusahaan bigint not null,
  total_potongan_bpjs_karyawan bigint not null,
  total_pph21 bigint not null,
  total_potongan_lain bigint not null,
  total_gaji_bersih bigint not null,
  total_biaya_perusahaan bigint generated always as (total_bruto + total_beban_bpjs_perusahaan) stored,
  unique (periode_payroll_id, departemen_id)
);

-- Hasil transfer dari Finance (event payroll.paid). HRM tidak mentransfer.
create table hrm.hasil_transfer_gaji (
  transfer_id integer generated always as identity primary key,
  payroll_karyawan_id integer not null unique references hrm.payroll_karyawan (payroll_karyawan_id),
  status_transfer text not null default 'MENUNGGU' check (status_transfer in ('MENUNGGU','BERHASIL','GAGAL','DIBAYAR_ULANG')),
  ref_pembayaran_finance text null,
  event_id text null references hrm.catatan_event (event_id),
  tgl_transfer timestamptz null,
  alasan_gagal text null,
  check (status_transfer <> 'GAGAL' or alasan_gagal is not null)
);

-- Index untuk query yang sering dipanggil API
create index on hrm.karyawan (jabatan_id);
create index on hrm.karyawan (area_id);
create index on hrm.karyawan (atasan_id);
create index on hrm.karyawan (status_kerja);
create index on hrm.jadwal_shift (tanggal, shift_id);
create index on hrm.absensi (tgl_absensi);
create index on hrm.cuti (karyawan_id, tgl_mulai, tgl_akhir);
create index on hrm.lembur (karyawan_id, tanggal);
create index on hrm.sertifikat (karyawan_id, jenis_sertifikat);
create index on hrm.delegasi_persetujuan (pemberi_id, tgl_mulai);
create index on hrm.aturan_persetujuan (jenis_dokumen, urutan);
create index on hrm.catatan_event (arah, status_proses, coba_lagi_pada);
create index on hrm.payroll_karyawan (karyawan_id);
create index on hrm.detail_payroll (payroll_karyawan_id);
