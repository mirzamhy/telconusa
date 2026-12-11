"""Pelamar, seleksi, penerimaan karyawan baru, dan onboarding."""
from datetime import timedelta

from core import db
from core.errors import GagalPutus
from modules.karyawan.akses import siapkan_akses
from modules.karyawan.services import id_karyawan_berikut

from .schemas import TAHAP_SELEKSI


def daftar_pelamar():
    return db.semua("""
        select p.*, j.nama_jabatan as jabatan, d.nama_departemen as departemen, d.kode_pusat_biaya,
               (select s.tahap_seleksi || ':' || s.hasil_seleksi from hrm.seleksi_pelamar s where s.pelamar_id = p.pelamar_id
                 order by array_position(array['BERKAS','TES','WAWANCARA','PENAWARAN'], s.tahap_seleksi) desc limit 1) as tahap_terakhir,
               (select k.karyawan_id from hrm.karyawan k where k.pelamar_id = p.pelamar_id) as karyawan_id
          from hrm.pelamar p join hrm.jabatan j using (jabatan_id) join hrm.departemen d using (departemen_id)
         order by p.tgl_melamar desc""")


def seleksi_pelamar(pelamar_id):
    return db.semua("select * from hrm.seleksi_pelamar where pelamar_id = %s order by tgl_seleksi", (pelamar_id,))


def tambah_pelamar(jabatan_id, nama, email, telepon, hari):
    if not nama.strip() or "@" not in email:
        raise GagalPutus("Isi nama dan email pelamar yang valid.")
    db.satu("""insert into hrm.pelamar (jabatan_id, nama_lengkap, email, no_telepon, tgl_melamar)
               values (%s, %s, %s, %s, %s) returning pelamar_id""",
            (jabatan_id, nama.strip(), email.strip().lower(), (telepon or "").strip() or None, hari))
    return f"Pelamar {nama.strip()} ditambahkan"


def catat_seleksi(pelamar_id, tahap, hasil, catatan, hari):
    if tahap not in TAHAP_SELEKSI or hasil not in ("LULUS", "TIDAK_LULUS", "MENUNGGU"):
        raise GagalPutus("Pilih tahap dan hasil seleksi.")
    with db.transaksi() as conn:
        p = conn.execute("select * from hrm.pelamar where pelamar_id = %s for update", (pelamar_id,)).fetchone()
        if not p or p["status_lamaran"] in ("DITERIMA", "DITOLAK", "MUNDUR"):
            raise GagalPutus("Lamaran ini sudah selesai.")
        conn.execute("""insert into hrm.seleksi_pelamar (pelamar_id, tahap_seleksi, tgl_seleksi, hasil_seleksi, catatan)
                        values (%s, %s, %s, %s, %s)
                        on conflict (pelamar_id, tahap_seleksi) do update
                           set hasil_seleksi = excluded.hasil_seleksi, catatan = excluded.catatan, tgl_seleksi = excluded.tgl_seleksi""",
                     (pelamar_id, tahap, hari, hasil, (catatan or "").strip() or None))
        status = ("DITOLAK" if hasil == "TIDAK_LULUS" else
                  "DITAWARI" if tahap == "PENAWARAN" and hasil == "LULUS" else "SELEKSI")
        conn.execute("update hrm.pelamar set status_lamaran = %s where pelamar_id = %s", (status, pelamar_id))
    return f"Tahap {tahap.lower()} dicatat"


def mundur(pelamar_id):
    if not db.satu("""update hrm.pelamar set status_lamaran = 'MUNDUR' where pelamar_id = %s
                       and status_lamaran in ('BARU', 'SELEKSI', 'DITAWARI') returning pelamar_id""", (pelamar_id,)):
        raise GagalPutus("Lamaran ini sudah selesai.")
    return "Pelamar dicatat mundur"


def terima_pelamar(pelamar_id, tgl_masuk, gaji, area_id, atasan_id, ptkp, saya, password=None):
    """Pelamar yang lolos penawaran menjadi karyawan ONBOARDING. Trigger database menulis employee.hired."""
    if gaji <= 0:
        raise GagalPutus("Isi gaji pokok.")
    with db.transaksi() as conn:
        p = conn.execute("select * from hrm.pelamar where pelamar_id = %s for update", (pelamar_id,)).fetchone()
        if not p or p["status_lamaran"] != "DITAWARI":
            raise GagalPutus("Hanya pelamar yang sudah lolos tahap penawaran yang bisa diterima.")
        kid = id_karyawan_berikut(conn)
        email = conn.execute("select 1 from hrm.karyawan where email_kantor = %s", (p["email"],)).fetchone()
        conn.execute("""insert into hrm.karyawan (karyawan_id, nama_lengkap, jabatan_id, area_id, atasan_id, pelamar_id,
                                                  email_kantor, no_telepon, tgl_masuk, status_kerja, gaji_pokok, status_ptkp)
                        values (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'ONBOARDING', %s, %s)""",
                     (kid, p["nama_lengkap"], p["jabatan_id"], area_id, atasan_id or None, pelamar_id,
                      None if email else p["email"], p["no_telepon"], tgl_masuk, gaji, ptkp))
        conn.execute("update hrm.pelamar set status_lamaran = 'DITERIMA' where pelamar_id = %s", (pelamar_id,))
        conn.execute("insert into hrm.onboarding (karyawan_id, tgl_mulai) values (%s, %s)", (kid, tgl_masuk))
        conn.execute("""insert into hrm.kontrak_kerja (karyawan_id, jenis_kontrak, tgl_mulai, tgl_akhir, disetujui_oleh_id)
                        values (%s, 'PROBATION', %s, %s, %s)""",
                     (kid, tgl_masuk, tgl_masuk + timedelta(days=89), saya if saya != kid else None))
        akses = siapkan_akses(conn, kid, password)
    return kid, akses, (None if email else p["email"])


def daftar_onboarding():
    return db.semua("""select o.*, k.nama_lengkap as nama, j.nama_jabatan as jabatan, k.status_kerja,
                              (select count(*) from hrm.pengguna u where u.karyawan_id = k.karyawan_id) as punya_akun,
                              (select count(*) from hrm.jadwal_shift js where js.karyawan_id = k.karyawan_id) as punya_jadwal,
                              (select count(*) from hrm.saldo_cuti sc where sc.karyawan_id = k.karyawan_id) as punya_saldo,
                              k.nomor_rekening is not null as punya_rekening
                         from hrm.onboarding o join hrm.karyawan k using (karyawan_id) join hrm.jabatan j using (jabatan_id)
                        order by o.status_proses, o.tgl_mulai desc""")


def selesai_onboarding(karyawan_id, hari):
    with db.transaksi() as conn:
        o = conn.execute("""update hrm.onboarding set status_proses = 'SELESAI', tgl_selesai = %s
                             where karyawan_id = %s and status_proses = 'BERJALAN' returning onboarding_id""",
                         (hari, karyawan_id)).fetchone()
        if not o:
            raise GagalPutus("Onboarding ini sudah selesai.")
        conn.execute("update hrm.karyawan set status_kerja = 'PROBATION' where karyawan_id = %s and status_kerja = 'ONBOARDING'",
                     (karyawan_id,))
    return "Onboarding selesai, karyawan masuk masa percobaan"
