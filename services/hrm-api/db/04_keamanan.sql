-- File 4 dari 6. Keamanan di Supabase. Cukup dijalankan sekali di SQL Editor.
--
-- Prinsip: browser / modul lain TIDAK pernah bicara langsung ke database.
-- Semua akses lewat API HRM (FastAPI). API konek ke Postgres dengan user
-- bawaan Supabase dari Transaction pooler, dan connection string-nya hanya
-- disimpan di file .env (sama seperti service role key di proyek lain).
--
-- 1. Schema hrm ditutup untuk role anon & authenticated milik Supabase,
--    jadi REST/GraphQL bawaan Supabase tidak bisa membaca gaji, NIK, dll.
-- 2. RLS dinyalakan di semua tabel tanpa policy = tertutup total untuk
--    siapa pun selain pemilik database. Ini lapis kedua kalau suatu saat
--    schema hrm tidak sengaja di-expose di pengaturan Data API.
set search_path to hrm, public;

do $$
declare
  r record;
begin
  -- Tutup schema untuk role bawaan Supabase (dilewati kalau role tidak ada).
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'revoke all on schema hrm from anon';
    execute 'revoke all on all tables in schema hrm from anon';
    execute 'revoke all on all functions in schema hrm from anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'revoke all on schema hrm from authenticated';
    execute 'revoke all on all tables in schema hrm from authenticated';
    execute 'revoke all on all functions in schema hrm from authenticated';
  end if;
  execute 'revoke all on schema hrm from public';
  execute 'revoke execute on all functions in schema hrm from public';

  -- Nyalakan RLS di semua tabel.
  for r in select tablename from pg_tables where schemaname = 'hrm' loop
    execute format('alter table hrm.%I enable row level security', r.tablename);
  end loop;
end $$;

-- Tabel yang dibuat nanti juga otomatis tertutup untuk anon/authenticated.
alter default privileges in schema hrm revoke all on tables from public;
alter default privileges in schema hrm revoke execute on functions from public;
