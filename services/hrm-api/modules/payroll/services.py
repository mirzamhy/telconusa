"""Kueri periode payroll, komponen gaji, dan slip."""
from core import db
from core.errors import GagalPutus

TAHAP = [("DRAFT", "Draf", "Absensi dan lembur dikumpulkan"), ("CALCULATED", "Dihitung", "Staf Payroll"),
         ("HR_APPROVED", "Disetujui HR", "Manajer HR"), ("FINANCE_APPROVED", "Disetujui Finance", "Manajer Keuangan"),
         ("PAID", "Dibayar", "Kabar payroll.paid dari Finance")]


def tahap_periode(status):
    urut = [t[0] for t in TAHAP]
    selesai = len(TAHAP) - 1 if status == "LOCKED" else -1 if status == "DRAFT" else urut.index(status)
    return [{"judul": j, "ket": ket, "keadaan": "done" if n <= selesai else ("now" if n == selesai + 1 else "")}
            for n, (_, j, ket) in enumerate(TAHAP)]


def periode_aktif():
    return db.satu("""select p.*, k.nama_lengkap as penghitung
                        from hrm.periode_payroll p left join hrm.karyawan k on k.karyawan_id = p.dihitung_oleh_id
                       order by p.status_periode in ('PAID', 'LOCKED'), p.periode_mulai desc limit 1""")


def periode_sebelum(per):
    return db.satu("""select * from hrm.periode_payroll where periode_mulai < %s
                       order by periode_mulai desc limit 1""", (per["periode_mulai"],))


def _ringkas_payroll(periode_id):
    return db.satu("""select count(*) as orang, coalesce(sum(total_pendapatan), 0) as bruto,
                             coalesce(sum(gaji_bersih), 0) as bersih,
                             coalesce(sum(total_beban_perusahaan), 0) as beban,
                             coalesce(sum(total_pendapatan + total_beban_perusahaan), 0) as biaya
                        from hrm.payroll_karyawan where periode_payroll_id = %s""", (periode_id,))


def _komponen(periode_id, jenis):
    return db.semua("""select kg.kode_komponen, kg.nama_komponen, kg.jenis_komponen, sum(dp.nominal) as nominal
                         from hrm.detail_payroll dp
                         join hrm.komponen_gaji kg using (komponen_id)
                         join hrm.payroll_karyawan pk using (payroll_karyawan_id)
                        where pk.periode_payroll_id = %s and kg.jenis_komponen = any(%s)
                        group by kg.komponen_id order by kg.urutan_tampil""", (periode_id, list(jenis)))


def _pusat_biaya(periode_id):
    return db.semua("""select r.kode_pusat_biaya, d.nama_departemen, r.jumlah_karyawan, r.total_bruto,
                              r.total_gaji_bersih, r.total_biaya_perusahaan
                         from hrm.ringkasan_biaya r join hrm.departemen d using (departemen_id)
                        where r.periode_payroll_id = %s order by r.kode_pusat_biaya""", (periode_id,))


def daftar_periode():
    return db.semua("""
        select p.*, kh.nama_lengkap as penghitung, count(pk.*) as orang,
               coalesce(sum(pk.total_pendapatan), 0) as bruto, coalesce(sum(pk.gaji_bersih), 0) as bersih,
               coalesce(sum(pk.total_pendapatan + pk.total_beban_perusahaan), 0) as biaya
          from hrm.periode_payroll p
          left join hrm.payroll_karyawan pk using (periode_payroll_id)
          left join hrm.karyawan kh on kh.karyawan_id = p.dihitung_oleh_id
         group by p.periode_payroll_id, kh.nama_lengkap
         order by p.periode_mulai desc""")


def detail_periode(kode):
    p = db.satu("""select p.*, kh.nama_lengkap as penghitung, kb.nama_lengkap as pembuat
                     from hrm.periode_payroll p
                     left join hrm.karyawan kh on kh.karyawan_id = p.dihitung_oleh_id
                     left join hrm.karyawan kb on kb.karyawan_id = p.dibuat_oleh_id
                    where p.kode_periode = %s""", (kode,))
    if not p:
        return None
    p = dict(p)
    pid = p["periode_payroll_id"]
    sebelum = periode_sebelum(p)
    p.update(
        tahap=tahap_periode(p["status_periode"]), ringkas=_ringkas_payroll(pid), pusat_biaya=_pusat_biaya(pid),
        sebelum=sebelum, lalu=_ringkas_payroll(sebelum["periode_payroll_id"]) if sebelum else None,
        karyawan=db.semua("""
            select pk.*, k.nama_lengkap as nama, d.nama_departemen as departemen,
                   t.status_transfer, t.ref_pembayaran_finance, sg.status_terbit, sg.nomor_slip,
                   coalesce((select sum(dp.nominal) from hrm.detail_payroll dp join hrm.komponen_gaji kg using (komponen_id)
                              where dp.payroll_karyawan_id = pk.payroll_karyawan_id and kg.kode_komponen = 'LEMBUR'), 0) as lembur,
                   coalesce((select sum(dp.nominal) from hrm.detail_payroll dp join hrm.komponen_gaji kg using (komponen_id)
                              where dp.payroll_karyawan_id = pk.payroll_karyawan_id and kg.sumber_komponen = 'FINANCE'), 0) as finance,
                   coalesce((select sum(dp.nominal) from hrm.detail_payroll dp join hrm.komponen_gaji kg using (komponen_id)
                              where dp.payroll_karyawan_id = pk.payroll_karyawan_id and kg.kode_komponen = 'BONUS_REFERRAL'), 0) as bonus_referral
              from hrm.payroll_karyawan pk
              join hrm.karyawan k using (karyawan_id)
              join hrm.departemen d on d.departemen_id = pk.departemen_id
              left join hrm.hasil_transfer_gaji t using (payroll_karyawan_id)
              left join hrm.slip_gaji sg using (payroll_karyawan_id)
             where pk.periode_payroll_id = %s order by d.nama_departemen, k.nama_lengkap""", (pid,)),
        persetujuan=db.semua("""select pp.*, k.nama_lengkap as nama from hrm.persetujuan_payroll pp
                                  join hrm.karyawan k on k.karyawan_id = pp.penyetuju_id
                                 where pp.periode_payroll_id = %s order by pp.waktu_keputusan""", (pid,)),
        komisi_event=db.satu("""select dibuat_pada from hrm.catatan_event where arah = 'MASUK'
                                  and jenis_event = 'commission.finalized' and referensi_id = %s
                                order by dibuat_pada desc limit 1""", (p["kode_periode"],)))
    return p


def buat_periode(kode, mulai, akhir, bayar, pembuat):
    if db.satu("select 1 from hrm.periode_payroll where kode_periode = %s", (kode,)):
        raise GagalPutus(f"Periode {kode} sudah ada.")
    if akhir <= mulai or bayar < akhir:
        raise GagalPutus("Tanggal akhir harus setelah tanggal mulai, dan tanggal bayar tidak boleh sebelum tanggal akhir.")
    bentrok = db.satu("""select kode_periode from hrm.periode_payroll
                          where periode_mulai <= %s and periode_akhir >= %s limit 1""", (akhir, mulai))
    if bentrok:
        raise GagalPutus(f"Rentang tanggal bertumpuk dengan periode {bentrok['kode_periode']}.")
    db.satu("""insert into hrm.periode_payroll (kode_periode, periode_mulai, periode_akhir, tgl_bayar_rencana, dibuat_oleh_id)
               values (%s, %s, %s, %s, %s) returning periode_payroll_id""", (kode, mulai, akhir, bayar, pembuat))


def kunci_periode(periode_id):
    r = db.satu("""update hrm.periode_payroll set status_periode = 'LOCKED'
                    where periode_payroll_id = %s and status_periode = 'PAID' returning kode_periode""", (periode_id,))
    if not r:
        raise GagalPutus("Periode hanya bisa dikunci setelah berstatus Dibayar.")
    return r["kode_periode"]


def kode_periode(periode_id):
    r = db.satu("select kode_periode, status_periode from hrm.periode_payroll where periode_payroll_id = %s", (periode_id,))
    if not r:
        raise GagalPutus("Periode tidak ditemukan.")
    return r


def daftar_komponen():
    return db.semua("""select kg.*, count(dp.*) as dipakai, coalesce(sum(dp.nominal), 0) as total
                         from hrm.komponen_gaji kg left join hrm.detail_payroll dp using (komponen_id)
                        group by kg.komponen_id order by kg.urutan_tampil""")


def daftar_slip(kode=None, karyawan_id=None):
    return db.semua("""
        select sg.*, pk.payroll_karyawan_id, pk.karyawan_id, pk.total_pendapatan, pk.total_potongan, pk.gaji_bersih,
               k.nama_lengkap as nama, j.nama_jabatan as jabatan, p.kode_periode, p.periode_mulai, p.periode_akhir,
               p.tgl_bayar_rencana, t.tgl_transfer, t.status_transfer
          from hrm.payroll_karyawan pk
          join hrm.periode_payroll p using (periode_payroll_id)
          join hrm.karyawan k using (karyawan_id)
          join hrm.jabatan j using (jabatan_id)
          left join hrm.slip_gaji sg using (payroll_karyawan_id)
          left join hrm.hasil_transfer_gaji t using (payroll_karyawan_id)
         where (%(kode)s::text is null or p.kode_periode = %(kode)s)
           and (%(k)s::text is null or (pk.karyawan_id = %(k)s and sg.status_terbit = 'TERBIT'))
         order by p.periode_mulai desc, k.nama_lengkap""", {"kode": kode, "k": karyawan_id})


def detail_slip(payroll_karyawan_id):
    kepala = db.satu("""
        select pk.*, k.nama_lengkap as nama, k.karyawan_id, j.nama_jabatan as jabatan, d.nama_departemen as departemen,
               d.kode_pusat_biaya, k.nama_bank, right(k.nomor_rekening, 4) as rek_akhir, k.status_ptkp,
               p.kode_periode, p.periode_mulai, p.periode_akhir, p.tgl_bayar_rencana, p.status_periode,
               sg.nomor_slip, sg.status_terbit, sg.tgl_terbit, t.tgl_transfer, t.ref_pembayaran_finance, t.status_transfer
          from hrm.payroll_karyawan pk
          join hrm.karyawan k using (karyawan_id)
          join hrm.jabatan j using (jabatan_id)
          join hrm.departemen d on d.departemen_id = pk.departemen_id
          join hrm.periode_payroll p using (periode_payroll_id)
          left join hrm.slip_gaji sg using (payroll_karyawan_id)
          left join hrm.hasil_transfer_gaji t using (payroll_karyawan_id)
         where pk.payroll_karyawan_id = %s""", (payroll_karyawan_id,))
    if not kepala:
        return None
    baris = db.semua("""select kg.kode_komponen, kg.nama_komponen, kg.jenis_komponen, kg.sumber_komponen,
                               dp.nominal, dp.kuantitas, dp.tarif, dp.dasar_perhitungan, dp.keterangan
                          from hrm.detail_payroll dp join hrm.komponen_gaji kg using (komponen_id)
                         where dp.payroll_karyawan_id = %s order by kg.urutan_tampil""", (payroll_karyawan_id,))
    return {"k": kepala, "baris": baris}
