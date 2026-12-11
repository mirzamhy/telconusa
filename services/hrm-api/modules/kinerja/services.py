"""Sertifikat dan disiplin karyawan."""

from core import db
from core.errors import GagalPutus

# ---------- Sertifikat, disiplin ----------

def sertifikat_semua(hari):
    return db.semua("""select s.*, k.nama_lengkap as nama, j.nama_jabatan as jabatan, s.tgl_kedaluwarsa - %s as sisa_hari
                         from hrm.sertifikat s join hrm.karyawan k using (karyawan_id) join hrm.jabatan j on j.jabatan_id = k.jabatan_id
                        order by s.status_sertifikat, s.tgl_kedaluwarsa nulls last""", (hari,))


def simpan_sertifikat(karyawan_id, jenis, nama, nomor, terbit, kedaluwarsa):
    if jenis not in ("K3_KETINGGIAN", "FIBER_OPTIK", "LISTRIK", "LAINNYA"):
        raise GagalPutus("Pilih jenis sertifikat.")
    if kedaluwarsa and kedaluwarsa <= terbit:
        raise GagalPutus("Tanggal kedaluwarsa harus setelah tanggal terbit.")
    if db.satu("select 1 from hrm.sertifikat where nomor_sertifikat = %s", (nomor.strip(),)):
        raise GagalPutus("Nomor sertifikat sudah terdaftar.")
    db.satu("""insert into hrm.sertifikat (karyawan_id, jenis_sertifikat, nama_sertifikat, nomor_sertifikat, tgl_terbit, tgl_kedaluwarsa)
               values (%s, %s, %s, %s, %s, %s) returning sertifikat_id""",
            (karyawan_id, jenis, nama.strip(), nomor.strip(), terbit, kedaluwarsa))
    return "Sertifikat disimpan"


def cabut_sertifikat(sertifikat_id):
    if not db.satu("""update hrm.sertifikat set status_sertifikat = 'DICABUT' where sertifikat_id = %s
                       and status_sertifikat = 'AKTIF' returning sertifikat_id""", (sertifikat_id,)):
        raise GagalPutus("Sertifikat sudah dicabut.")
    return "Sertifikat dicabut"


def disiplin_semua():
    return db.semua("""select ds.*, k.nama_lengkap as nama, j.nama_jabatan as jabatan, p.nama_lengkap as penetap
                         from hrm.disiplin ds join hrm.karyawan k using (karyawan_id)
                         join hrm.jabatan j on j.jabatan_id = k.jabatan_id join hrm.karyawan p on p.karyawan_id = ds.penetap_id
                        order by ds.status_sanksi, ds.tgl_mulai desc""")


def simpan_disiplin(penetap, karyawan_id, jenis, alasan, mulai, akhir):
    if karyawan_id == penetap:
        raise GagalPutus("Sanksi untuk diri sendiri harus ditetapkan orang lain.")
    if jenis not in ("TEGURAN_LISAN", "SP1", "SP2", "SP3", "SKORSING"):
        raise GagalPutus("Pilih jenis sanksi.")
    if not (alasan or "").strip():
        raise GagalPutus("Tulis alasan sanksi.")
    if akhir and akhir < mulai:
        raise GagalPutus("Tanggal akhir tidak boleh sebelum tanggal mulai.")
    if jenis == "SKORSING" and not akhir:
        raise GagalPutus("Skorsing wajib punya tanggal akhir.")
    db.satu("""insert into hrm.disiplin (karyawan_id, penetap_id, jenis_sanksi, alasan, tgl_mulai, tgl_akhir)
               values (%s, %s, %s, %s, %s, %s) returning disiplin_id""",
            (karyawan_id, penetap, jenis, alasan.strip()[:300], mulai, akhir))
    return "Sanksi dicatat" + (". Selama skorsing karyawan tidak muncul di daftar teknisi tersedia untuk CRM." if jenis == "SKORSING" else "")


def ubah_disiplin(disiplin_id, status):
    if status not in ("SELESAI", "DICABUT"):
        raise GagalPutus("Status tidak dikenal.")
    if not db.satu("""update hrm.disiplin set status_sanksi = %s where disiplin_id = %s and status_sanksi = 'AKTIF'
                       returning disiplin_id""", (status, disiplin_id)):
        raise GagalPutus("Sanksi sudah tidak aktif.")
    return "Sanksi " + ("diselesaikan" if status == "SELESAI" else "dicabut")
