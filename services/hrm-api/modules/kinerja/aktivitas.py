"""KPI bulanan dan linimasa kerja karyawan, dihitung di HRM dari event modul lain.

Sumber data (diisi event kontrak, jadi modul lain tidak perlu diubah):
  hrm.tugas_tiket        ticket.assigned / ticket.resolved / workorder.assigned (CRM)
  hrm.rating_teknisi     technician.rated (CRM)
  hrm.pemakaian_referral referral.used (CRM)
  hrm.catatan_event      ticket.created (CRM): alamat pemasangan yang dikunjungi teknisi
  hrm.absensi            absen masuk dan pulang

Periode KPI = periode payroll (tanggal 21 bulan sebelumnya s.d. tanggal 20), supaya angka di halaman KPI
sama dengan yang dibayar di slip: tiket selesai x INSENTIF_PER_TIKET dan referral x BONUS_REFERRAL_PER_USE.
Tiket ditugaskan dihitung pada tanggal ditugaskan, tiket selesai pada tanggal selesai, rating pada tanggal
dinilai, referral pada tanggal dipakai. Semua tanggal dibaca di zona Asia/Jakarta.
"""
from datetime import date, timedelta

from core import db
from modules.payroll.hitung import BONUS_REFERRAL_PER_USE, INSENTIF_PER_TIKET
from web.tampilan import WIB, angka

BOBOT_RATING = 0.7
BOBOT_SELESAI = 0.3
NAMA_BULAN = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September",
              "Oktober", "November", "Desember"]


def lama_teks(jam):
    """Durasi pengerjaan untuk ditampilkan: menit kalau kurang dari satu jam."""
    if jam is None:
        return "–"
    jam = float(jam)
    if jam < 1:
        menit = round(jam * 60)
        return f"{menit} menit" if menit else "< 1 menit"
    return f"{angka(round(jam, 1))} jam"


def periode(tahun, bulan):
    """Periode payroll bulan itu: 21 bulan sebelumnya s.d. 20 bulan itu."""
    akhir = date(tahun, bulan, 20)
    mulai = (akhir.replace(day=1) - timedelta(days=1)).replace(day=21)
    return {"tahun": tahun, "bulan": bulan, "kode": f"{tahun}-{bulan:02d}", "mulai": mulai, "akhir": akhir,
            "label": f"{NAMA_BULAN[bulan - 1]} {tahun}", "kode_payroll": f"PAY-{tahun}-{bulan:02d}"}


def periode_untuk(hari, kode=""):
    """Periode dari parameter ?bulan=YYYY-MM, atau periode yang memuat `hari`."""
    try:
        tahun, bulan = (int(x) for x in kode.split("-"))
        if 1 <= bulan <= 12 and 2000 <= tahun <= 2100:
            return periode(tahun, bulan)
    except ValueError:
        pass
    ke = hari.replace(day=1) + timedelta(days=32) if hari.day >= 21 else hari
    return periode(ke.year, ke.month)


def geser(p, n):
    """Periode n bulan sebelum (n<0) atau sesudah (n>0)."""
    i = p["tahun"] * 12 + p["bulan"] - 1 + n
    return periode(i // 12, i % 12 + 1)


def usulan_kpi(ditugaskan, selesai, rata_rating, jumlah_rating):
    """Skor KPI 0-100 untuk teknisi.

    Rating 1-5 dijadikan skala 100, penyelesaian = tiket selesai dibagi tiket ditugaskan (maks. 100%).
    Kalau keduanya ada: 70% rating + 30% penyelesaian. Kalau hanya satu, pakai yang ada.
    None kalau belum ada tiket selesai maupun rating: tiket yang masih dikerjakan bukan tanda kinerja buruk.
    """
    if not selesai and not jumlah_rating:
        return None
    nilai_rating = float(rata_rating) / 5 * 100 if jumlah_rating else None
    nilai_selesai = min(selesai / ditugaskan, 1) * 100 if ditugaskan else (100.0 if selesai else None)
    if nilai_rating is not None and nilai_selesai is not None:
        return round(BOBOT_RATING * nilai_rating + BOBOT_SELESAI * nilai_selesai, 2)
    if nilai_rating is not None:
        return round(nilai_rating, 2)
    return round(nilai_selesai, 2) if nilai_selesai is not None else None


_SQL_RINGKASAN = """
with tugas as (
  select karyawan_id, count(*) as ditugaskan from hrm.tugas_tiket
   where (ditugaskan_pada at time zone 'Asia/Jakarta')::date between %(mulai)s and %(akhir)s
   group by karyawan_id),
selesai as (
  select karyawan_id, count(*) as selesai,
         avg(extract(epoch from (selesai_pada - ditugaskan_pada)) / 3600)
           filter (where ditugaskan_pada is not null) as rata_jam
    from hrm.tugas_tiket
   where status = 'SELESAI' and (selesai_pada at time zone 'Asia/Jakarta')::date between %(mulai)s and %(akhir)s
   group by karyawan_id),
buka as (
  select karyawan_id, count(*) as dikerjakan from hrm.tugas_tiket where status = 'DITUGASKAN' group by karyawan_id),
rating as (
  select karyawan_id, avg(skor) as rata_rating, count(*) as jumlah_rating from hrm.rating_teknisi
   where (dinilai_pada at time zone 'Asia/Jakarta')::date between %(mulai)s and %(akhir)s
   group by karyawan_id),
referral as (
  select karyawan_id, count(*) as pelanggan from hrm.pemakaian_referral
   where (dipakai_pada at time zone 'Asia/Jakarta')::date between %(mulai)s and %(akhir)s
   group by karyawan_id),
hadir as (
  select karyawan_id,
         count(*) filter (where status_absensi in ('HADIR', 'TERLAMBAT', 'SETENGAH_HARI')) as hadir,
         count(*) filter (where status_absensi = 'TERLAMBAT') as terlambat,
         count(*) filter (where status_absensi = 'ALPA') as alpa
    from hrm.absensi where tgl_absensi between %(mulai)s and %(akhir)s group by karyawan_id),
jadwal as (
  select karyawan_id, count(*) as terjadwal from hrm.jadwal_shift
   where status_jadwal = 'TERJADWAL' and tanggal between %(mulai)s and least(%(akhir)s, %(hari)s)
   group by karyawan_id)
select k.karyawan_id, k.nama_lengkap as nama, j.nama_jabatan as jabatan, k.status_kerja,
       coalesce(tg.ditugaskan, 0) as ditugaskan, coalesce(s.selesai, 0) as selesai, s.rata_jam,
       coalesce(b.dikerjakan, 0) as dikerjakan,
       r.rata_rating, coalesce(r.jumlah_rating, 0) as jumlah_rating, coalesce(f.pelanggan, 0) as pelanggan,
       coalesce(h.hadir, 0) as hadir, coalesce(h.terlambat, 0) as terlambat, coalesce(h.alpa, 0) as alpa,
       coalesce(jd.terjadwal, 0) as terjadwal,
       exists (select 1 from hrm.kode_referral kr where kr.karyawan_id = k.karyawan_id) as punya_referral
  from hrm.karyawan k
  join hrm.jabatan j using (jabatan_id)
  left join tugas tg using (karyawan_id)
  left join selesai s using (karyawan_id)
  left join buka b using (karyawan_id)
  left join rating r using (karyawan_id)
  left join referral f using (karyawan_id)
  left join hadir h using (karyawan_id)
  left join jadwal jd using (karyawan_id)
 where k.tgl_masuk <= %(akhir)s and (k.tgl_keluar is null or k.tgl_keluar >= %(mulai)s)
   and (%(karyawan)s::text is null or k.karyawan_id = %(karyawan)s)
 order by coalesce(s.selesai, 0) + coalesce(tg.ditugaskan, 0) + coalesce(f.pelanggan, 0) desc, k.nama_lengkap"""


def _lengkapi(r):
    r = dict(r)
    r["rata_rating"] = round(float(r["rata_rating"]), 2) if r["rata_rating"] is not None else None
    r["rata_jam"] = round(float(r["rata_jam"]), 2) if r["rata_jam"] is not None else None
    r["rata_lama"] = lama_teks(r["rata_jam"])
    r["persen_selesai"] = round(min(r["selesai"] / r["ditugaskan"], 1) * 100) if r["ditugaskan"] else None
    r["persen_hadir"] = round(r["hadir"] / r["terjadwal"] * 100) if r["terjadwal"] else None
    r["skor_kpi"] = usulan_kpi(r["ditugaskan"], r["selesai"], r["rata_rating"], r["jumlah_rating"])
    r["insentif_tiket"] = r["selesai"] * INSENTIF_PER_TIKET
    r["bonus_referral"] = r["pelanggan"] * BONUS_REFERRAL_PER_USE
    r["insentif"] = r["insentif_tiket"] + r["bonus_referral"]
    r["teknisi"] = r["jabatan"] == "Teknisi Lapangan" or bool(r["ditugaskan"] or r["selesai"] or r["jumlah_rating"])
    r["sales"] = r["punya_referral"] or bool(r["pelanggan"])
    return r


def ringkasan(p, hari, karyawan_id=None):
    """Satu baris per karyawan yang bekerja di periode itu, lengkap dengan skor KPI dan insentif."""
    rows = db.semua(_SQL_RINGKASAN, {"mulai": p["mulai"], "akhir": p["akhir"], "hari": hari,
                                     "karyawan": karyawan_id})
    return [_lengkapi(r) for r in rows]


def satu(p, hari, karyawan_id):
    return next(iter(ringkasan(p, hari, karyawan_id)), None)


def skor_kpi(hari):
    """{karyawan_id: skor} periode berjalan, untuk kpi_score di GET /employees/available."""
    return {r["karyawan_id"]: r["skor_kpi"] for r in ringkasan(periode_untuk(hari), hari)
            if r["skor_kpi"] is not None}


def _tanggal(waktu):
    return waktu.astimezone(WIB).date()


def _alamat(data):
    a = (data or {}).get("install_address") or {}
    return a.get("address"), a.get("city_code")


def linimasa(p, karyawan_id):
    """Kejadian kerja karyawan di periode itu, dikelompokkan per hari (terbaru di atas, dalam sehari pagi ke sore).

    Jenis kejadian: masuk, pulang, absen (alpa/izin/sakit), tugas, selesai, rating, referral.
    """
    rentang = {"k": karyawan_id, "mulai": p["mulai"], "akhir": p["akhir"]}
    dalam = lambda w: w is not None and p["mulai"] <= _tanggal(w) <= p["akhir"]  # noqa: E731
    kejadian = []

    tiket = db.semua("""
        select t.ticket_code, t.status, t.jenis_tiket, t.city_code,
               coalesce(o.nama_lengkap, t.ditugaskan_oleh) as oleh, t.ditugaskan_pada, t.selesai_pada,
               extract(epoch from (t.selesai_pada - t.ditugaskan_pada)) / 3600 as lama_jam,
               (select e.payload -> 'data' from hrm.catatan_event e
                 where e.jenis_event = 'ticket.created' and e.payload -> 'data' ->> 'ticket_code' = t.ticket_code
                 order by e.dibuat_pada desc limit 1) as dibuat
          from hrm.tugas_tiket t left join hrm.karyawan o on o.karyawan_id = t.ditugaskan_oleh
         where t.karyawan_id = %(k)s
           and ((t.ditugaskan_pada at time zone 'Asia/Jakarta')::date between %(mulai)s and %(akhir)s
             or (t.selesai_pada at time zone 'Asia/Jakarta')::date between %(mulai)s and %(akhir)s)""", rentang)
    for t in tiket:
        alamat, kota = _alamat(t["dibuat"])
        lokasi = alamat or kota or t["city_code"]
        jenis = (t["jenis_tiket"] or (t["dibuat"] or {}).get("type") or "tiket").replace("_", " ").lower()
        if dalam(t["ditugaskan_pada"]):
            ket = [jenis, f"oleh {t['oleh']}" if t["oleh"] else None,
                   None if t["status"] == "SELESAI" else "masih dikerjakan"]
            kejadian.append({"waktu": t["ditugaskan_pada"], "jenis": "tugas", "kode": t["ticket_code"],
                             "judul": f"Ditugaskan ke {lokasi}" if lokasi else "Ditugaskan",
                             "ket": " · ".join(x for x in ket if x)})
        if t["status"] == "SELESAI" and dalam(t["selesai_pada"]):
            ket = [f"lama {lama_teks(t['lama_jam'])}" if t["lama_jam"] is not None else None,
                   f"insentif Rp{angka(INSENTIF_PER_TIKET)}"]
            kejadian.append({"waktu": t["selesai_pada"], "jenis": "selesai", "kode": t["ticket_code"],
                             "judul": f"Selesai {jenis}" + (f" di {lokasi}" if lokasi else ""),
                             "ket": " · ".join(x for x in ket if x)})

    for r in db.semua("""select ticket_code, skor, komentar, dinilai_pada from hrm.rating_teknisi
                          where karyawan_id = %(k)s
                            and (dinilai_pada at time zone 'Asia/Jakarta')::date between %(mulai)s and %(akhir)s""",
                      rentang):
        kejadian.append({"waktu": r["dinilai_pada"], "jenis": "rating", "kode": r["ticket_code"], "skor": r["skor"],
                         "judul": f"Dinilai pelanggan {r['skor']}/5", "ket": f"“{r['komentar']}”" if r["komentar"] else ""})

    for r in db.semua("""select kode, order_no, customer_code, sku, dipakai_pada from hrm.pemakaian_referral
                          where karyawan_id = %(k)s
                            and (dipakai_pada at time zone 'Asia/Jakarta')::date between %(mulai)s and %(akhir)s""",
                      rentang):
        ket = [f"paket {r['sku']}" if r["sku"] else None, f"bonus Rp{angka(BONUS_REFERRAL_PER_USE)}"]
        kejadian.append({"waktu": r["dipakai_pada"], "jenis": "referral", "kode": r["order_no"],
                         "judul": f"Pelanggan {r['customer_code'] or 'baru'} memakai kode {r['kode']}",
                         "ket": " · ".join(x for x in ket if x)})

    for a in db.semua("""select tgl_absensi, jam_masuk, jam_pulang, status_absensi, menit_terlambat from hrm.absensi
                          where karyawan_id = %(k)s and tgl_absensi between %(mulai)s and %(akhir)s""", rentang):
        if a["jam_masuk"]:
            kejadian.append({"waktu": a["jam_masuk"], "jenis": "masuk", "kode": None, "judul": "Absen masuk",
                             "ket": f"terlambat {a['menit_terlambat']} menit" if a["menit_terlambat"] else ""})
        if a["jam_pulang"]:
            kejadian.append({"waktu": a["jam_pulang"], "jenis": "pulang", "kode": None, "judul": "Absen pulang",
                             "ket": ""})
        if not a["jam_masuk"] and a["status_absensi"] not in ("HADIR", "TERLAMBAT", "SETENGAH_HARI"):
            kejadian.append({"waktu": None, "tanggal": a["tgl_absensi"], "jenis": "absen", "kode": None,
                             "judul": a["status_absensi"].replace("_", " ").capitalize(), "ket": ""})

    for e in kejadian:
        e.setdefault("tanggal", _tanggal(e["waktu"]) if e["waktu"] else None)
    kejadian.sort(key=lambda e: (e["tanggal"], e["waktu"].timestamp() if e["waktu"] else 0))
    hari = {}
    for e in kejadian:
        hari.setdefault(e["tanggal"], []).append(e)
    return [{"tanggal": t, "kejadian": isi} for t, isi in sorted(hari.items(), reverse=True)]


def pelanggan_referral(karyawan_id, batas=30):
    return db.semua("""
        select p.kode, p.order_no, p.subscription_code, p.customer_code, p.sku, p.dipakai_pada
          from hrm.pemakaian_referral p
         where p.karyawan_id = %s
         order by p.dipakai_pada desc limit %s""", (karyawan_id, batas))
