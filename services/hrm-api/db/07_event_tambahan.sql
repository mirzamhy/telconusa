-- 07 Event tambahan untuk database yang SUDAH berjalan (Supabase lama).
-- Menambah employee.updated (ke semua modul) dan leave.approved (ke CRM).
-- Database baru tidak perlu file ini: isinya sudah ada di 03_view_dan_fungsi.sql.
-- Aman dijalankan berulang kali.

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

drop trigger if exists trg_event_karyawan on hrm.karyawan;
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

drop trigger if exists trg_event_cuti on hrm.cuti;
create trigger trg_event_cuti
after update of status_pengajuan on hrm.cuti
for each row execute function hrm.trg_event_cuti();
