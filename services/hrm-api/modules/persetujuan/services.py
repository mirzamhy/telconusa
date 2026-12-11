"""Antrean dan keputusan persetujuan cuti, lembur, dan payroll."""
import psycopg

from core import db
from core.errors import GagalPutus
from modules.payroll.services import _pusat_biaya, _ringkas_payroll, periode_sebelum

# ---------- Antrean persetujuan atasan ----------

def antrean_atasan(p):
    """Antrean tahap 1 milik pengguna ini (lihat bagian Persetujuan di bawah)."""
    return antrean_persetujuan(p.karyawan_id)


_SQL_ANTREAN = """
    select * from (
      select 'cuti' as jenis, c.cuti_id as id, k.karyawan_id, k.nama_lengkap as nama, j.nama_jabatan as jabatan,
             jc.nama_jenis || ' ' || replace(trim_scale(c.durasi_hari)::text, '.', ',') || ' hari' as judul,
             jc.kode as kode_jenis, jc.mengurangi_saldo, jc.perlu_dokumen, c.dokumen_url,
             c.tgl_mulai as tanggal, c.tgl_akhir as sampai, c.durasi_hari as nilai, c.alasan,
             c.tgl_pengajuan as diajukan, false as darurat, null::text as tiket_id,
             null::timestamptz as jam_mulai, null::timestamptz as jam_selesai, r.atas_nama_id
        from hrm.cuti c
        join hrm.jenis_cuti jc using (jenis_cuti_id)
        join hrm.karyawan k using (karyawan_id)
        join hrm.jabatan j on j.jabatan_id = k.jabatan_id
        cross join lateral hrm.fn_rantai_penyetuju(c.karyawan_id, 'CUTI', c.durasi_hari) r
       where c.status_pengajuan = 'DIAJUKAN' and r.urutan = 1 and r.penyetuju_id = %(me)s
      union all
      select 'lembur', l.lembur_id, k.karyawan_id, k.nama_lengkap, j.nama_jabatan,
             case when l.darurat then 'Lembur darurat ' else 'Lembur ' end
               || replace(trim_scale(l.total_jam)::text, '.', ',') || ' jam',
             'LEMBUR', false, false, null,
             l.tanggal, l.tanggal, l.total_jam, l.alasan, l.jam_mulai, l.darurat, l.tiket_id,
             l.jam_mulai, l.jam_selesai, r.atas_nama_id
        from hrm.lembur l
        join hrm.karyawan k using (karyawan_id)
        join hrm.jabatan j on j.jabatan_id = k.jabatan_id
        cross join lateral hrm.fn_rantai_penyetuju(l.karyawan_id, 'LEMBUR') r
       where l.status_pengajuan = 'DIAJUKAN' and r.urutan = 1 and r.penyetuju_id = %(me)s
    ) x
   where %(f)s = 'semua' or jenis = %(f)s
   order by diajukan"""


def antrean_persetujuan(karyawan_id, saring="semua"):
    return db.semua(_SQL_ANTREAN, {"me": karyawan_id, "f": saring})


def konteks_antrean(antrean):
    """Bahan keputusan per pengajuan: sisa cuti, rantai tahap, dan anggota tim yang cuti di tanggal yang sama."""
    hasil = []
    for a in antrean:
        a = dict(a)
        if a["jenis"] == "cuti":
            a["rantai"] = db.semua("""select urutan, penyetuju_id, nama_penyetuju, jabatan
                                        from hrm.fn_rantai_penyetuju(%s, 'CUTI', %s)""", (a["karyawan_id"], a["nilai"]))
            a["saldo"] = db.satu("""select sc.hak_hari, sc.terpakai_hari, sc.hak_hari - sc.terpakai_hari as sisa
                                      from hrm.saldo_cuti sc join hrm.jenis_cuti jc using (jenis_cuti_id)
                                     where sc.karyawan_id = %s and jc.kode = %s and sc.tahun = %s""",
                                 (a["karyawan_id"], a["kode_jenis"], a["tanggal"].year)) if a["mengurangi_saldo"] else None
            a["bentrok"] = db.semua("""
                select k.nama_lengkap as nama, c.tgl_mulai, c.tgl_akhir, c.status_pengajuan
                  from hrm.cuti c join hrm.karyawan k using (karyawan_id)
                 where k.atasan_id = (select atasan_id from hrm.karyawan where karyawan_id = %(k)s)
                   and c.karyawan_id <> %(k)s
                   and c.status_pengajuan in ('DIAJUKAN', 'DISETUJUI_TAHAP_1', 'DISETUJUI')
                   and c.tgl_mulai <= %(akhir)s and c.tgl_akhir >= %(mulai)s
                 order by c.tgl_mulai""", {"k": a["karyawan_id"], "mulai": a["tanggal"], "akhir": a["sampai"]})
            a["lembur_bulan"] = None
        else:
            a["rantai"], a["saldo"], a["bentrok"] = [], None, []
            a["lembur_bulan"] = db.satu("""
                select coalesce(sum(total_jam), 0) as jam from hrm.lembur
                 where karyawan_id = %s and status_pengajuan = 'DISETUJUI'
                   and date_trunc('month', tanggal) = date_trunc('month', %s::date)""",
                                        (a["karyawan_id"], a["tanggal"]))["jam"]
        hasil.append(a)
    return hasil


def riwayat_keputusan(karyawan_id, batas=8):
    return db.semua("""
        select * from (
          select 'cuti' as jenis, pc.keputusan, pc.waktu_keputusan, pc.catatan, pc.urutan_tahap,
                 k.karyawan_id, k.nama_lengkap as nama, c.status_pengajuan as status_sekarang,
                 jc.nama_jenis || ' ' || replace(trim_scale(c.durasi_hari)::text, '.', ',') || ' hari' as judul,
                 c.tgl_mulai as tanggal, c.tgl_akhir as sampai
            from hrm.persetujuan_cuti pc
            join hrm.cuti c using (cuti_id)
            join hrm.jenis_cuti jc using (jenis_cuti_id)
            join hrm.karyawan k on k.karyawan_id = c.karyawan_id
           where pc.penyetuju_id = %(me)s and pc.keputusan <> 'MENUNGGU'
          union all
          select 'lembur', pl.keputusan, pl.waktu_keputusan, pl.catatan, 1,
                 k.karyawan_id, k.nama_lengkap, l.status_pengajuan,
                 'Lembur ' || replace(trim_scale(l.total_jam)::text, '.', ',') || ' jam', l.tanggal, l.tanggal
            from hrm.persetujuan_lembur pl
            join hrm.lembur l using (lembur_id)
            join hrm.karyawan k on k.karyawan_id = l.karyawan_id
           where pl.penyetuju_id = %(me)s and pl.keputusan <> 'MENUNGGU'
        ) x order by waktu_keputusan desc nulls last limit %(n)s""", {"me": karyawan_id, "n": batas})


def ringkasan_keputusan(karyawan_id, hari):
    return db.satu("""
        select count(*) filter (where keputusan = 'DISETUJUI') as setuju,
               count(*) filter (where keputusan = 'DITOLAK') as tolak
          from (select keputusan, waktu_keputusan from hrm.persetujuan_cuti where penyetuju_id = %(me)s
                union all
                select keputusan, waktu_keputusan from hrm.persetujuan_lembur where penyetuju_id = %(me)s) x
         where date_trunc('month', waktu_keputusan at time zone 'Asia/Jakarta') = date_trunc('month', %(h)s::date)""",
                  {"me": karyawan_id, "h": hari})


def _tahap_satu(conn, karyawan_id, dokumen, nilai, saya):
    rantai = conn.execute("select * from hrm.fn_rantai_penyetuju(%s, %s, %s)", (karyawan_id, dokumen, nilai)).fetchall()
    if not rantai or rantai[0]["penyetuju_id"] != saya:
        raise GagalPutus("Anda bukan penyetuju pengajuan ini.")
    return rantai


def _simpan_cuti(conn, cuti_id, tahap, t, keputusan, catatan):
    conn.execute("""insert into hrm.persetujuan_cuti (cuti_id, urutan_tahap, penyetuju_id, atas_nama_id, keputusan,
                                                     waktu_keputusan, catatan)
                    values (%s, %s, %s, %s, %s, now(), %s)
                    on conflict (cuti_id, urutan_tahap) do update
                       set penyetuju_id = excluded.penyetuju_id, atas_nama_id = excluded.atas_nama_id,
                           keputusan = excluded.keputusan, waktu_keputusan = now(), catatan = excluded.catatan""",
                 (cuti_id, tahap, t["penyetuju_id"], t["atas_nama_id"], keputusan, catatan))


def _hari(n):
    return f"{float(n):g}".replace(".", ",")


def putuskan_cuti(saya, cuti_id, setuju, catatan=""):
    """Tahap 1. Cuti sampai 3 hari langsung DISETUJUI dan memotong saldo; lebih dari 3 hari
    menjadi DISETUJUI_TAHAP_1 dan dibuatkan baris tahap 2 untuk Manajer HR (matriks approval)."""
    catatan = (catatan or "").strip()
    if not setuju and not catatan:
        raise GagalPutus("Tulis alasan penolakan supaya karyawan tahu apa yang perlu diperbaiki.")
    with db.transaksi() as conn:
        c = conn.execute("""select c.*, jc.mengurangi_saldo, jc.nama_jenis, k.nama_lengkap as nama
                              from hrm.cuti c join hrm.jenis_cuti jc using (jenis_cuti_id)
                              join hrm.karyawan k using (karyawan_id)
                             where c.cuti_id = %s for update of c""", (cuti_id,)).fetchone()
        if not c:
            raise GagalPutus("Pengajuan cuti tidak ditemukan.")
        if c["status_pengajuan"] != "DIAJUKAN":
            raise GagalPutus("Pengajuan ini sudah diputuskan sebelumnya.")
        rantai = _tahap_satu(conn, c["karyawan_id"], "CUTI", c["durasi_hari"], saya)
        t1 = rantai[0]
        nama = c["nama"].split(" ")[0]

        if not setuju:
            _simpan_cuti(conn, cuti_id, 1, t1, "DITOLAK", catatan)
            conn.execute("update hrm.cuti set status_pengajuan = 'DITOLAK' where cuti_id = %s", (cuti_id,))
            return f"Cuti {nama} ditolak"

        saldo = _cek_saldo(conn, c, nama)
        _simpan_cuti(conn, cuti_id, 1, t1, "DISETUJUI", catatan or None)

        if len(rantai) > 1:
            t2 = rantai[1]
            conn.execute("""insert into hrm.persetujuan_cuti (cuti_id, urutan_tahap, penyetuju_id, atas_nama_id, keputusan, batas_waktu)
                            values (%s, 2, %s, %s, 'MENUNGGU', now() + make_interval(days => %s))
                            on conflict (cuti_id, urutan_tahap) do update
                               set penyetuju_id = excluded.penyetuju_id, atas_nama_id = excluded.atas_nama_id,
                                   keputusan = 'MENUNGGU', batas_waktu = excluded.batas_waktu""",
                         (cuti_id, t2["penyetuju_id"], t2["atas_nama_id"], t2["batas_waktu_hari"] or 2))
            conn.execute("update hrm.cuti set status_pengajuan = 'DISETUJUI_TAHAP_1' where cuti_id = %s", (cuti_id,))
            return f"Cuti {nama} disetujui tahap 1, lanjut ke {t2['nama_penyetuju']}"

        conn.execute("update hrm.cuti set status_pengajuan = 'DISETUJUI' where cuti_id = %s", (cuti_id,))
        if saldo:
            conn.execute("update hrm.saldo_cuti set terpakai_hari = terpakai_hari + %s where saldo_id = %s",
                         (c["durasi_hari"], saldo["saldo_id"]))
        return f"Cuti {nama} disetujui"


def putuskan_lembur(saya, lembur_id, setuju, catatan=""):
    catatan = (catatan or "").strip()
    if not setuju and not catatan:
        raise GagalPutus("Tulis alasan penolakan supaya karyawan tahu apa yang perlu diperbaiki.")
    with db.transaksi() as conn:
        lb = conn.execute("""select l.*, k.nama_lengkap as nama from hrm.lembur l join hrm.karyawan k using (karyawan_id)
                              where l.lembur_id = %s for update of l""", (lembur_id,)).fetchone()
        if not lb:
            raise GagalPutus("Pengajuan lembur tidak ditemukan.")
        if lb["status_pengajuan"] != "DIAJUKAN":
            raise GagalPutus("Pengajuan ini sudah diputuskan sebelumnya.")
        t1 = _tahap_satu(conn, lb["karyawan_id"], "LEMBUR", None, saya)[0]
        keputusan = "DISETUJUI" if setuju else "DITOLAK"
        conn.execute("""insert into hrm.persetujuan_lembur (lembur_id, penyetuju_id, atas_nama_id, keputusan, waktu_keputusan, catatan)
                        values (%s, %s, %s, %s, now(), %s)
                        on conflict (lembur_id) do update
                           set penyetuju_id = excluded.penyetuju_id, atas_nama_id = excluded.atas_nama_id,
                               keputusan = excluded.keputusan, waktu_keputusan = now(), catatan = excluded.catatan""",
                     (lembur_id, t1["penyetuju_id"], t1["atas_nama_id"], keputusan, catatan or None))
        conn.execute("update hrm.lembur set status_pengajuan = %s where lembur_id = %s", (keputusan, lembur_id))
        return f"Lembur {lb['nama'].split(' ')[0]} {'disetujui' if setuju else 'ditolak'}"


# ---------- Menunggu saya (Manajer HR): cuti tahap 2 dan persetujuan payroll tahap HR ----------

def antrean_tahap2(karyawan_id):
    return db.semua("""
        select c.cuti_id as id, 'cuti' as jenis, k.karyawan_id, k.nama_lengkap as nama, j.nama_jabatan as jabatan,
               jc.nama_jenis || ' ' || replace(trim_scale(c.durasi_hari)::text, '.', ',') || ' hari' as judul,
               jc.kode as kode_jenis, jc.mengurangi_saldo, jc.perlu_dokumen, c.dokumen_url,
               c.tgl_mulai as tanggal, c.tgl_akhir as sampai, c.durasi_hari as nilai, c.alasan,
               c.tgl_pengajuan as diajukan, t2.batas_waktu, t2.atas_nama_id,
               p1.nama_lengkap as penyetuju1, t1.waktu_keputusan as waktu1, t1.catatan as catatan1
          from hrm.persetujuan_cuti t2
          join hrm.cuti c using (cuti_id)
          join hrm.jenis_cuti jc using (jenis_cuti_id)
          join hrm.karyawan k on k.karyawan_id = c.karyawan_id
          join hrm.jabatan j on j.jabatan_id = k.jabatan_id
          left join hrm.persetujuan_cuti t1 on t1.cuti_id = c.cuti_id and t1.urutan_tahap = 1
          left join hrm.karyawan p1 on p1.karyawan_id = t1.penyetuju_id
         where t2.urutan_tahap = 2 and t2.keputusan = 'MENUNGGU' and t2.penyetuju_id = %s
           and c.status_pengajuan = 'DISETUJUI_TAHAP_1'
         order by t2.batas_waktu nulls last, c.tgl_pengajuan""", (karyawan_id,))


def payroll_menunggu():
    hasil = []
    for p in db.semua("""select p.*, kh.nama_lengkap as penghitung, kb.nama_lengkap as pembuat
                           from hrm.periode_payroll p
                           left join hrm.karyawan kh on kh.karyawan_id = p.dihitung_oleh_id
                           left join hrm.karyawan kb on kb.karyawan_id = p.dibuat_oleh_id
                          where p.status_periode = 'CALCULATED' order by p.periode_mulai"""):
        p = dict(p)
        sebelum = periode_sebelum(p)
        p.update(ringkas=_ringkas_payroll(p["periode_payroll_id"]), pusat_biaya=_pusat_biaya(p["periode_payroll_id"]),
                 sebelum=sebelum, lalu=_ringkas_payroll(sebelum["periode_payroll_id"]) if sebelum else None)
        hasil.append(p)
    return hasil


def riwayat_manajer(karyawan_id, batas=8):
    return db.semua("""
        select * from (
          select 'cuti' as jenis, pc.keputusan, pc.waktu_keputusan, pc.catatan, k.karyawan_id, k.nama_lengkap as nama,
                 jc.nama_jenis || ' ' || replace(trim_scale(c.durasi_hari)::text, '.', ',') || ' hari' as judul
            from hrm.persetujuan_cuti pc
            join hrm.cuti c using (cuti_id)
            join hrm.jenis_cuti jc using (jenis_cuti_id)
            join hrm.karyawan k on k.karyawan_id = c.karyawan_id
           where pc.penyetuju_id = %(me)s and pc.urutan_tahap = 2 and pc.keputusan <> 'MENUNGGU'
          union all
          select 'payroll', pp.keputusan, pp.waktu_keputusan, pp.catatan, null, null, 'Payroll ' || p.kode_periode
            from hrm.persetujuan_payroll pp join hrm.periode_payroll p using (periode_payroll_id)
           where pp.penyetuju_id = %(me)s and pp.tahap = 'HR'
        ) x order by waktu_keputusan desc nulls last limit %(n)s""", {"me": karyawan_id, "n": batas})


def _cek_saldo(conn, c, nama):
    """Kunci baris saldo dan pastikan cukup. Mengembalikan baris saldo, atau None kalau jenis cuti tidak memotong saldo."""
    if not c["mengurangi_saldo"]:
        return None
    saldo = conn.execute("""select saldo_id, hak_hari - terpakai_hari as sisa from hrm.saldo_cuti
                             where karyawan_id = %s and jenis_cuti_id = %s and tahun = %s for update""",
                         (c["karyawan_id"], c["jenis_cuti_id"], c["tgl_mulai"].year)).fetchone()
    if not saldo:
        raise GagalPutus(f"Saldo {c['nama_jenis'].lower()} {nama} tahun {c['tgl_mulai'].year} belum diatur Staf HR.")
    if saldo["sisa"] < c["durasi_hari"]:
        raise GagalPutus(f"Sisa {c['nama_jenis'].lower()} {nama} tinggal {_hari(saldo['sisa'])} hari, "
                         f"kurang untuk {_hari(c['durasi_hari'])} hari.")
    return saldo


def putuskan_cuti_tahap2(saya, cuti_id, setuju, catatan=""):
    catatan = (catatan or "").strip()
    if not setuju and not catatan:
        raise GagalPutus("Tulis alasan penolakan supaya karyawan dan atasannya tahu alasannya.")
    with db.transaksi() as conn:
        c = conn.execute("""select c.*, jc.mengurangi_saldo, jc.nama_jenis, k.nama_lengkap as nama
                              from hrm.cuti c join hrm.jenis_cuti jc using (jenis_cuti_id)
                              join hrm.karyawan k using (karyawan_id)
                             where c.cuti_id = %s for update of c""", (cuti_id,)).fetchone()
        if not c:
            raise GagalPutus("Pengajuan cuti tidak ditemukan.")
        t2 = conn.execute("""select * from hrm.persetujuan_cuti where cuti_id = %s and urutan_tahap = 2 for update""",
                          (cuti_id,)).fetchone()
        if c["status_pengajuan"] != "DISETUJUI_TAHAP_1" or not t2 or t2["keputusan"] != "MENUNGGU":
            raise GagalPutus("Pengajuan ini sudah diputuskan sebelumnya.")
        if t2["penyetuju_id"] != saya:
            raise GagalPutus("Anda bukan penyetuju tahap 2 pengajuan ini.")
        nama = c["nama"].split(" ")[0]
        if not setuju:
            conn.execute("""update hrm.persetujuan_cuti set keputusan = 'DITOLAK', waktu_keputusan = now(), catatan = %s
                             where persetujuan_cuti_id = %s""", (catatan, t2["persetujuan_cuti_id"]))
            conn.execute("update hrm.cuti set status_pengajuan = 'DITOLAK' where cuti_id = %s", (cuti_id,))
            return f"Cuti {nama} ditolak di tahap 2"
        saldo = _cek_saldo(conn, c, nama)
        conn.execute("""update hrm.persetujuan_cuti set keputusan = 'DISETUJUI', waktu_keputusan = now(), catatan = %s
                         where persetujuan_cuti_id = %s""", (catatan or None, t2["persetujuan_cuti_id"]))
        conn.execute("update hrm.cuti set status_pengajuan = 'DISETUJUI' where cuti_id = %s", (cuti_id,))
        if saldo:
            conn.execute("update hrm.saldo_cuti set terpakai_hari = terpakai_hari + %s where saldo_id = %s",
                         (c["durasi_hari"], saldo["saldo_id"]))
        return f"Cuti {nama} disetujui dan saldo dipotong {_hari(c['durasi_hari'])} hari"


def putuskan_payroll(saya, periode_id, setuju, catatan=""):
    """Persetujuan HR. Trigger database memindahkan status (HR_APPROVED atau kembali ke DRAFT),
    menjaga pemisahan tugas, dan menulis event payroll.approved ke outbox untuk Finance."""
    catatan = (catatan or "").strip()
    if not setuju and not catatan:
        raise GagalPutus("Tulis apa yang perlu diperbaiki Staf Payroll sebelum periode dihitung ulang.")
    with db.transaksi() as conn:
        p = conn.execute("select * from hrm.periode_payroll where periode_payroll_id = %s for update",
                         (periode_id,)).fetchone()
        if not p:
            raise GagalPutus("Periode payroll tidak ditemukan.")
        if p["status_periode"] != "CALCULATED":
            raise GagalPutus(f"Payroll {p['kode_periode']} sudah diputuskan sebelumnya.")
        if saya in (p["dibuat_oleh_id"], p["dihitung_oleh_id"]):
            raise GagalPutus(f"Anda ikut membuat atau menghitung {p['kode_periode']}, jadi persetujuannya harus oleh Manajer HR lain.")
        if setuju and not conn.execute("select 1 from hrm.ringkasan_biaya where periode_payroll_id = %s limit 1",
                                       (periode_id,)).fetchone():
            raise GagalPutus("Ringkasan per pusat biaya belum disusun Staf Payroll, jadi belum bisa dikirim ke Finance.")
        try:
            conn.execute("""insert into hrm.persetujuan_payroll (periode_payroll_id, tahap, penyetuju_id, keputusan, catatan)
                            values (%s, 'HR', %s, %s, %s)""",
                         (periode_id, saya, "DISETUJUI" if setuju else "DITOLAK", catatan or None))
        except psycopg.errors.CheckViolation as e:
            raise GagalPutus(e.diag.message_primary) from e
    if setuju:
        return f"Payroll {p['kode_periode']} disetujui dan dikirim ke Finance"
    return f"Payroll {p['kode_periode']} dikembalikan ke Draf"
