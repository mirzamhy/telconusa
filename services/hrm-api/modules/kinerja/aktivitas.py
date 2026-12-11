"""Aktivitas kerja dari event CRM dan usulan nilai KPI, dihitung di HRM.

Sumber datanya tabel yang diisi event kontrak, jadi modul lain tidak perlu diubah:
  hrm.tugas_tiket        ticket.assigned / ticket.resolved
  hrm.rating_teknisi     technician.rated
  hrm.pemakaian_referral referral.used

Tiket masuk ke kuartal tanggal ditugaskan (atau tanggal selesai kalau ticket.assigned tidak pernah datang).
Rating masuk ke kuartal tanggal dinilai. Semua tanggal dibaca di zona Asia/Jakarta.
"""
from datetime import date

from core import db
from web.tampilan import angka

BOBOT_RATING = 0.7
BOBOT_SELESAI = 0.3


def lama_teks(jam):
    """Durasi pengerjaan untuk ditampilkan: menit kalau kurang dari satu jam."""
    if jam is None:
        return "–"
    jam = float(jam)
    if jam < 1:
        menit = round(jam * 60)
        return f"{menit} menit" if menit else "< 1 menit"
    return f"{angka(round(jam, 1))} jam"


def rentang_kuartal(tahun, kuartal):
    """(tanggal awal, tanggal awal kuartal berikutnya)."""
    awal = date(tahun, 3 * kuartal - 2, 1)
    akhir = date(tahun + 1, 1, 1) if kuartal == 4 else date(tahun, 3 * kuartal + 1, 1)
    return awal, akhir


def usulan_kpi(ditugaskan, selesai, rata_rating, jumlah_rating):
    """Usulan nilai KPI 0-100 untuk teknisi.

    Rating 1-5 dijadikan skala 100, penyelesaian = tiket selesai dibagi tiket ditugaskan.
    Kalau keduanya ada: 70% rating + 30% penyelesaian. Kalau hanya satu, pakai yang ada.
    None kalau belum ada tiket selesai maupun rating: tiket yang masih dikerjakan bukan tanda kinerja buruk.
    """
    if not selesai and not jumlah_rating:
        return None
    nilai_rating = float(rata_rating) / 5 * 100 if jumlah_rating else None
    nilai_selesai = selesai / ditugaskan * 100 if ditugaskan else None
    if nilai_rating is not None and nilai_selesai is not None:
        return round(BOBOT_RATING * nilai_rating + BOBOT_SELESAI * nilai_selesai, 2)
    if nilai_rating is not None:
        return round(nilai_rating, 2)
    if nilai_selesai is not None:
        return round(nilai_selesai, 2)
    return None


_SQL_RINGKASAN = """
with tiket as (
  select t.karyawan_id,
         count(*) as ditugaskan,
         count(*) filter (where t.status = 'SELESAI') as selesai,
         avg(extract(epoch from (t.selesai_pada - t.ditugaskan_pada)) / 3600)
           filter (where t.status = 'SELESAI' and t.ditugaskan_pada is not null) as rata_jam
    from hrm.tugas_tiket t
   where (coalesce(t.ditugaskan_pada, t.selesai_pada) at time zone 'Asia/Jakarta')::date >= %(awal)s
     and (coalesce(t.ditugaskan_pada, t.selesai_pada) at time zone 'Asia/Jakarta')::date < %(akhir)s
   group by t.karyawan_id),
rating as (
  select r.karyawan_id, avg(r.skor) as rata_rating, count(*) as jumlah_rating
    from hrm.rating_teknisi r
   where (r.dinilai_pada at time zone 'Asia/Jakarta')::date >= %(awal)s
     and (r.dinilai_pada at time zone 'Asia/Jakarta')::date < %(akhir)s
   group by r.karyawan_id),
referral as (
  select p.karyawan_id, count(*) as pelanggan
    from hrm.pemakaian_referral p
   where (p.dipakai_pada at time zone 'Asia/Jakarta')::date >= %(awal)s
     and (p.dipakai_pada at time zone 'Asia/Jakarta')::date < %(akhir)s
   group by p.karyawan_id),
orang as (
  select karyawan_id from tiket union select karyawan_id from rating union select karyawan_id from referral)
select k.karyawan_id, k.nama_lengkap as nama, j.nama_jabatan as jabatan,
       coalesce(t.ditugaskan, 0) as ditugaskan, coalesce(t.selesai, 0) as selesai, t.rata_jam,
       r.rata_rating, coalesce(r.jumlah_rating, 0) as jumlah_rating, coalesce(f.pelanggan, 0) as pelanggan,
       pk.nilai_kpi as kpi_tersimpan
  from orang o
  join hrm.karyawan k using (karyawan_id)
  join hrm.jabatan j using (jabatan_id)
  left join tiket t using (karyawan_id)
  left join rating r using (karyawan_id)
  left join referral f using (karyawan_id)
  left join hrm.penilaian_kinerja pk
         on pk.karyawan_id = k.karyawan_id and pk.tahun = %(tahun)s and pk.kuartal = %(kuartal)s
 where %(karyawan)s::text is null or k.karyawan_id = %(karyawan)s
 order by coalesce(t.ditugaskan, 0) desc, coalesce(f.pelanggan, 0) desc, k.nama_lengkap"""


def ringkasan(tahun, kuartal, karyawan_id=None):
    """Satu baris per karyawan yang punya tiket, rating, atau pelanggan referral di kuartal itu."""
    awal, akhir = rentang_kuartal(tahun, kuartal)
    rows = db.semua(_SQL_RINGKASAN, {"awal": awal, "akhir": akhir, "tahun": tahun, "kuartal": kuartal,
                                     "karyawan": karyawan_id})
    hasil = []
    for r in rows:
        r = dict(r)
        r["rata_rating"] = round(float(r["rata_rating"]), 2) if r["rata_rating"] is not None else None
        r["rata_jam"] = round(float(r["rata_jam"]), 2) if r["rata_jam"] is not None else None
        r["rata_lama"] = lama_teks(r["rata_jam"])
        r["persen_selesai"] = round(r["selesai"] / r["ditugaskan"] * 100) if r["ditugaskan"] else None
        r["usulan_kpi"] = usulan_kpi(r["ditugaskan"], r["selesai"], r["rata_rating"], r["jumlah_rating"])
        hasil.append(r)
    return hasil


def referensi_usulan(r):
    """Teks pendek untuk kolom referensi KPI saat usulan dipakai di penilaian."""
    bagian = [f"tiket {r['selesai']}/{r['ditugaskan']}"]
    if r["jumlah_rating"]:
        bagian.append(f"rating {r['rata_rating']} ({r['jumlah_rating']})")
    return "HRM otomatis: " + ", ".join(bagian)


def riwayat_tiket(karyawan_id, batas=30):
    rows = db.semua("""
        select t.ticket_code, t.status, t.jenis_tiket, t.subscription_code, t.city_code,
               coalesce(o.nama_lengkap, t.ditugaskan_oleh) as ditugaskan_oleh,
               t.ditugaskan_pada, t.selesai_pada,
               extract(epoch from (t.selesai_pada - t.ditugaskan_pada)) / 3600 as lama_jam,
               r.skor, r.komentar, r.dinilai_pada
          from hrm.tugas_tiket t
          left join hrm.rating_teknisi r on r.ticket_code = t.ticket_code
          left join hrm.karyawan o on o.karyawan_id = t.ditugaskan_oleh
         where t.karyawan_id = %s
         order by coalesce(t.selesai_pada, t.ditugaskan_pada) desc nulls last
         limit %s""", (karyawan_id, batas))
    return [{**r, "lama": lama_teks(r["lama_jam"])} for r in rows]


def rating_tanpa_tiket(karyawan_id, batas=30):
    """Rating yang tiketnya tidak tercatat di tugas_tiket (event tiket belum sampai ke HRM)."""
    return db.semua("""
        select r.ticket_code, r.skor, r.komentar, r.dinilai_pada
          from hrm.rating_teknisi r
         where r.karyawan_id = %s
           and not exists (select 1 from hrm.tugas_tiket t where t.ticket_code = r.ticket_code)
         order by r.dinilai_pada desc limit %s""", (karyawan_id, batas))


def pelanggan_referral(karyawan_id, batas=30):
    return db.semua("""
        select p.kode, p.order_no, p.subscription_code, p.customer_code, p.sku, p.dipakai_pada
          from hrm.pemakaian_referral p
         where p.karyawan_id = %s
         order by p.dipakai_pada desc limit %s""", (karyawan_id, batas))


def riwayat_penilaian(karyawan_id):
    return db.semua("""
        select pk.tahun, pk.kuartal, pk.nilai_kpi, pk.nilai_perilaku, pk.nilai_kehadiran, pk.skor_akhir,
               pk.sumber_kpi, pk.referensi_kpi_external, p.nama_lengkap as penilai
          from hrm.penilaian_kinerja pk join hrm.karyawan p on p.karyawan_id = pk.penilai_id
         where pk.karyawan_id = %s
         order by pk.tahun desc, pk.kuartal desc""", (karyawan_id,))
