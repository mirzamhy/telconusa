-- 08 Data untuk kontrak monorepo TelcoNusa (github.com/mirzamhy/telconusa, tracks/hrm.md).
-- Dijalankan sesudah 01-06, juga di Supabase yang sudah berjalan. Aman dijalankan berulang.
--
--   kode_referral       kode milik staf marketing/sales, dibuat HR (POST /api/v1/referrals)
--   pemakaian_referral  pelanggan yang memakai kode, dari event referral.used (CRM)
--   tugas_tiket         teknisi sibuk/bebas, dari event ticket.assigned dan ticket.resolved (CRM)
--   rating_teknisi      rating 1-5 dari pelanggan, dari event technician.rated (CRM)
set search_path to hrm, public;

create table if not exists hrm.kode_referral (
  kode text primary key check (kode ~ '^[A-Z0-9-]{4,30}$'),
  karyawan_id text not null unique references hrm.karyawan (karyawan_id),
  is_aktif boolean not null default true,
  dibuat_oleh text null,
  dibuat_pada timestamptz not null default now()
);

create table if not exists hrm.pemakaian_referral (
  event_id text primary key,
  kode text not null references hrm.kode_referral (kode),
  karyawan_id text not null references hrm.karyawan (karyawan_id),
  order_no text null,
  subscription_code text null,
  customer_code text null,
  sku text null,
  dipakai_pada timestamptz not null default now()
);
create index if not exists idx_pemakaian_referral_karyawan on hrm.pemakaian_referral (karyawan_id);

create table if not exists hrm.tugas_tiket (
  ticket_code text primary key,
  karyawan_id text not null references hrm.karyawan (karyawan_id),
  status text not null default 'DITUGASKAN' check (status in ('DITUGASKAN', 'SELESAI')),
  jenis_tiket text null,
  subscription_code text null,
  city_code text null,
  ditugaskan_oleh text null,
  ditugaskan_pada timestamptz null,
  selesai_pada timestamptz null
);
create index if not exists idx_tugas_tiket_aktif on hrm.tugas_tiket (karyawan_id) where status = 'DITUGASKAN';
-- CRM memakai dua kode untuk satu pekerjaan: ticket (TKT-...) dan work order (WO-...).
-- Pasangannya datang di workorder.assigned; technician.rated hanya membawa work_order_code.
alter table hrm.tugas_tiket add column if not exists work_order_code text null;
create unique index if not exists uq_tugas_tiket_work_order on hrm.tugas_tiket (work_order_code)
  where work_order_code is not null;

-- Insentif teknisi Rp25.000 per tiket selesai (untuk database yang dibuat sebelum komponen ini ada).
insert into hrm.komponen_gaji (kode_komponen, nama_komponen, jenis_komponen, tetap, sumber_komponen, masuk_dasar_pph21, urutan_tampil)
values ('INSENTIF_TIKET', 'Insentif tiket selesai', 'PENDAPATAN', false, 'KINERJA', true, 66)
on conflict (kode_komponen) do nothing;

create table if not exists hrm.rating_teknisi (
  ticket_code text primary key,
  karyawan_id text not null references hrm.karyawan (karyawan_id),
  skor smallint not null check (skor between 1 and 5),
  komentar text null,
  dinilai_pada timestamptz not null default now()
);

-- Sama dengan 04_keamanan.sql: tertutup untuk role bawaan Supabase, RLS menyala tanpa policy.
do $$
declare
  t text;
begin
  foreach t in array array['kode_referral', 'pemakaian_referral', 'tugas_tiket', 'rating_teknisi'] loop
    execute format('alter table hrm.%I enable row level security', t);
    if exists (select 1 from pg_roles where rolname = 'anon') then
      execute format('revoke all on hrm.%I from anon', t);
    end if;
    if exists (select 1 from pg_roles where rolname = 'authenticated') then
      execute format('revoke all on hrm.%I from authenticated', t);
    end if;
  end loop;
end $$;

-- Kode referral awal untuk staf sales yang masih bekerja (format kontrak: REF-EMP0017).
insert into hrm.kode_referral (kode, karyawan_id, dibuat_oleh)
select 'REF-' || replace(k.karyawan_id, '-', ''), k.karyawan_id, 'SEED'
  from hrm.karyawan k join hrm.jabatan j using (jabatan_id)
 where j.nama_jabatan in ('Sales Executive', 'Sales Manager')
   and k.status_kerja in ('ONBOARDING', 'PROBATION', 'AKTIF')
on conflict do nothing;
