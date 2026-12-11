-- File 3 dari 6. View dan fungsi yang langsung dipakai endpoint API HRM,
-- plus trigger outbox (event ditulis dalam transaksi yang sama).
set search_path to hrm, public;

-- GET /employees/{id}  -> data aman untuk semua modul
-- (tanpa gaji, NIK, NPWP, BPJS, rekening)
create or replace view hrm.v_karyawan_publik as
select k.karyawan_id,
       k.nama_lengkap,
       d.kode            as departemen_kode,
       d.nama_departemen,
       d.kode_pusat_biaya,
       j.kode            as jabatan_kode,
       j.nama_jabatan,
       j.kelompok_kerja,
       a.kode            as area_kode,
       k.atasan_id,
       k.email_kantor,
       k.no_telepon,
       k.status_kerja,
       k.tgl_masuk,
       k.tgl_keluar
  from hrm.karyawan k
  join hrm.jabatan j    on j.jabatan_id = k.jabatan_id
  join hrm.departemen d on d.departemen_id = j.departemen_id
  left join hrm.area_kerja a on a.area_id = k.area_id;

-- Bentuk JSON karyawan yang sama untuk API GET /employees/{id} dan event employee.*
-- (nama field memakai bahasa Inggris sesuai kontrak antar kelompok).
create or replace function hrm.fn_json_karyawan(p_karyawan_id text)
returns jsonb language sql stable as $$
  select jsonb_build_object(
           'employee_id', v.karyawan_id,
           'name',        v.nama_lengkap,
           'department',  jsonb_build_object('code', v.departemen_kode, 'name', v.nama_departemen,
                                             'cost_center', v.kode_pusat_biaya),
           'position',    jsonb_build_object('code', v.jabatan_kode, 'name', v.nama_jabatan,
                                             'work_group', v.kelompok_kerja),
           'area_code',   v.area_kode,
           'manager_id',  v.atasan_id,
           'email',       v.email_kantor,
           'phone',       v.no_telepon,
           'status',      v.status_kerja,
           'hire_date',   v.tgl_masuk,
           'end_date',    v.tgl_keluar)
    from hrm.v_karyawan_publik v
   where v.karyawan_id = p_karyawan_id;
$$;

-- GET /employees/{id}/payee  -> khusus scope Finance, untuk daftar penerima gaji
create or replace view hrm.v_penerima_gaji as
select k.karyawan_id, k.nama_lengkap, k.nama_bank, k.nomor_rekening,
       d.kode_pusat_biaya, k.status_kerja
  from hrm.karyawan k
  join hrm.jabatan j    on j.jabatan_id = k.jabatan_id
  join hrm.departemen d on d.departemen_id = j.departemen_id;

-- GET /departments
create or replace view hrm.v_departemen as
select d.kode, d.nama_departemen, d.kode_pusat_biaya,
       count(k.karyawan_id) filter (where k.status_kerja in ('AKTIF','PROBATION')) as jumlah_karyawan_aktif
  from hrm.departemen d
  left join hrm.jabatan j  on j.departemen_id = d.departemen_id
  left join hrm.karyawan k on k.jabatan_id = j.jabatan_id
 group by d.departemen_id;

-- GET /payroll-runs/{id}/summary  -> ringkasan tanpa detail pribadi
create or replace view hrm.v_ringkasan_payroll as
select p.kode_periode, p.periode_mulai, p.periode_akhir, p.tgl_bayar_rencana,
       p.status_periode, r.kode_pusat_biaya, r.jumlah_karyawan,
       r.total_bruto, r.total_beban_bpjs_perusahaan, r.total_potongan_bpjs_karyawan,
       r.total_pph21, r.total_potongan_lain, r.total_gaji_bersih, r.total_biaya_perusahaan
  from hrm.periode_payroll p
  join hrm.ringkasan_biaya r using (periode_payroll_id);

-- GET /employees/{id}/approvers?doc_type=&amount=
-- Mengembalikan rantai penyetuju sesuai matriks approval, sudah
-- memperhitungkan delegasi yang aktif pada tanggal tersebut.
create or replace function hrm.fn_rantai_penyetuju(
  p_karyawan_id   text,
  p_jenis_dokumen text,
  p_nilai         numeric default null,
  p_tanggal       date    default current_date
)
returns table (
  urutan smallint,
  penyetuju_id text,
  nama_penyetuju text,
  jabatan text,
  atas_nama_id text,
  batas_waktu_hari smallint,
  otomatis boolean
)
language sql stable as $$
  with aturan as (
    select a.*
      from hrm.aturan_persetujuan a
     where a.is_aktif
       and a.jenis_dokumen = p_jenis_dokumen
       and (a.nilai_min is null or p_nilai >  a.nilai_min)
       and (a.nilai_max is null or p_nilai <= a.nilai_max)
  ),
  calon_awal as (
    select a.urutan, a.batas_waktu_hari, a.tipe_penyetuju,
           case a.tipe_penyetuju
             when 'ATASAN_LANGSUNG' then
               (select k.atasan_id from hrm.karyawan k where k.karyawan_id = p_karyawan_id)
             when 'JABATAN' then
               (select k.karyawan_id from hrm.karyawan k
                 where k.jabatan_id = a.jabatan_penyetuju_id
                   and k.status_kerja in ('AKTIF','PROBATION')
                 order by k.karyawan_id limit 1)
           end as asli_id
      from aturan a
  ),
  -- Pengaju tidak boleh menyetujui dokumennya sendiri: naik ke atasan pengaju.
  calon_naik as (
    select c0.urutan, c0.batas_waktu_hari, c0.tipe_penyetuju,
           case when c0.asli_id = p_karyawan_id
                then (select k.atasan_id from hrm.karyawan k where k.karyawan_id = p_karyawan_id)
                else c0.asli_id end as asli_id
      from calon_awal c0
  ),
  -- Kalau orang yang sama muncul di dua tahap, cukup tahap pertama; urutan dinomori ulang.
  calon as (
    select (row_number() over (order by min(urutan)))::smallint as urutan,
           min(batas_waktu_hari) as batas_waktu_hari,
           min(tipe_penyetuju) as tipe_penyetuju,
           asli_id
      from calon_naik
     group by asli_id
  )
  select c.urutan,
         coalesce(d.pengganti_id, c.asli_id),
         k.nama_lengkap,
         j.nama_jabatan,
         case when d.pengganti_id is not null then c.asli_id end,
         c.batas_waktu_hari,
         c.tipe_penyetuju = 'OTOMATIS'
    from calon c
    left join lateral (
      select dp.pengganti_id
        from hrm.delegasi_persetujuan dp
       where dp.pemberi_id = c.asli_id
         and dp.status_aktif
         and p_tanggal between dp.tgl_mulai and coalesce(dp.tgl_akhir, p_tanggal)
       order by dp.tgl_mulai desc
       limit 1
    ) d on true
    left join hrm.karyawan k on k.karyawan_id = coalesce(d.pengganti_id, c.asli_id)
    left join hrm.jabatan j  on j.jabatan_id = k.jabatan_id
   order by c.urutan;
$$;

-- GET /employees/available?role=&area=&date=&shift=   (dipanggil CRM)
-- Syarat: aktif, terjadwal, tidak cuti/izin/alpa, tidak diskors,
-- dan teknisi wajib punya sertifikat K3 ketinggian yang masih berlaku.
create or replace function hrm.fn_karyawan_tersedia(
  p_kelompok_kerja text,
  p_area_kode      text default null,
  p_tanggal        date default current_date,
  p_shift_kode     text default null
)
returns table (
  karyawan_id text,
  nama_lengkap text,
  nama_jabatan text,
  area_kode text,
  shift_kode text,
  lokasi_tugas text,
  sertifikat_aktif text[]
)
language sql stable as $$
  select k.karyawan_id, k.nama_lengkap, j.nama_jabatan, a.kode, s.kode, js.lokasi_tugas,
         array(select distinct st.jenis_sertifikat
                 from hrm.sertifikat st
                where st.karyawan_id = k.karyawan_id
                  and st.status_sertifikat = 'AKTIF'
                  and (st.tgl_kedaluwarsa is null or st.tgl_kedaluwarsa >= p_tanggal))
    from hrm.karyawan k
    join hrm.jabatan j       on j.jabatan_id = k.jabatan_id
    left join hrm.area_kerja a on a.area_id = k.area_id
    join hrm.jadwal_shift js on js.karyawan_id = k.karyawan_id
                            and js.tanggal = p_tanggal
                            and js.status_jadwal = 'TERJADWAL'
    join hrm.shift s         on s.shift_id = js.shift_id
   where k.status_kerja in ('AKTIF','PROBATION')
     and j.kelompok_kerja = p_kelompok_kerja
     and (p_area_kode  is null or a.kode = p_area_kode)
     and (p_shift_kode is null or s.kode = p_shift_kode)
     and not exists (select 1 from hrm.cuti c
                      where c.karyawan_id = k.karyawan_id
                        and c.status_pengajuan in ('DISETUJUI','DISETUJUI_TAHAP_1')
                        and p_tanggal between c.tgl_mulai and c.tgl_akhir)
     and not exists (select 1 from hrm.absensi ab
                      where ab.karyawan_id = k.karyawan_id
                        and ab.tgl_absensi = p_tanggal
                        and ab.status_absensi in ('ALPA','CUTI','SAKIT','IZIN'))
     and not exists (select 1 from hrm.disiplin ds
                      where ds.karyawan_id = k.karyawan_id
                        and ds.jenis_sanksi = 'SKORSING'
                        and ds.status_sanksi = 'AKTIF'
                        and p_tanggal between ds.tgl_mulai and coalesce(ds.tgl_akhir, p_tanggal))
     and (j.kelompok_kerja <> 'TEKNISI' or exists (
            select 1 from hrm.sertifikat st
             where st.karyawan_id = k.karyawan_id
               and st.jenis_sertifikat = 'K3_KETINGGIAN'
               and st.status_sertifikat = 'AKTIF'
               and (st.tgl_kedaluwarsa is null or st.tgl_kedaluwarsa >= p_tanggal)))
   order by k.karyawan_id;
$$;

-- Mengisi ringkasan_biaya dari hasil hitung payroll (dipanggil Staf
-- Payroll sebelum minta persetujuan HR, saat status CALCULATED).
create or replace function hrm.fn_susun_ringkasan_biaya(p_periode_payroll_id integer)
returns integer language plpgsql as $$
declare
  v_jumlah integer;
begin
  delete from hrm.ringkasan_biaya where periode_payroll_id = p_periode_payroll_id;

  insert into hrm.ringkasan_biaya (
    periode_payroll_id, departemen_id, kode_pusat_biaya, jumlah_karyawan,
    total_bruto, total_beban_bpjs_perusahaan, total_potongan_bpjs_karyawan,
    total_pph21, total_potongan_lain, total_gaji_bersih)
  select pk.periode_payroll_id, pk.departemen_id, d.kode_pusat_biaya,
         count(*),
         sum(pk.total_pendapatan),
         sum(pk.total_beban_perusahaan),
         sum(x.bpjs_karyawan),
         sum(x.pph21),
         sum(pk.total_potongan - x.bpjs_karyawan - x.pph21),
         sum(pk.gaji_bersih)
    from hrm.payroll_karyawan pk
    join hrm.departemen d on d.departemen_id = pk.departemen_id
    cross join lateral (
      select coalesce(sum(dp.nominal) filter (where kg.kode_komponen in ('BPJS_KES_KRY','JHT_KRY','JP_KRY')), 0) as bpjs_karyawan,
             coalesce(sum(dp.nominal) filter (where kg.kode_komponen = 'PPH21'), 0) as pph21
        from hrm.detail_payroll dp
        join hrm.komponen_gaji kg using (komponen_id)
       where dp.payroll_karyawan_id = pk.payroll_karyawan_id
    ) x
   where pk.periode_payroll_id = p_periode_payroll_id
   group by pk.periode_payroll_id, pk.departemen_id, d.kode_pusat_biaya;

  get diagnostics v_jumlah = row_count;
  return v_jumlah;
end $$;

-- OUTBOX: event keluar ditulis oleh trigger di transaksi yang sama.
-- Worker outbox (python -m hrm_api.cli kirim-event) membaca catatan_event (arah KELUAR, status MENUNGGU),
-- mengirimnya, lalu mengubah status menjadi TERKIRIM / GAGAL.
create or replace function hrm.fn_tulis_event(
  p_jenis_event text, p_modul_mitra text, p_entitas text, p_ref_id text,
  p_data jsonb, p_correlation_id text default null)
returns text language plpgsql as $$
declare
  v_id text := 'evt_' || replace(gen_random_uuid()::text, '-', '');
begin
  insert into hrm.catatan_event (event_id, arah, jenis_event, modul_mitra, correlation_id,
                                 referensi_entitas, referensi_id, payload)
  values (v_id, 'KELUAR', p_jenis_event, p_modul_mitra, coalesce(p_correlation_id, p_ref_id),
          p_entitas, p_ref_id,
          jsonb_build_object(
            'event_id', v_id,
            'event_type', p_jenis_event,
            'version', 1,
            'occurred_at', to_char(now() at time zone 'Asia/Jakarta', 'YYYY-MM-DD"T"HH24:MI:SS"+07:00"'),
            'source', 'hrm',
            'correlation_id', coalesce(p_correlation_id, p_ref_id),
            'data', p_data));
  return v_id;
end $$;

-- employee.hired, employee.updated, employee.terminated (employee.offboarding ada di bawah)
create or replace function hrm.trg_event_karyawan()
returns trigger language plpgsql as $$
declare
  v_data jsonb;
  v_ubah text[];
begin
  v_data := hrm.fn_json_karyawan(new.karyawan_id);

  if tg_op = 'INSERT' then
    perform hrm.fn_tulis_event('employee.hired', 'SEMUA', 'karyawan', new.karyawan_id, v_data);
  elsif new.status_kerja in ('RESIGNED','TERMINATED') and old.status_kerja is distinct from new.status_kerja then
    perform hrm.fn_tulis_event('employee.terminated', 'SEMUA', 'karyawan', new.karyawan_id, v_data);
  else
    -- employee.updated: hanya kolom yang dipakai modul lain (jabatan, area, atasan, status, kontak).
    -- Gaji, NIK, rekening, dan data pribadi lain tidak memicu event.
    v_ubah := array_remove(array[
      case when new.jabatan_id   is distinct from old.jabatan_id   then 'position'   end,
      case when new.area_id      is distinct from old.area_id      then 'area_code'  end,
      case when new.atasan_id    is distinct from old.atasan_id    then 'manager_id' end,
      case when new.status_kerja is distinct from old.status_kerja then 'status'     end,
      case when new.nama_lengkap is distinct from old.nama_lengkap then 'name'       end,
      case when new.email_kantor is distinct from old.email_kantor then 'email'      end,
      case when new.no_telepon   is distinct from old.no_telepon   then 'phone'      end], null);
    if cardinality(v_ubah) > 0 then
      perform hrm.fn_tulis_event('employee.updated', 'SEMUA', 'karyawan', new.karyawan_id,
        v_data || jsonb_build_object('changed_fields', to_jsonb(v_ubah)));
    end if;
  end if;
  return new;
end $$;

create trigger trg_event_karyawan
after insert or update of status_kerja, jabatan_id, area_id, atasan_id, nama_lengkap, email_kantor, no_telepon
on hrm.karyawan
for each row execute function hrm.trg_event_karyawan();

-- leave.approved -> CRM, supaya karyawan yang cuti dikeluarkan dari penugasan work order.
-- Dipicu saat cuti disetujui tahap terakhir (status DISETUJUI).
create or replace function hrm.trg_event_cuti()
returns trigger language plpgsql as $$
begin
  if new.status_pengajuan = 'DISETUJUI' and old.status_pengajuan is distinct from 'DISETUJUI' then
    perform hrm.fn_tulis_event('leave.approved', 'CRM', 'cuti', new.cuti_id::text,
      jsonb_build_object(
        'leave_id',    new.cuti_id,
        'employee_id', new.karyawan_id,
        'leave_type',  (select kode from hrm.jenis_cuti where jenis_cuti_id = new.jenis_cuti_id),
        'start_date',  new.tgl_mulai,
        'end_date',    new.tgl_akhir,
        'days',        new.durasi_hari,
        'half_day',    new.bagian_hari),
      'CUTI-' || new.cuti_id);
  end if;
  return new;
end $$;

create trigger trg_event_cuti
after update of status_pengajuan on hrm.cuti
for each row execute function hrm.trg_event_cuti();

create or replace function hrm.trg_event_offboarding()
returns trigger language plpgsql as $$
begin
  perform hrm.fn_tulis_event('employee.offboarding', 'SEMUA', 'karyawan', new.karyawan_id,
    jsonb_build_object('employee_id', new.karyawan_id, 'type', new.jenis_keluar,
                       'effective_date', new.tgl_efektif));
  return new;
end $$;

create trigger trg_event_offboarding
after insert on hrm.offboarding
for each row execute function hrm.trg_event_offboarding();

-- payroll.approved -> Finance. `cost_centers[]` untuk jurnal per pusat biaya; `total_*` adalah
-- ringkasan yang dibaca services/finance-api (kontrak lama, dipertahankan). `payroll_period`
-- tanpa awalan PAY- karena Finance menambahkannya sendiri.
create or replace function hrm.trg_event_payroll()
returns trigger language plpgsql as $$
begin
  if new.status_periode = 'HR_APPROVED' and old.status_periode <> 'HR_APPROVED' then
    perform hrm.fn_tulis_event('payroll.approved', 'FINANCE', 'periode_payroll', new.kode_periode,
      jsonb_build_object(
        'payroll_run_id', new.kode_periode,
        'payroll_period', substr(new.kode_periode, 5),
        'pay_date', new.tgl_bayar_rencana,
        'currency', 'IDR',
        'total_gross', (select coalesce(sum(r.total_bruto), 0) from hrm.ringkasan_biaya r
                         where r.periode_payroll_id = new.periode_payroll_id),
        'total_bpjs_company', (select coalesce(sum(r.total_beban_bpjs_perusahaan), 0) from hrm.ringkasan_biaya r
                                where r.periode_payroll_id = new.periode_payroll_id),
        'total_pph21', (select coalesce(sum(r.total_pph21), 0) from hrm.ringkasan_biaya r
                         where r.periode_payroll_id = new.periode_payroll_id),
        'total_net', (select coalesce(sum(r.total_gaji_bersih), 0) from hrm.ringkasan_biaya r
                       where r.periode_payroll_id = new.periode_payroll_id),
        'cost_centers', (select coalesce(jsonb_agg(jsonb_build_object(
                                  'cost_center', r.kode_pusat_biaya,
                                  'headcount', r.jumlah_karyawan,
                                  'gross', r.total_bruto,
                                  'employer_bpjs', r.total_beban_bpjs_perusahaan,
                                  'employee_bpjs', r.total_potongan_bpjs_karyawan,
                                  'pph21', r.total_pph21,
                                  'other_deductions', r.total_potongan_lain,
                                  'net_pay', r.total_gaji_bersih,
                                  'total_cost', r.total_biaya_perusahaan)
                                order by r.kode_pusat_biaya), '[]'::jsonb)
                           from hrm.ringkasan_biaya r
                          where r.periode_payroll_id = new.periode_payroll_id)));
  end if;
  return new;
end $$;

create trigger trg_event_payroll
after update of status_periode on hrm.periode_payroll
for each row execute function hrm.trg_event_payroll();
