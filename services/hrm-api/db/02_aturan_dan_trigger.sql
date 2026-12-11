-- File 2 dari 6. Aturan bisnis yang dijaga database (bukan hanya kode API):
--   1. Pemisahan tugas: penghitung payroll != penyetuju,
--      karyawan tidak boleh menyetujui cuti/lembur miliknya sendiri.
--   2. Status periode payroll hanya boleh berpindah sesuai alur blueprint.
--   3. Data payroll yang sudah disetujui tidak bisa diubah lagi.
set search_path to hrm, public;

-- 1a. Penyetuju payroll tidak boleh pembuat atau penghitung payroll.
create or replace function hrm.cek_pemisahan_tugas_payroll()
returns trigger language plpgsql as $$
declare
  v_periode hrm.periode_payroll%rowtype;
begin
  select * into v_periode from hrm.periode_payroll
   where periode_payroll_id = new.periode_payroll_id;

  if new.penyetuju_id in (v_periode.dibuat_oleh_id, coalesce(v_periode.dihitung_oleh_id, '')) then
    raise exception 'Pemisahan tugas: % ikut membuat/menghitung payroll %, tidak boleh menyetujui',
      new.penyetuju_id, v_periode.kode_periode using errcode = 'check_violation';
  end if;

  if new.tahap = 'HR' and v_periode.status_periode <> 'CALCULATED' then
    raise exception 'Persetujuan HR hanya untuk periode berstatus CALCULATED (sekarang %)',
      v_periode.status_periode using errcode = 'check_violation';
  end if;
  if new.tahap = 'FINANCE' and v_periode.status_periode <> 'HR_APPROVED' then
    raise exception 'Persetujuan Finance hanya untuk periode berstatus HR_APPROVED (sekarang %)',
      v_periode.status_periode using errcode = 'check_violation';
  end if;

  -- Keputusan langsung menggerakkan status periode.
  update hrm.periode_payroll
     set status_periode = case
           when new.keputusan = 'DITOLAK' then 'DRAFT'
           when new.tahap = 'HR' then 'HR_APPROVED'
           else 'FINANCE_APPROVED' end
   where periode_payroll_id = new.periode_payroll_id;
  return new;
end $$;

create trigger trg_persetujuan_payroll
before insert on hrm.persetujuan_payroll
for each row execute function hrm.cek_pemisahan_tugas_payroll();

-- 1b. Tidak boleh menyetujui cuti sendiri.
create or replace function hrm.cek_penyetuju_cuti()
returns trigger language plpgsql as $$
begin
  if exists (select 1 from hrm.cuti c
              where c.cuti_id = new.cuti_id and c.karyawan_id = new.penyetuju_id) then
    raise exception 'Karyawan tidak boleh menyetujui cutinya sendiri' using errcode = 'check_violation';
  end if;
  return new;
end $$;

create trigger trg_persetujuan_cuti
before insert or update on hrm.persetujuan_cuti
for each row execute function hrm.cek_penyetuju_cuti();

-- 1c. Tidak boleh menyetujui lembur sendiri.
create or replace function hrm.cek_penyetuju_lembur()
returns trigger language plpgsql as $$
begin
  if exists (select 1 from hrm.lembur l
              where l.lembur_id = new.lembur_id and l.karyawan_id = new.penyetuju_id) then
    raise exception 'Karyawan tidak boleh menyetujui lemburnya sendiri' using errcode = 'check_violation';
  end if;
  return new;
end $$;

create trigger trg_persetujuan_lembur
before insert or update on hrm.persetujuan_lembur
for each row execute function hrm.cek_penyetuju_lembur();

-- 2. Alur status periode payroll.
create or replace function hrm.cek_alur_status_payroll()
returns trigger language plpgsql as $$
begin
  if new.status_periode = old.status_periode then
    return new;
  end if;

  if not (
       (old.status_periode = 'DRAFT'            and new.status_periode = 'CALCULATED')
    or (old.status_periode = 'CALCULATED'       and new.status_periode in ('HR_APPROVED','DRAFT'))
    or (old.status_periode = 'HR_APPROVED'      and new.status_periode in ('FINANCE_APPROVED','DRAFT'))
    or (old.status_periode = 'FINANCE_APPROVED' and new.status_periode = 'PAID')
    or (old.status_periode = 'PAID'             and new.status_periode = 'LOCKED')
  ) then
    raise exception 'Status payroll % tidak boleh pindah dari % ke %',
      old.kode_periode, old.status_periode, new.status_periode using errcode = 'check_violation';
  end if;

  if new.status_periode = 'CALCULATED' then
    if new.dihitung_oleh_id is null then
      raise exception 'dihitung_oleh_id wajib diisi saat status CALCULATED' using errcode = 'check_violation';
    end if;
    new.tgl_dihitung := coalesce(new.tgl_dihitung, now());
  end if;
  if new.status_periode = 'LOCKED' then
    new.tgl_dikunci := now();
  end if;
  return new;
end $$;

create trigger trg_alur_status_payroll
before update on hrm.periode_payroll
for each row execute function hrm.cek_alur_status_payroll();

-- 3. Rincian payroll terkunci setelah HR menyetujui.
--    Koreksi sesudahnya masuk ke periode berikutnya (status CORRECTED).
create or replace function hrm.cek_payroll_terkunci()
returns trigger language plpgsql as $$
declare
  v_status text;
  v_pk_id integer;
begin
  if tg_table_name = 'detail_payroll' then
    v_pk_id := coalesce(new.payroll_karyawan_id, old.payroll_karyawan_id);
    select p.status_periode into v_status
      from hrm.payroll_karyawan pk
      join hrm.periode_payroll p using (periode_payroll_id)
     where pk.payroll_karyawan_id = v_pk_id;
  else
    select status_periode into v_status from hrm.periode_payroll
     where periode_payroll_id = coalesce(new.periode_payroll_id, old.periode_payroll_id);
  end if;

  if v_status not in ('DRAFT','CALCULATED') then
    raise exception 'Payroll sudah % sehingga rinciannya tidak bisa diubah', v_status
      using errcode = 'check_violation';
  end if;
  return coalesce(new, old);
end $$;

create trigger trg_payroll_karyawan_terkunci
before insert or update or delete on hrm.payroll_karyawan
for each row execute function hrm.cek_payroll_terkunci();

create trigger trg_detail_payroll_terkunci
before insert or update or delete on hrm.detail_payroll
for each row execute function hrm.cek_payroll_terkunci();

create trigger trg_ringkasan_biaya_terkunci
before insert or update or delete on hrm.ringkasan_biaya
for each row execute function hrm.cek_payroll_terkunci();
