"""Data karyawan: daftar, profil, ubah data, kontrak, offboarding."""
import re
from datetime import timedelta

from core import db
from modules.karyawan.akses import siapkan_akses
from core.errors import GagalPutus
from modules.absensi.services import karyawan_aktif

from .schemas import JENIS_KONTRAK, PTKP


def daftar_karyawan(cari="", status="", departemen=""):
    return db.semua("""
        select k.karyawan_id, k.nama_lengkap as nama, k.email_kantor, j.nama_jabatan as jabatan,
               d.nama_departemen as departemen, a.nama_area as area, k.tgl_masuk, k.status_kerja,
               exists (select 1 from hrm.tugas_tiket t
                        where t.karyawan_id = k.karyawan_id and t.status = 'DITUGASKAN') as ditugaskan
          from hrm.karyawan k
          join hrm.jabatan j using (jabatan_id)
          join hrm.departemen d using (departemen_id)
          left join hrm.area_kerja a using (area_id)
         where (k.nama_lengkap ilike %(q)s or k.karyawan_id ilike %(q)s or j.nama_jabatan ilike %(q)s)
           and (%(s)s = '' or k.status_kerja = %(s)s)
           and (%(d)s = '' or d.nama_departemen = %(d)s)
         order by k.karyawan_id""", {"q": f"%{cari}%", "s": status, "d": departemen})


def ringkasan_karyawan(hari):
    r = db.satu("""select count(*) as total,
                          count(*) filter (where status_kerja = 'AKTIF') as aktif,
                          count(*) filter (where status_kerja = 'PROBATION') as probation,
                          count(*) filter (where status_kerja = 'ONBOARDING') as onboarding,
                          count(*) filter (where status_kerja in ('SUSPENDED', 'RESIGNED', 'TERMINATED')) as lain,
                          count(*) filter (where date_trunc('month', tgl_masuk) = date_trunc('month', %s::date)) as baru
                     from hrm.karyawan""", (hari,))
    percobaan = db.semua("""select k.nama_lengkap as nama, kk.tgl_akhir from hrm.kontrak_kerja kk
                              join hrm.karyawan k using (karyawan_id)
                             where kk.jenis_kontrak = 'PROBATION' and coalesce(kk.tgl_akhir, %s) >= %s
                             order by kk.tgl_akhir""", (hari, hari))
    return {**r, "percobaan": percobaan, "departemen": [d["nama_departemen"] for d in db.semua(
        "select nama_departemen from hrm.departemen order by nama_departemen")]}


def kontrak_berakhir(hari, hari_ke_depan=60):
    return db.semua("""select k.karyawan_id, k.nama_lengkap as nama, j.nama_jabatan as jabatan, kk.jenis_kontrak,
                              kk.tgl_akhir, kk.tgl_akhir - %s as sisa_hari
                         from hrm.kontrak_kerja kk join hrm.karyawan k using (karyawan_id)
                         join hrm.jabatan j on j.jabatan_id = k.jabatan_id
                        where kk.tgl_akhir between %s and %s order by kk.tgl_akhir""",
                    (hari, hari, hari + timedelta(days=hari_ke_depan)))


# ---------- Data karyawan ----------

def profil(karyawan_id, hari):
    k = db.satu("""select k.*, j.nama_jabatan as jabatan, j.kelompok_kerja, d.nama_departemen as departemen, d.kode_pusat_biaya,
                          a.nama_area as area, a.kode as area_kode, at.nama_lengkap as atasan
                     from hrm.karyawan k join hrm.jabatan j using (jabatan_id) join hrm.departemen d using (departemen_id)
                     left join hrm.area_kerja a using (area_id) left join hrm.karyawan at on at.karyawan_id = k.atasan_id
                    where k.karyawan_id = %s""", (karyawan_id,))
    if not k:
        return None
    return {
        "k": k,
        "kontrak": db.semua("""select kk.*, p.nama_lengkap as penyetuju from hrm.kontrak_kerja kk
                                 left join hrm.karyawan p on p.karyawan_id = kk.disetujui_oleh_id
                                where kk.karyawan_id = %s order by kk.tgl_mulai desc""", (karyawan_id,)),
        "sertifikat": db.semua("""select *, tgl_kedaluwarsa - %s as sisa_hari from hrm.sertifikat where karyawan_id = %s
                                   order by tgl_kedaluwarsa""", (hari, karyawan_id)),
        "offboarding": db.satu("""select * from hrm.offboarding where karyawan_id = %s and status_proses <> 'DIBATALKAN'
                                   order by tgl_pengajuan desc limit 1""", (karyawan_id,)),
        "disiplin": db.semua("select * from hrm.disiplin where karyawan_id = %s order by tgl_mulai desc", (karyawan_id,)),
        "bawahan": db.semua("""select karyawan_id, nama_lengkap as nama from hrm.karyawan where atasan_id = %s
                                and status_kerja in ('AKTIF','PROBATION','ONBOARDING') order by nama_lengkap""", (karyawan_id,)),
        "saldo": db.satu("""select sc.hak_hari, sc.terpakai_hari from hrm.saldo_cuti sc join hrm.jenis_cuti jc using (jenis_cuti_id)
                             where sc.karyawan_id = %s and sc.tahun = %s and jc.kode = 'TAHUNAN'""", (karyawan_id, hari.year)),
        "event": db.semua("""select jenis_event, status_proses, dibuat_pada from hrm.catatan_event
                              where referensi_id = %s order by dibuat_pada desc limit 5""", (karyawan_id,)),
    }


def pilihan_form():
    return {"jabatan": db.semua("""select j.jabatan_id, j.nama_jabatan, d.nama_departemen from hrm.jabatan j
                                     join hrm.departemen d using (departemen_id) order by d.nama_departemen, j.nama_jabatan"""),
            "area": db.semua("select area_id, kode, nama_area from hrm.area_kerja order by kode"),
            "atasan": karyawan_aktif()}


def id_karyawan_berikut(conn):
    r = conn.execute("select max(substr(karyawan_id, 5)::int) as n from hrm.karyawan").fetchone()
    return f"EMP-{(r['n'] or 0) + 1:04d}"


def tambah_karyawan(d, saya, password=None):
    """Tambah karyawan langsung (misalnya karyawan lama yang belum tercatat), tanpa lewat rekrutmen.

    d: nama, nik, jabatan_id, area_id, atasan_id, email, telepon, tgl_masuk, onboarding (bool),
       jenis_kontrak, kontrak_akhir, gaji, ptkp, bank, rekening.
    """
    nama = (d["nama"] or "").strip()
    nik = (d["nik"] or "").strip()
    email = (d["email"] or "").strip().lower() or None
    jenis, akhir, mulai = d["jenis_kontrak"], d["kontrak_akhir"], d["tgl_masuk"]
    if len(nama) < 3:
        raise GagalPutus("Tulis nama lengkap karyawan.")
    if nik and not re.fullmatch(r"[0-9]{16}", nik):
        raise GagalPutus("NIK harus 16 angka.")
    if d["gaji"] <= 0:
        raise GagalPutus("Gaji pokok harus lebih dari nol.")
    if d["ptkp"] not in PTKP:
        raise GagalPutus("Pilih status PTKP.")
    if jenis not in JENIS_KONTRAK:
        raise GagalPutus("Pilih jenis kontrak.")
    if jenis == "PROBATION" and not akhir:
        akhir = mulai + timedelta(days=89)
    if jenis == "PKWT" and not akhir:
        raise GagalPutus("Kontrak PKWT wajib punya tanggal akhir.")
    if jenis == "PKWTT":
        akhir = None
    if akhir and akhir < mulai:
        raise GagalPutus("Tanggal akhir kontrak tidak boleh sebelum tanggal masuk.")
    if d["onboarding"]:
        status = "ONBOARDING"
    else:
        status = "PROBATION" if jenis == "PROBATION" else "AKTIF"

    with db.transaksi() as conn:
        if not conn.execute("select 1 from hrm.jabatan where jabatan_id = %s", (d["jabatan_id"],)).fetchone():
            raise GagalPutus("Jabatan tidak ditemukan.")
        if d["atasan_id"] and not conn.execute(
                """select 1 from hrm.karyawan where karyawan_id = %s
                    and status_kerja in ('AKTIF','PROBATION','ONBOARDING')""", (d["atasan_id"],)).fetchone():
            raise GagalPutus("Atasan tidak ditemukan atau sudah tidak aktif.")
        if email and conn.execute("select 1 from hrm.karyawan where email_kantor = %s", (email,)).fetchone():
            raise GagalPutus(f"Email {email} sudah dipakai karyawan lain.")
        if nik and conn.execute("select 1 from hrm.karyawan where nik = %s", (nik,)).fetchone():
            raise GagalPutus("NIK ini sudah terdaftar.")
        kid = id_karyawan_berikut(conn)
        conn.execute("""insert into hrm.karyawan (karyawan_id, nik, nama_lengkap, jabatan_id, area_id, atasan_id, email_kantor,
                                                  no_telepon, tgl_masuk, status_kerja, gaji_pokok, status_ptkp, nama_bank,
                                                  nomor_rekening)
                        values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                     (kid, nik or None, nama, d["jabatan_id"], d["area_id"] or None, d["atasan_id"] or None, email,
                      (d["telepon"] or "").strip() or None, mulai, status, d["gaji"], d["ptkp"],
                      (d["bank"] or "").strip() or None, (d["rekening"] or "").strip() or None))
        conn.execute("""insert into hrm.kontrak_kerja (karyawan_id, jenis_kontrak, tgl_mulai, tgl_akhir, disetujui_oleh_id)
                        values (%s, %s, %s, %s, %s)""", (kid, jenis, mulai, akhir, saya))
        if status == "ONBOARDING":
            conn.execute("insert into hrm.onboarding (karyawan_id, tgl_mulai) values (%s, %s)", (kid, mulai))
        akses = siapkan_akses(conn, kid, password)
    return kid, akses


def ubah_karyawan(karyawan_id, jabatan_id, area_id, atasan_id, gaji, ptkp, bank, rekening, email):
    if atasan_id == karyawan_id:
        raise GagalPutus("Atasan tidak boleh diri sendiri.")
    if gaji <= 0:
        raise GagalPutus("Gaji pokok harus lebih dari nol.")
    if atasan_id:
        # Cegah lingkaran atasan: calon atasan tidak boleh bawahan (langsung atau tidak) karyawan ini.
        lingkar = db.satu("""with recursive b as (select karyawan_id from hrm.karyawan where atasan_id = %s
                                                  union select k.karyawan_id from hrm.karyawan k join b on k.atasan_id = b.karyawan_id)
                             select 1 from b where karyawan_id = %s""", (karyawan_id, atasan_id))
        if lingkar:
            raise GagalPutus("Calon atasan adalah bawahan karyawan ini.")
    db.satu("""update hrm.karyawan set jabatan_id = %s, area_id = %s, atasan_id = %s, gaji_pokok = %s, status_ptkp = %s,
                      nama_bank = %s, nomor_rekening = %s, email_kantor = %s
                where karyawan_id = %s returning karyawan_id""",
            (jabatan_id, area_id or None, atasan_id or None, gaji, ptkp or None, (bank or "").strip() or None,
             (rekening or "").strip() or None, (email or "").strip().lower() or None, karyawan_id))
    return "Data karyawan disimpan. Gaji baru berlaku untuk periode payroll yang belum dihitung."


def tambah_kontrak(karyawan_id, jenis, mulai, akhir, saya):
    if jenis not in ("PROBATION", "PKWT", "PKWTT"):
        raise GagalPutus("Pilih jenis kontrak.")
    if jenis != "PKWTT" and not akhir:
        raise GagalPutus("Kontrak probation dan PKWT wajib punya tanggal akhir.")
    if akhir and akhir < mulai:
        raise GagalPutus("Tanggal akhir tidak boleh sebelum tanggal mulai.")
    if karyawan_id == saya:
        raise GagalPutus("Kontrak sendiri harus disetujui orang lain.")
    with db.transaksi() as conn:
        conn.execute("""update hrm.kontrak_kerja set tgl_akhir = %s - 1
                         where karyawan_id = %s and (tgl_akhir is null or tgl_akhir >= %s) and tgl_mulai < %s""",
                     (mulai, karyawan_id, mulai, mulai))
        conn.execute("""insert into hrm.kontrak_kerja (karyawan_id, jenis_kontrak, tgl_mulai, tgl_akhir, disetujui_oleh_id)
                        values (%s, %s, %s, %s, %s)""", (karyawan_id, jenis, mulai, akhir, saya))
        if jenis in ("PKWT", "PKWTT"):
            conn.execute("update hrm.karyawan set status_kerja = 'AKTIF' where karyawan_id = %s and status_kerja = 'PROBATION'",
                         (karyawan_id,))
    return f"Kontrak {jenis} dicatat"


def ajukan_offboarding(karyawan_id, jenis, efektif, alasan, hari):
    if jenis not in ("RESIGN", "PHK", "KONTRAK_HABIS"):
        raise GagalPutus("Pilih jenis keluar.")
    if efektif < hari:
        raise GagalPutus("Tanggal efektif tidak boleh sudah lewat.")
    if jenis == "RESIGN" and (efektif - hari).days < 30:
        raise GagalPutus("Resign diajukan minimal 30 hari sebelum tanggal efektif (blueprint).")
    if not (alasan or "").strip():
        raise GagalPutus("Tulis alasan keluar.")
    with db.transaksi() as conn:
        masuk = conn.execute("select tgl_masuk from hrm.karyawan where karyawan_id = %s", (karyawan_id,)).fetchone()
        if masuk and efektif < masuk["tgl_masuk"]:
            raise GagalPutus("Tanggal efektif tidak boleh sebelum tanggal mulai kerja.")
        if conn.execute("""select 1 from hrm.offboarding where karyawan_id = %s and status_proses in ('DIAJUKAN', 'DIPROSES')""",
                        (karyawan_id,)).fetchone():
            raise GagalPutus("Offboarding karyawan ini sudah berjalan.")
        conn.execute("""insert into hrm.offboarding (karyawan_id, jenis_keluar, tgl_pengajuan, tgl_efektif, alasan, status_proses)
                        values (%s, %s, %s, %s, %s, 'DIPROSES')""", (karyawan_id, jenis, hari, efektif, alasan.strip()[:300]))
    return "Offboarding dicatat. Event employee.offboarding dikirim ke CRM, SCM, dan Finance."


def selesai_offboarding(karyawan_id, hari):
    with db.transaksi() as conn:
        o = conn.execute("""select * from hrm.offboarding where karyawan_id = %s and status_proses in ('DIAJUKAN', 'DIPROSES')
                             for update""", (karyawan_id,)).fetchone()
        if not o:
            raise GagalPutus("Tidak ada offboarding yang berjalan.")
        if o["tgl_efektif"] > hari:
            raise GagalPutus(f"Offboarding baru bisa diselesaikan pada tanggal efektif {o['tgl_efektif']:%d-%m-%Y}.")
        conn.execute("update hrm.offboarding set status_proses = 'SELESAI' where offboarding_id = %s", (o["offboarding_id"],))
        conn.execute("""update hrm.karyawan set status_kerja = %s, tgl_keluar = %s where karyawan_id = %s""",
                     ("RESIGNED" if o["jenis_keluar"] == "RESIGN" else "TERMINATED", o["tgl_efektif"], karyawan_id))
        conn.execute("update hrm.pengguna set is_aktif = false where karyawan_id = %s", (karyawan_id,))
    return "Karyawan dinonaktifkan. Event employee.terminated dikirim dan akses dashboard ditutup."


def batal_offboarding(karyawan_id):
    if not db.satu("""update hrm.offboarding set status_proses = 'DIBATALKAN' where karyawan_id = %s
                       and status_proses in ('DIAJUKAN', 'DIPROSES') returning offboarding_id""", (karyawan_id,)):
        raise GagalPutus("Tidak ada offboarding yang berjalan.")
    return "Offboarding dibatalkan"
