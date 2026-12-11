"""Penilaian kinerja, sertifikat, dan disiplin."""
from datetime import datetime, timedelta

from core import db
from core.errors import GagalPutus

# ---------- Kinerja, sertifikat, disiplin ----------

def penilaian(tahun, kuartal):
    return db.semua("""
        select pk.*, k.nama_lengkap as nama, j.nama_jabatan as jabatan, p.nama_lengkap as penilai
          from hrm.penilaian_kinerja pk join hrm.karyawan k using (karyawan_id)
          join hrm.jabatan j on j.jabatan_id = k.jabatan_id join hrm.karyawan p on p.karyawan_id = pk.penilai_id
         where pk.tahun = %s and pk.kuartal = %s order by pk.skor_akhir desc""", (tahun, kuartal))


def kehadiran_kuartal(karyawan_id, tahun, kuartal):
    awal = datetime(tahun, 3 * kuartal - 2, 1).date()
    akhir = (datetime(tahun + (kuartal == 4), (3 * kuartal) % 12 + 1, 1) - timedelta(days=1)).date()
    r = db.satu("""select count(*) filter (where js.jadwal_id is not null) as jadwal,
                          count(*) filter (where a.status_absensi = 'HADIR') as tepat,
                          count(*) filter (where a.status_absensi in ('TERLAMBAT', 'SETENGAH_HARI')) as telat
                     from generate_series(%s::date, %s::date, interval '1 day') d
                     left join hrm.jadwal_shift js on js.karyawan_id = %s and js.tanggal = d::date and js.status_jadwal = 'TERJADWAL'
                     left join hrm.absensi a on a.karyawan_id = %s and a.tgl_absensi = d::date""",
                (awal, akhir, karyawan_id, karyawan_id))
    if not r["jadwal"]:
        return None
    return round(min(100, (r["tepat"] + 0.5 * r["telat"]) / r["jadwal"] * 100), 2)


def simpan_penilaian(penilai, karyawan_id, tahun, kuartal, kpi, perilaku, kehadiran, sumber, referensi):
    if karyawan_id == penilai:
        raise GagalPutus("Penilaian kinerja diri sendiri harus diisi orang lain.")
    for nilai in (kpi, perilaku, kehadiran):
        if not 0 <= nilai <= 100:
            raise GagalPutus("Nilai harus antara 0 dan 100.")
    if sumber not in ("CRM", "SCM", "INTERNAL"):
        raise GagalPutus("Pilih sumber KPI.")
    db.satu("""insert into hrm.penilaian_kinerja (karyawan_id, penilai_id, tahun, kuartal, nilai_kpi, nilai_perilaku,
                                                  nilai_kehadiran, sumber_kpi, referensi_kpi_external)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
               on conflict (karyawan_id, tahun, kuartal) do update
                  set penilai_id = excluded.penilai_id, nilai_kpi = excluded.nilai_kpi, nilai_perilaku = excluded.nilai_perilaku,
                      nilai_kehadiran = excluded.nilai_kehadiran, sumber_kpi = excluded.sumber_kpi,
                      referensi_kpi_external = excluded.referensi_kpi_external
               returning penilaian_id""",
            (karyawan_id, penilai, tahun, kuartal, kpi, perilaku, kehadiran, sumber, (referensi or "").strip() or None))
    return "Penilaian disimpan"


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
