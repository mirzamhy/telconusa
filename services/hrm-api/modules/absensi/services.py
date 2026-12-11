"""Absensi, shift, dan koreksi absensi."""
from datetime import datetime, time, timedelta

from core import db
from core.errors import GagalPutus
from core.waktu import WIB

from .schemas import JENIS_KOREKSI, KODE_STATUS

# ---------- Kehadiran tim (atasan) ----------

def rekap_tim(atasan_id, awal, akhir, hari):
    tim = db.semua("""select k.karyawan_id, k.nama_lengkap as nama, j.nama_jabatan as jabatan
                        from hrm.karyawan k join hrm.jabatan j using (jabatan_id)
                       where k.atasan_id = %s and k.status_kerja in ('AKTIF', 'PROBATION', 'ONBOARDING')
                       order by k.nama_lengkap""", (atasan_id,))
    hasil = []
    for t in tim:
        harian = db.semua("""
            select d::date as tanggal, a.status_absensi, a.menit_terlambat, js.jadwal_id is not null as terjadwal,
                   exists (select 1 from hrm.cuti c where c.karyawan_id = %(k)s and c.status_pengajuan = 'DISETUJUI'
                             and d::date between c.tgl_mulai and c.tgl_akhir) as cuti
              from generate_series(%(a)s::date, %(b)s::date, interval '1 day') d
              left join hrm.absensi a on a.karyawan_id = %(k)s and a.tgl_absensi = d::date
              left join hrm.jadwal_shift js on js.karyawan_id = %(k)s and js.tanggal = d::date and js.status_jadwal = 'TERJADWAL'
             order by d""", {"k": t["karyawan_id"], "a": awal, "b": akhir})
        sel = []
        for h in harian:
            if h["status_absensi"]:
                kode, kelas = KODE_STATUS[h["status_absensi"]], h["status_absensi"].lower()
            elif h["cuti"]:
                kode, kelas = "C", "cuti"
            elif h["terjadwal"] and h["tanggal"] < hari:
                kode, kelas = "!", "kosong"
            elif h["tanggal"] > hari:
                kode, kelas = "", "nanti"
            else:
                kode, kelas = "", "libur" if h["tanggal"].weekday() >= 5 else ""
            sel.append({"tanggal": h["tanggal"], "kode": kode, "kelas": kelas, "telat": h["menit_terlambat"]})
        lembur = db.satu("""select coalesce(sum(total_jam) filter (where status_pengajuan = 'DISETUJUI'), 0) as jam
                              from hrm.lembur where karyawan_id = %s and tanggal between %s and %s""",
                         (t["karyawan_id"], awal, akhir))["jam"]
        hasil.append({**t, "hari": sel, "lembur": lembur,
                      "hadir": sum(1 for s in sel if s["kelas"] == "hadir"),
                      "terlambat": sum(1 for s in sel if s["kelas"] == "terlambat"),
                      "cuti": sum(1 for s in sel if s["kelas"] in ("cuti", "sakit", "izin")),
                      "kosong": sum(1 for s in sel if s["kelas"] in ("kosong", "alpa")),
                      "menit": sum(s["telat"] or 0 for s in sel)})
    return hasil


# ---------- Absensi & shift (Staf HR) ----------

def daftar_shift():
    return db.semua("select * from hrm.shift order by jam_mulai, kode")


def karyawan_aktif():
    return db.semua("""select k.karyawan_id, k.nama_lengkap as nama, j.nama_jabatan as jabatan, j.kelompok_kerja,
                              d.nama_departemen as departemen, k.atasan_id, k.status_kerja
                         from hrm.karyawan k join hrm.jabatan j using (jabatan_id) join hrm.departemen d using (departemen_id)
                        where k.status_kerja in ('AKTIF', 'PROBATION', 'ONBOARDING') order by k.nama_lengkap""")


def jadwal_semua(senin, hari=7, kelompok=None):
    akhir = senin + timedelta(days=hari - 1)
    orang = [o for o in karyawan_aktif() if not kelompok or o["kelompok_kerja"] == kelompok]
    rows = db.semua("""select js.jadwal_id, js.karyawan_id, js.tanggal, js.lokasi_tugas, js.status_jadwal, s.kode, s.nama_shift, s.jam_mulai, s.jam_selesai
                         from hrm.jadwal_shift js join hrm.shift s using (shift_id)
                        where js.tanggal between %s and %s and js.status_jadwal <> 'BATAL'""", (senin, akhir))
    cuti = db.semua("""select c.karyawan_id, c.tgl_mulai, c.tgl_akhir, jc.nama_jenis, c.status_pengajuan
                         from hrm.cuti c join hrm.jenis_cuti jc using (jenis_cuti_id)
                        where c.status_pengajuan in ('DISETUJUI', 'DISETUJUI_TAHAP_1', 'DIAJUKAN')
                          and c.tgl_mulai <= %s and c.tgl_akhir >= %s""", (akhir, senin))
    hari_list = [senin + timedelta(days=i) for i in range(hari)]
    grid = {o["karyawan_id"]: [[] for _ in hari_list] for o in orang}
    for r in rows:
        if r["karyawan_id"] in grid:
            grid[r["karyawan_id"]][(r["tanggal"] - senin).days].append(dict(r, jenis="shift"))
    for c in cuti:
        if c["karyawan_id"] not in grid:
            continue
        for i, d in enumerate(hari_list):
            if c["tgl_mulai"] <= d <= c["tgl_akhir"]:
                grid[c["karyawan_id"]][i].append({"jenis": "cuti", "nama_shift": c["nama_jenis"],
                                                  "disetujui": c["status_pengajuan"] == "DISETUJUI"})
    return orang, hari_list, grid


def atur_shift(karyawan_ids, mulai, akhir, shift_kode, lokasi, lewati_akhir_pekan, hari):
    if not karyawan_ids:
        raise GagalPutus("Pilih minimal satu karyawan.")
    if akhir < mulai or (akhir - mulai).days > 31:
        raise GagalPutus("Rentang tanggal tidak valid (paling panjang 31 hari).")
    if mulai < hari:
        raise GagalPutus("Jadwal hanya bisa diatur mulai hari ini.")
    n = 0
    with db.transaksi() as conn:
        if shift_kode == "KOSONG":
            r = conn.execute("""update hrm.jadwal_shift set status_jadwal = 'BATAL'
                                 where karyawan_id = any(%s) and tanggal between %s and %s
                                   and not exists (select 1 from hrm.absensi a where a.jadwal_id = jadwal_shift.jadwal_id)
                                returning jadwal_id""", (karyawan_ids, mulai, akhir)).fetchall()
            return f"{len(r)} jadwal dikosongkan"
        s = conn.execute("select shift_id from hrm.shift where kode = %s", (shift_kode,)).fetchone()
        if not s:
            raise GagalPutus("Pilih shift.")
        d = mulai
        while d <= akhir:
            if not (lewati_akhir_pekan and d.weekday() >= 5):
                for kid in karyawan_ids:
                    conn.execute("""insert into hrm.jadwal_shift (karyawan_id, shift_id, tanggal, lokasi_tugas)
                                    values (%s, %s, %s, %s)
                                    on conflict (karyawan_id, tanggal) do update
                                       set shift_id = excluded.shift_id, lokasi_tugas = excluded.lokasi_tugas,
                                           status_jadwal = 'TERJADWAL'""",
                                 (kid, s["shift_id"], d, (lokasi or "").strip() or None))
                    n += 1
            d += timedelta(days=1)
    return f"{n} jadwal disimpan"


def antrean_koreksi():
    return db.semua("""
        select ka.*, k.nama_lengkap as nama, j.nama_jabatan as jabatan, a.jam_masuk, a.jam_pulang, a.status_absensi,
               s.nama_shift, s.jam_mulai as shift_mulai, s.jam_selesai as shift_selesai
          from hrm.koreksi_absensi ka
          join hrm.karyawan k on k.karyawan_id = ka.karyawan_id
          join hrm.jabatan j on j.jabatan_id = k.jabatan_id
          left join hrm.absensi a on a.absensi_id = ka.absensi_id
          left join hrm.jadwal_shift js on js.karyawan_id = ka.karyawan_id and js.tanggal = ka.tanggal
          left join hrm.shift s on s.shift_id = js.shift_id
         where ka.status_koreksi = 'DIAJUKAN' order by ka.tgl_pengajuan""")


def _periode_terkunci(conn, tanggal):
    return conn.execute("""select kode_periode from hrm.periode_payroll where %s between periode_mulai and periode_akhir
                             and status_periode not in ('DRAFT') limit 1""", (tanggal,)).fetchone()


def putuskan_koreksi(saya, koreksi_id, setuju):
    with db.transaksi() as conn:
        ka = conn.execute("select * from hrm.koreksi_absensi where koreksi_id = %s for update", (koreksi_id,)).fetchone()
        if not ka or ka["status_koreksi"] != "DIAJUKAN":
            raise GagalPutus("Koreksi ini sudah diputuskan.")
        if ka["pengaju_id"] == saya:
            raise GagalPutus("Koreksi absen milik sendiri harus diputuskan Staf HR lain.")
        if not setuju:
            conn.execute("update hrm.koreksi_absensi set status_koreksi = 'DITOLAK', penyetuju_id = %s where koreksi_id = %s",
                         (saya, koreksi_id))
            return "Koreksi ditolak"
        terkunci = _periode_terkunci(conn, ka["tanggal"])
        if terkunci:
            raise GagalPutus(f"Payroll {terkunci['kode_periode']} untuk tanggal itu sudah dihitung. Koreksi masuk periode berikutnya lewat Staf Payroll.")
        js = conn.execute("""select js.jadwal_id, s.jam_mulai, s.toleransi_menit from hrm.jadwal_shift js join hrm.shift s using (shift_id)
                              where js.karyawan_id = %s and js.tanggal = %s""", (ka["karyawan_id"], ka["tanggal"])).fetchone()
        ab = conn.execute("select * from hrm.absensi where karyawan_id = %s and tgl_absensi = %s for update",
                          (ka["karyawan_id"], ka["tanggal"])).fetchone()
        masuk = ka["jam_masuk_usulan"] or (ab["jam_masuk"] if ab else None)
        pulang = ka["jam_pulang_usulan"] or (ab["jam_pulang"] if ab else None)
        telat = 0
        if masuk and js and ka["jenis_koreksi"] != "UBAH_STATUS":
            menit = int((masuk - datetime.combine(ka["tanggal"], js["jam_mulai"], WIB)).total_seconds() // 60)
            telat = menit if menit > js["toleransi_menit"] else 0
        status = "TERLAMBAT" if telat else "HADIR"
        if ab:
            conn.execute("""update hrm.absensi set jam_masuk = %s, jam_pulang = %s, status_absensi = %s, menit_terlambat = %s,
                                   metode_absensi = 'KOREKSI' where absensi_id = %s""",
                         (masuk, pulang, status, telat, ab["absensi_id"]))
        else:
            conn.execute("""insert into hrm.absensi (karyawan_id, jadwal_id, tgl_absensi, jam_masuk, jam_pulang, metode_absensi,
                                                     status_absensi, menit_terlambat)
                            values (%s, %s, %s, %s, %s, 'KOREKSI', %s, %s)""",
                         (ka["karyawan_id"], js["jadwal_id"] if js else None, ka["tanggal"], masuk, pulang, status, telat))
        conn.execute("update hrm.koreksi_absensi set status_koreksi = 'DISETUJUI', penyetuju_id = %s where koreksi_id = %s",
                     (saya, koreksi_id))
    return "Koreksi disetujui dan absensi diperbarui"


def rekap_hari(hari):
    return db.semua("""
        select k.karyawan_id, k.nama_lengkap as nama, d.nama_departemen as departemen, a.jam_masuk, a.jam_pulang,
               a.status_absensi, a.menit_terlambat, a.metode_absensi, s.nama_shift, s.jam_mulai
          from hrm.karyawan k join hrm.jabatan j using (jabatan_id) join hrm.departemen d using (departemen_id)
          left join hrm.absensi a on a.karyawan_id = k.karyawan_id and a.tgl_absensi = %(h)s
          left join hrm.jadwal_shift js on js.karyawan_id = k.karyawan_id and js.tanggal = %(h)s and js.status_jadwal = 'TERJADWAL'
          left join hrm.shift s on s.shift_id = js.shift_id
         where k.status_kerja in ('AKTIF', 'PROBATION', 'ONBOARDING')
         order by a.jam_masuk nulls last, k.nama_lengkap""", {"h": hari})


def _waktu(hari, jam_teks=None):
    """Gabungkan tanggal kerja dengan jam sekarang (atau jam teks HH:MM) dalam WIB."""
    j = time.fromisoformat(jam_teks) if jam_teks else datetime.now(WIB).time().replace(microsecond=0)
    return datetime.combine(hari, j, WIB)


def jadwal_hari(karyawan_id, hari):
    return db.satu("""select js.jadwal_id, js.lokasi_tugas, s.nama_shift, s.jam_mulai, s.jam_selesai, s.toleransi_menit
                        from hrm.jadwal_shift js join hrm.shift s using (shift_id)
                       where js.karyawan_id = %s and js.tanggal = %s and js.status_jadwal = 'TERJADWAL'""",
                   (karyawan_id, hari))


def absen_masuk(karyawan_id, hari):
    j = jadwal_hari(karyawan_id, hari)
    masuk = _waktu(hari)
    terlambat = 0
    if j:
        mulai = datetime.combine(hari, j["jam_mulai"], WIB)
        menit = int((masuk - mulai).total_seconds() // 60)
        terlambat = menit if menit > j["toleransi_menit"] else 0
    with db.transaksi() as conn:
        if conn.execute("select 1 from hrm.absensi where karyawan_id = %s and tgl_absensi = %s",
                        (karyawan_id, hari)).fetchone():
            raise GagalPutus("Absen masuk hari ini sudah tercatat.")
        if conn.execute("""select 1 from hrm.cuti where karyawan_id = %s and status_pengajuan = 'DISETUJUI'
                             and %s between tgl_mulai and tgl_akhir""", (karyawan_id, hari)).fetchone():
            raise GagalPutus("Hari ini Anda tercatat cuti, jadi tidak perlu absen.")
        conn.execute("""insert into hrm.absensi (karyawan_id, jadwal_id, tgl_absensi, jam_masuk, metode_absensi,
                                                 status_absensi, menit_terlambat)
                        values (%s, %s, %s, %s, 'WEB', %s, %s)""",
                     (karyawan_id, j["jadwal_id"] if j else None, hari, masuk,
                      "TERLAMBAT" if terlambat else "HADIR", terlambat))
    jam = f"{masuk.hour:02d}.{masuk.minute:02d}"
    return f"Absen masuk {jam} tercatat" + (f", terlambat {terlambat} menit" if terlambat else "")


def absen_pulang(karyawan_id, hari):
    pulang = _waktu(hari)
    r = db.satu("""update hrm.absensi set jam_pulang = %s
                    where karyawan_id = %s and tgl_absensi = %s and jam_masuk is not null and jam_pulang is null
                      and jam_masuk <= %s
                   returning jam_pulang""", (pulang, karyawan_id, hari, pulang))
    if not r:
        raise GagalPutus("Belum ada absen masuk hari ini, atau absen pulang sudah tercatat.")
    return f"Absen pulang {pulang.hour:02d}.{pulang.minute:02d} tercatat"


def riwayat_absen(karyawan_id, awal, akhir):
    return db.semua("""
        select d::date as tanggal, a.absensi_id, a.jam_masuk, a.jam_pulang, a.status_absensi, a.menit_terlambat, a.metode_absensi,
               s.nama_shift, s.jam_mulai, s.jam_selesai, js.lokasi_tugas,
               (select ka.status_koreksi from hrm.koreksi_absensi ka where ka.karyawan_id = %(k)s and ka.tanggal = d::date
                 order by ka.tgl_pengajuan desc limit 1) as koreksi
          from generate_series(%(a)s::date, %(b)s::date, interval '1 day') d
          left join hrm.absensi a on a.karyawan_id = %(k)s and a.tgl_absensi = d::date
          left join hrm.jadwal_shift js on js.karyawan_id = %(k)s and js.tanggal = d::date and js.status_jadwal = 'TERJADWAL'
          left join hrm.shift s on s.shift_id = js.shift_id
         order by d desc""", {"k": karyawan_id, "a": awal, "b": akhir})


def rekap_absen(karyawan_id, awal, akhir):
    return db.satu("""select count(*) filter (where status_absensi = 'HADIR') as hadir,
                             count(*) filter (where status_absensi = 'TERLAMBAT') as terlambat,
                             count(*) filter (where status_absensi in ('CUTI','SAKIT','IZIN')) as cuti,
                             count(*) filter (where status_absensi = 'ALPA') as alpa,
                             coalesce(sum(menit_terlambat), 0) as menit_terlambat
                        from hrm.absensi where karyawan_id = %s and tgl_absensi between %s and %s""",
                   (karyawan_id, awal, akhir))


def ajukan_koreksi(karyawan_id, tanggal, jenis, jam_masuk, jam_pulang, alasan, hari):
    if jenis not in JENIS_KOREKSI:
        raise GagalPutus("Pilih jenis koreksi.")
    if tanggal > hari:
        raise GagalPutus("Koreksi hanya untuk tanggal yang sudah lewat atau hari ini.")
    if (hari - tanggal).days > 30:
        raise GagalPutus("Koreksi hanya bisa diajukan paling lama 30 hari setelah tanggalnya.")
    if not (alasan or "").strip():
        raise GagalPutus("Tulis alasan koreksi.")
    if jenis in ("LUPA_MASUK", "LUPA_ABSEN") and not jam_masuk:
        raise GagalPutus("Isi jam masuk yang benar.")
    if jenis in ("LUPA_PULANG", "LUPA_ABSEN") and not jam_pulang:
        raise GagalPutus("Isi jam pulang yang benar.")
    with db.transaksi() as conn:
        if conn.execute("""select 1 from hrm.koreksi_absensi where karyawan_id = %s and tanggal = %s
                             and status_koreksi = 'DIAJUKAN'""", (karyawan_id, tanggal)).fetchone():
            raise GagalPutus("Koreksi untuk tanggal itu masih menunggu Staf HR.")
        ab = conn.execute("select absensi_id from hrm.absensi where karyawan_id = %s and tgl_absensi = %s",
                          (karyawan_id, tanggal)).fetchone()
        conn.execute("""insert into hrm.koreksi_absensi (karyawan_id, tanggal, absensi_id, pengaju_id, jenis_koreksi,
                                                         jam_masuk_usulan, jam_pulang_usulan, alasan)
                        values (%s, %s, %s, %s, %s, %s, %s, %s)""",
                     (karyawan_id, tanggal, ab["absensi_id"] if ab else None, karyawan_id, jenis,
                      _waktu(tanggal, jam_masuk) if jam_masuk else None,
                      _waktu(tanggal, jam_pulang) if jam_pulang else None, alasan.strip()[:300]))
    return "Koreksi diajukan, menunggu Staf HR"


def koreksi_saya(karyawan_id):
    return db.semua("""select ka.*, p.nama_lengkap as penyetuju from hrm.koreksi_absensi ka
                         left join hrm.karyawan p on p.karyawan_id = ka.penyetuju_id
                        where ka.karyawan_id = %s order by ka.tgl_pengajuan desc limit 10""", (karyawan_id,))


def jadwal_rentang(karyawan_id, awal, akhir):
    return db.semua("""
        select d::date as tanggal, js.status_jadwal, js.lokasi_tugas, s.kode, s.nama_shift, s.jam_mulai, s.jam_selesai,
               (select jc.nama_jenis from hrm.cuti c join hrm.jenis_cuti jc using (jenis_cuti_id)
                 where c.karyawan_id = %(k)s and c.status_pengajuan in ('DISETUJUI', 'DISETUJUI_TAHAP_1', 'DIAJUKAN')
                   and d::date between c.tgl_mulai and c.tgl_akhir limit 1) as cuti,
               (select c.status_pengajuan from hrm.cuti c
                 where c.karyawan_id = %(k)s and c.status_pengajuan in ('DISETUJUI', 'DISETUJUI_TAHAP_1', 'DIAJUKAN')
                   and d::date between c.tgl_mulai and c.tgl_akhir limit 1) as status_cuti
          from generate_series(%(a)s::date, %(b)s::date, interval '1 day') d
          left join hrm.jadwal_shift js on js.karyawan_id = %(k)s and js.tanggal = d::date
          left join hrm.shift s on s.shift_id = js.shift_id
         order by d""", {"k": karyawan_id, "a": awal, "b": akhir})
