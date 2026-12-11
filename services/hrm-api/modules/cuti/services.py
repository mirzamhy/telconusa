"""Pengajuan cuti dan lembur, serta saldo cuti."""
from datetime import timedelta

from core import db
from core.errors import GagalPutus
from modules.absensi.services import _waktu

# ---------- Cuti & lembur (Staf HR) ----------

def semua_pengajuan(saring, cari):
    kondisi = {"menunggu": "status in ('DIAJUKAN', 'DISETUJUI_TAHAP_1')", "disetujui": "status = 'DISETUJUI'",
               "ditolak": "status in ('DITOLAK', 'DIBATALKAN')", "semua": "true"}[saring]
    return db.semua(f"""
        select * from (
          select 'cuti' as jenis, c.cuti_id as id, k.karyawan_id, k.nama_lengkap as nama, d.nama_departemen as departemen,
                 jc.nama_jenis || ' ' || replace(trim_scale(c.durasi_hari)::text, '.', ',') || ' hari' as judul,
                 c.tgl_mulai as tanggal, c.tgl_akhir as sampai, c.alasan, c.status_pengajuan as status, c.tgl_pengajuan as waktu,
                 (select p.nama_lengkap from hrm.persetujuan_cuti pc join hrm.karyawan p on p.karyawan_id = pc.penyetuju_id
                   where pc.cuti_id = c.cuti_id and pc.keputusan = 'MENUNGGU' limit 1) as menunggu_di,
                 (select r.nama_penyetuju from hrm.fn_rantai_penyetuju(c.karyawan_id, 'CUTI', c.durasi_hari) r where r.urutan = 1) as atasan
            from hrm.cuti c join hrm.jenis_cuti jc using (jenis_cuti_id)
            join hrm.karyawan k using (karyawan_id) join hrm.jabatan j on j.jabatan_id = k.jabatan_id
            join hrm.departemen d on d.departemen_id = j.departemen_id
          union all
          select 'lembur', l.lembur_id, k.karyawan_id, k.nama_lengkap, d.nama_departemen,
                 case when l.darurat then 'Lembur darurat ' else 'Lembur ' end || replace(trim_scale(l.total_jam)::text, '.', ',') || ' jam',
                 l.tanggal, l.tanggal, l.alasan, l.status_pengajuan, l.jam_mulai, null,
                 (select r.nama_penyetuju from hrm.fn_rantai_penyetuju(l.karyawan_id, 'LEMBUR') r where r.urutan = 1)
            from hrm.lembur l join hrm.karyawan k using (karyawan_id) join hrm.jabatan j on j.jabatan_id = k.jabatan_id
            join hrm.departemen d on d.departemen_id = j.departemen_id
        ) x where {kondisi} and (nama ilike %(q)s or judul ilike %(q)s) order by waktu desc limit 100""", {"q": f"%{cari}%"})


def jumlah_pengajuan():
    return db.satu("""select count(*) filter (where status in ('DIAJUKAN', 'DISETUJUI_TAHAP_1')) as menunggu,
                             count(*) filter (where status = 'DISETUJUI') as disetujui,
                             count(*) filter (where status in ('DITOLAK', 'DIBATALKAN')) as ditolak, count(*) as semua
                        from (select status_pengajuan as status from hrm.cuti union all
                              select status_pengajuan from hrm.lembur) x""")


def saldo_semua(tahun):
    return db.semua("""
        select k.karyawan_id, k.nama_lengkap as nama, k.status_kerja, d.nama_departemen as departemen,
               sc.hak_hari, sc.terpakai_hari, sc.hak_hari - sc.terpakai_hari as sisa,
               coalesce((select sum(c.durasi_hari) from hrm.cuti c join hrm.jenis_cuti jc using (jenis_cuti_id)
                          where c.karyawan_id = k.karyawan_id and jc.kode = 'TAHUNAN'
                            and c.status_pengajuan in ('DIAJUKAN', 'DISETUJUI_TAHAP_1')
                            and extract(year from c.tgl_mulai) = %(t)s), 0) as tertahan
          from hrm.karyawan k join hrm.jabatan j using (jabatan_id) join hrm.departemen d using (departemen_id)
          left join hrm.saldo_cuti sc on sc.karyawan_id = k.karyawan_id and sc.tahun = %(t)s
               and sc.jenis_cuti_id = (select jenis_cuti_id from hrm.jenis_cuti where kode = 'TAHUNAN')
         where k.status_kerja in ('AKTIF', 'PROBATION', 'ONBOARDING')
         order by sc.saldo_id is not null, k.nama_lengkap""", {"t": tahun})


def atur_saldo(karyawan_id, tahun, hak):
    if hak < 0 or hak > 40:
        raise GagalPutus("Hak cuti antara 0 dan 40 hari.")
    with db.transaksi() as conn:
        lama = conn.execute("""select sc.terpakai_hari from hrm.saldo_cuti sc join hrm.jenis_cuti jc using (jenis_cuti_id)
                                where sc.karyawan_id = %s and sc.tahun = %s and jc.kode = 'TAHUNAN'""",
                            (karyawan_id, tahun)).fetchone()
        if lama and lama["terpakai_hari"] > hak:
            raise GagalPutus(f"Sudah terpakai {float(lama['terpakai_hari']):g} hari, hak tidak boleh lebih kecil.")
        conn.execute("""insert into hrm.saldo_cuti (karyawan_id, jenis_cuti_id, tahun, hak_hari)
                        select %s, jenis_cuti_id, %s, %s from hrm.jenis_cuti where kode = 'TAHUNAN'
                        on conflict (karyawan_id, jenis_cuti_id, tahun) do update set hak_hari = excluded.hak_hari""",
                     (karyawan_id, tahun, hak))
    return "Saldo cuti disimpan"


def isi_saldo_awal(tahun):
    """Hak 12 hari untuk karyawan aktif yang belum punya saldo, proporsional untuk yang masuk di tahun berjalan."""
    r = db.semua("""
        insert into hrm.saldo_cuti (karyawan_id, jenis_cuti_id, tahun, hak_hari)
        select k.karyawan_id, jc.jenis_cuti_id, %(t)s,
               case when extract(year from k.tgl_masuk) = %(t)s
                    then floor(12 * (13 - extract(month from k.tgl_masuk)) / 12.0) else 12 end
          from hrm.karyawan k cross join hrm.jenis_cuti jc
         where jc.kode = 'TAHUNAN' and k.status_kerja in ('AKTIF', 'PROBATION', 'ONBOARDING')
           and extract(year from k.tgl_masuk) <= %(t)s
        on conflict (karyawan_id, jenis_cuti_id, tahun) do nothing returning saldo_id""", {"t": tahun})
    return f"Saldo {tahun} dibuat untuk {len(r)} karyawan"


# ---------- Pengajuan cuti dan lembur ----------

def jenis_cuti():
    return db.semua("select * from hrm.jenis_cuti order by jenis_cuti_id")


def saldo_saya(karyawan_id, tahun):
    return db.semua("""select jc.kode, jc.nama_jenis, sc.hak_hari, sc.terpakai_hari, sc.hak_hari - sc.terpakai_hari as sisa,
                              coalesce((select sum(c.durasi_hari) from hrm.cuti c where c.karyawan_id = %(k)s
                                          and c.jenis_cuti_id = jc.jenis_cuti_id and c.status_pengajuan in ('DIAJUKAN', 'DISETUJUI_TAHAP_1')
                                          and extract(year from c.tgl_mulai) = %(t)s), 0) as tertahan
                         from hrm.saldo_cuti sc join hrm.jenis_cuti jc using (jenis_cuti_id)
                        where sc.karyawan_id = %(k)s and sc.tahun = %(t)s order by jc.jenis_cuti_id""",
                   {"k": karyawan_id, "t": tahun})


def hari_kerja_antara(mulai, akhir):
    n, d = 0, mulai
    while d <= akhir:
        n += d.weekday() < 5
        d += timedelta(days=1)
    return n


def ajukan_cuti(karyawan_id, kode_jenis, mulai, akhir, alasan, hari):
    jc = db.satu("select * from hrm.jenis_cuti where kode = %s", (kode_jenis,))
    if not jc:
        raise GagalPutus("Pilih jenis cuti.")
    if akhir < mulai:
        raise GagalPutus("Tanggal selesai tidak boleh sebelum tanggal mulai.")
    if kode_jenis != "SAKIT" and mulai < hari:
        raise GagalPutus("Cuti tidak bisa diajukan untuk tanggal yang sudah lewat. Untuk sakit, pilih jenis Sakit.")
    if mulai.year != akhir.year:
        raise GagalPutus("Pisahkan cuti yang melewati pergantian tahun menjadi dua pengajuan.")
    durasi = hari_kerja_antara(mulai, akhir)
    if durasi == 0:
        raise GagalPutus("Rentang itu hanya berisi akhir pekan.")
    if jc["hak_hari_default"] and not jc["mengurangi_saldo"] and durasi > jc["hak_hari_default"]:
        raise GagalPutus(f"{jc['nama_jenis']} paling lama {jc['hak_hari_default']:g} hari kerja.")
    with db.transaksi() as conn:
        if conn.execute("""select 1 from hrm.cuti where karyawan_id = %s and status_pengajuan in ('DIAJUKAN', 'DISETUJUI_TAHAP_1', 'DISETUJUI')
                             and tgl_mulai <= %s and tgl_akhir >= %s""", (karyawan_id, akhir, mulai)).fetchone():
            raise GagalPutus("Sudah ada pengajuan cuti di tanggal itu.")
        if jc["mengurangi_saldo"]:
            s = conn.execute("""select sc.hak_hari - sc.terpakai_hari
                                       - coalesce((select sum(c.durasi_hari) from hrm.cuti c where c.karyawan_id = sc.karyawan_id
                                                     and c.jenis_cuti_id = sc.jenis_cuti_id
                                                     and c.status_pengajuan in ('DIAJUKAN', 'DISETUJUI_TAHAP_1')
                                                     and extract(year from c.tgl_mulai) = sc.tahun), 0) as sisa
                                  from hrm.saldo_cuti sc where sc.karyawan_id = %s and sc.jenis_cuti_id = %s and sc.tahun = %s""",
                             (karyawan_id, jc["jenis_cuti_id"], mulai.year)).fetchone()
            if not s:
                raise GagalPutus(f"Saldo {jc['nama_jenis'].lower()} {mulai.year} belum diatur Staf HR.")
            if s["sisa"] < durasi:
                raise GagalPutus(f"Sisa {jc['nama_jenis'].lower()} tinggal {float(s['sisa']):g} hari setelah pengajuan lain, kurang untuk {durasi} hari.")
        conn.execute("""insert into hrm.cuti (karyawan_id, jenis_cuti_id, tgl_mulai, tgl_akhir, durasi_hari, alasan)
                        values (%s, %s, %s, %s, %s, %s)""",
                     (karyawan_id, jc["jenis_cuti_id"], mulai, akhir, durasi, (alasan or "").strip()[:300] or None))
    tahap = " Lebih dari 3 hari, jadi juga perlu persetujuan Manajer HR." if durasi > 3 else ""
    return f"{jc['nama_jenis']} {durasi} hari diajukan ke atasan.{tahap}"


def ajukan_lembur(karyawan_id, tanggal, jam_mulai, jam_selesai, alasan, darurat, tiket, hari):
    mulai = _waktu(tanggal, jam_mulai)
    selesai = _waktu(tanggal, jam_selesai)
    if selesai <= mulai:
        selesai += timedelta(days=1)  # lembur melewati tengah malam
    jam = round((selesai - mulai).total_seconds() / 3600, 2)
    if jam > 4:
        raise GagalPutus("Lembur paling lama 4 jam per hari.")
    if not (alasan or "").strip():
        raise GagalPutus("Tulis pekerjaan yang dikerjakan saat lembur.")
    tiket = (tiket or "").strip().upper() or None
    if darurat and not (tiket and tiket.startswith("TKT-")):
        raise GagalPutus("Lembur darurat wajib mencantumkan nomor tiket P1, contoh TKT-20261124-0001.")
    if not darurat and tanggal < hari:
        raise GagalPutus("Lembur biasa diajukan sebelum dikerjakan. Yang sudah lewat hanya untuk lembur darurat P1.")
    if darurat and (hari - tanggal).days > 1:
        raise GagalPutus("Lembur darurat diajukan paling lambat 1 hari kerja sesudahnya.")
    libur = tanggal.weekday() >= 5
    db.satu("""insert into hrm.lembur (karyawan_id, tanggal, jam_mulai, jam_selesai, total_jam, jenis_hari, alasan, darurat, tiket_id)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s) returning lembur_id""",
            (karyawan_id, tanggal, mulai, selesai, jam, "LIBUR" if libur else "KERJA", alasan.strip()[:300], darurat, tiket))
    return f"Lembur {jam:g} jam diajukan ke atasan".replace(".", ",")


def pengajuan_saya(karyawan_id):
    return db.semua("""
        select * from (
          select 'cuti' as jenis, c.cuti_id as id, jc.nama_jenis as nama_jenis,
                 jc.nama_jenis || ' ' || replace(trim_scale(c.durasi_hari)::text, '.', ',') || ' hari' as judul,
                 c.tgl_mulai as tanggal, c.tgl_akhir as sampai, c.alasan, c.status_pengajuan as status, c.tgl_pengajuan as waktu,
                 (select pc.catatan from hrm.persetujuan_cuti pc where pc.cuti_id = c.cuti_id and pc.keputusan = 'DITOLAK' limit 1) as catatan_tolak
            from hrm.cuti c join hrm.jenis_cuti jc using (jenis_cuti_id) where c.karyawan_id = %(k)s
          union all
          select 'lembur', l.lembur_id, 'Lembur',
                 case when l.darurat then 'Lembur darurat ' else 'Lembur ' end || replace(trim_scale(l.total_jam)::text, '.', ',') || ' jam',
                 l.tanggal, l.tanggal, l.alasan, l.status_pengajuan, l.jam_mulai,
                 (select pl.catatan from hrm.persetujuan_lembur pl where pl.lembur_id = l.lembur_id and pl.keputusan = 'DITOLAK')
            from hrm.lembur l where l.karyawan_id = %(k)s
        ) x order by waktu desc""", {"k": karyawan_id})


def batalkan(karyawan_id, jenis, nomor):
    tabel, kunci = ("cuti", "cuti_id") if jenis == "cuti" else ("lembur", "lembur_id")
    r = db.satu(f"""update hrm.{tabel} set status_pengajuan = 'DIBATALKAN'
                     where {kunci} = %s and karyawan_id = %s and status_pengajuan = 'DIAJUKAN' returning {kunci}""",
                (nomor, karyawan_id))
    if not r:
        raise GagalPutus("Hanya pengajuan yang belum diputuskan atasan yang bisa dibatalkan.")
    return "Pengajuan dibatalkan"
