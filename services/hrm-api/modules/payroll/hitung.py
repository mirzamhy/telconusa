"""Mesin hitung payroll sesuai tabel "Komponen payroll" di Blueprint Integrasi TelkoNusa.

Rumus (contoh Rina EMP-0042 di blueprint: bruto 6.760.115, bersih 6.432.209, biaya 7.374.515):
- Upah tetap = gaji pokok + tunjangan jabatan.
- Transport dan makan = Rp25.000 x hari hadir tepat waktu (absensi berstatus HADIR).
- Lembur: upah per jam = upah / 173. Hari kerja: jam pertama 1,5x, berikutnya 2x. Hari libur 2x.
- BPJS Kesehatan 4% perusahaan, 1% karyawan, upah dibatasi BATAS_BPJS_KES.
- JHT 3,7% perusahaan, 2% karyawan. JP 2% perusahaan, 1% karyawan, upah dibatasi BATAS_JP.
- JKK 0,24% dan JKM 0,3% beban perusahaan.
- PPh 21 = tarif efektif (TER) x (bruto + BPJS Kesehatan perusahaan + JKK + JKM).
- Potongan absensi = upah harian x hari alpa. Komisi dan cicilan pinjaman ditarik dari Finance
  (payroll_finance.tarik_komponen_finance) dan tidak dihapus saat dihitung ulang.

Tarif dan batas di sini nilai simulasi, seperti catatan di blueprint. Cek ke aturan terbaru sebelum dipakai sungguhan.
"""
from datetime import date, timedelta
from decimal import Decimal

from core import db

TRANSPORT_HARIAN = 25_000
BATAS_BPJS_KES = 12_000_000
BATAS_JP = 10_547_400
JAM_PER_BULAN = 173
BONUS_REFERRAL_PER_USE = 10_000
INSENTIF_PER_TIKET = 25_000

# TER bulanan (PP 58/2023): (batas atas penghasilan bruto, tarif). Kategori A: TK/0, TK/1, K/0.
# B: TK/2, TK/3, K/1, K/2. C: K/3.
_TER = {
    "A": [(5_400_000, 0), (5_650_000, .0025), (5_950_000, .005), (6_300_000, .0075), (6_750_000, .01),
          (7_500_000, .0125), (8_550_000, .015), (9_650_000, .0175), (10_050_000, .02), (10_350_000, .0225),
          (10_700_000, .025), (11_050_000, .03), (11_600_000, .035), (12_500_000, .04), (13_750_000, .05),
          (15_100_000, .06), (16_950_000, .07), (19_750_000, .08), (24_150_000, .09), (26_450_000, .10),
          (28_000_000, .11), (30_050_000, .12), (32_400_000, .13), (35_400_000, .14), (39_100_000, .15),
          (43_850_000, .16), (47_800_000, .17), (51_400_000, .18), (56_300_000, .19), (62_200_000, .20),
          (68_600_000, .21), (77_500_000, .22), (89_000_000, .23), (103_000_000, .24), (125_000_000, .25),
          (157_000_000, .26), (206_000_000, .27), (337_000_000, .28), (454_000_000, .29), (550_000_000, .30),
          (695_000_000, .31), (910_000_000, .32), (1_400_000_000, .33), (None, .34)],
    "B": [(6_200_000, 0), (6_500_000, .0025), (6_850_000, .005), (7_300_000, .0075), (9_200_000, .01),
          (10_750_000, .015), (11_250_000, .02), (11_600_000, .025), (12_600_000, .03), (13_600_000, .04),
          (14_950_000, .05), (16_400_000, .06), (18_450_000, .07), (21_850_000, .08), (26_000_000, .09),
          (27_700_000, .10), (29_350_000, .11), (31_450_000, .12), (33_950_000, .13), (37_100_000, .14),
          (41_100_000, .15), (45_800_000, .16), (49_500_000, .17), (53_800_000, .18), (58_500_000, .19),
          (64_000_000, .20), (71_000_000, .21), (80_000_000, .22), (93_000_000, .23), (109_000_000, .24),
          (129_000_000, .25), (163_000_000, .26), (211_000_000, .27), (374_000_000, .28), (459_000_000, .29),
          (555_000_000, .30), (704_000_000, .31), (957_000_000, .32), (1_405_000_000, .33), (None, .34)],
    "C": [(6_600_000, 0), (6_950_000, .0025), (7_350_000, .005), (7_800_000, .0075), (8_850_000, .01),
          (9_800_000, .0125), (10_950_000, .015), (11_200_000, .0175), (12_050_000, .02), (12_950_000, .03),
          (14_150_000, .04), (15_550_000, .05), (17_050_000, .06), (19_500_000, .07), (22_700_000, .08),
          (26_600_000, .09), (28_100_000, .10), (30_100_000, .11), (32_600_000, .12), (35_400_000, .13),
          (38_900_000, .14), (43_000_000, .15), (47_400_000, .16), (51_200_000, .17), (55_800_000, .18),
          (60_400_000, .19), (66_700_000, .20), (74_500_000, .21), (83_200_000, .22), (95_600_000, .23),
          (110_000_000, .24), (134_000_000, .25), (169_000_000, .26), (221_000_000, .27), (390_000_000, .28),
          (463_000_000, .29), (561_000_000, .30), (709_000_000, .31), (965_000_000, .32), (1_419_000_000, .33),
          (None, .34)],
}
_KATEGORI = {"TK/0": "A", "TK/1": "A", "K/0": "A", "TK/2": "B", "TK/3": "B", "K/1": "B", "K/2": "B", "K/3": "C"}


def tarif_ter(ptkp, bruto):
    for batas, tarif in _TER[_KATEGORI.get(ptkp or "TK/0", "A")]:
        if batas is None or bruto <= batas:
            return tarif
    return .34


def _bulat(x):
    return int(Decimal(str(x)).quantize(Decimal("1"), rounding="ROUND_HALF_UP"))


def kali_lembur(jam, jenis_hari):
    """Pengali upah per jam untuk satu pengajuan lembur."""
    jam = float(jam)
    if jenis_hari == "LIBUR":
        return 2 * jam
    return 1.5 * min(jam, 1) + 2 * max(jam - 1, 0)


def hitung_karyawan(k, hari_kerja, hadir_tepat, alpa, lembur_rows, bonus_referral=0, tiket_selesai=0, prorata=None):
    """Hitung satu karyawan. Mengembalikan daftar (kode_komponen, nominal, kuantitas, tarif, dasar, keterangan).

    `bonus_referral` = jumlah pemakaian kode referral karyawan pada periode ini; tiap pemakaian Rp10.000.
    `tiket_selesai` = tiket CRM yang diselesaikan teknisi pada periode ini; tiap tiket Rp25.000.
    `prorata` = (hari kerja aktif, hari kerja periode) untuk karyawan yang masuk atau keluar di tengah periode:
    gaji pokok dan tunjangan jabatan dibayar sebanding hari kerjanya.
    """
    pokok, tunjangan, ket = k["gaji_pokok"], k["tunjangan_jabatan"], None
    if prorata and prorata[1] and prorata[0] < prorata[1]:
        aktif, total = prorata
        pokok, tunjangan = _bulat(pokok * aktif / total), _bulat(tunjangan * aktif / total)
        ket = f"prorata {aktif}/{total} hari kerja"
    upah = pokok + tunjangan
    baris = [("GAJI_POKOK", pokok, None, None, k["gaji_pokok"] if ket else None, ket)]
    if tunjangan:
        baris.append(("TUNJ_JABATAN", tunjangan, None, None, k["tunjangan_jabatan"] if ket else None, ket))
    if hadir_tepat:
        baris.append(("TRANSPORT_MAKAN", TRANSPORT_HARIAN * hadir_tepat, hadir_tepat, TRANSPORT_HARIAN, None,
                      f"{hadir_tepat} hari hadir tepat waktu"))
    if lembur_rows:
        per_jam = upah / JAM_PER_BULAN
        pengali = sum(kali_lembur(r["total_jam"], r["jenis_hari"]) for r in lembur_rows)
        jam = sum(float(r["total_jam"]) for r in lembur_rows)
        baris.append(("LEMBUR", int(pengali * per_jam), jam, _bulat(per_jam), upah,
                      f"{len(lembur_rows)} pengajuan, {jam:g} jam".replace(".", ",")))
    if bonus_referral:
        baris.append(("BONUS_REFERRAL", BONUS_REFERRAL_PER_USE * bonus_referral, bonus_referral,
                      BONUS_REFERRAL_PER_USE, None,
                      f"{bonus_referral} pemakaian kode referral x Rp10.000"))
    if tiket_selesai:
        baris.append(("INSENTIF_TIKET", INSENTIF_PER_TIKET * tiket_selesai, tiket_selesai, INSENTIF_PER_TIKET, None,
                      f"{tiket_selesai} tiket selesai x Rp25.000"))
    if alpa and hari_kerja:
        baris.append(("POT_ABSENSI", _bulat(upah / hari_kerja * alpa), alpa, _bulat(upah / hari_kerja), upah,
                      f"{alpa} hari alpa"))

    dasar_kes, dasar_jp = min(upah, BATAS_BPJS_KES), min(upah, BATAS_JP)
    baris += [
        ("BPJS_KES_KRY", _bulat(dasar_kes * .01), None, .01, dasar_kes, None),
        ("JHT_KRY", _bulat(upah * .02), None, .02, upah, None),
        ("JP_KRY", _bulat(dasar_jp * .01), None, .01, dasar_jp, None),
        ("BPJS_KES_PRSH", _bulat(dasar_kes * .04), None, .04, dasar_kes, None),
        ("JHT_PRSH", _bulat(upah * .037), None, .037, upah, None),
        ("JP_PRSH", _bulat(dasar_jp * .02), None, .02, dasar_jp, None),
        ("JKK", _bulat(upah * .0024), None, .0024, upah, None),
        ("JKM", _bulat(upah * .003), None, .003, upah, None),
    ]
    return baris


def _pph(baris, komponen, ptkp, finance_rows):
    bruto = sum(n for kode, n, *_ in baris if komponen[kode]["jenis_komponen"] == "PENDAPATAN")
    bruto += sum(r["nominal"] for r in finance_rows if r["jenis_komponen"] == "PENDAPATAN")
    dasar = bruto + sum(n for kode, n, *_ in baris
                        if komponen[kode]["jenis_komponen"] == "BEBAN_PERUSAHAAN" and komponen[kode]["masuk_dasar_pph21"])
    tarif = tarif_ter(ptkp, dasar)
    return ("PPH21", int(dasar * tarif), None, tarif, dasar, f"TER bulanan {ptkp or 'TK/0'}")


def hari_kerja_kalender(mulai, akhir):
    n, d = 0, mulai
    while d <= akhir:
        n += d.weekday() < 5
        d += timedelta(days=1)
    return n


def hitung_periode(periode_id, penghitung_id):
    """Hitung semua karyawan aktif dalam periode DRAFT, lalu ubah status menjadi CALCULATED dan susun ringkasan."""
    with db.transaksi() as conn:
        per = conn.execute("select * from hrm.periode_payroll where periode_payroll_id = %s for update",
                           (periode_id,)).fetchone()
        if not per or per["status_periode"] != "DRAFT":
            raise ValueError("Hanya periode berstatus Draf yang bisa dihitung.")
        komponen = {r["kode_komponen"]: r for r in conn.execute("select * from hrm.komponen_gaji").fetchall()}
        mulai, akhir = per["periode_mulai"], per["periode_akhir"]
        orang = conn.execute("""
            select k.karyawan_id, k.gaji_pokok, k.status_ptkp, j.departemen_id, j.tunjangan_jabatan,
                   k.tgl_masuk, k.tgl_keluar
              from hrm.karyawan k join hrm.jabatan j using (jabatan_id)
             where k.status_kerja in ('AKTIF', 'PROBATION', 'ONBOARDING') and k.tgl_masuk <= %s
               and (k.tgl_keluar is null or k.tgl_keluar >= %s)
             order by k.karyawan_id""", (akhir, mulai)).fetchall()
        kalender = hari_kerja_kalender(mulai, akhir)
        hasil = []
        for k in orang:
            kid = k["karyawan_id"]
            jadwal = conn.execute("""select count(*) as n from hrm.jadwal_shift where karyawan_id = %s
                                      and tanggal between %s and %s and status_jadwal = 'TERJADWAL'""",
                                  (kid, mulai, akhir)).fetchone()["n"]
            ab = conn.execute("""select count(*) filter (where status_absensi = 'HADIR') as tepat,
                                        count(*) filter (where status_absensi in ('HADIR','TERLAMBAT','SETENGAH_HARI')) as hadir,
                                        count(*) filter (where status_absensi = 'ALPA') as alpa
                                   from hrm.absensi where karyawan_id = %s and tgl_absensi between %s and %s""",
                              (kid, mulai, akhir)).fetchone()
            lembur = conn.execute("""select lembur_id, total_jam, jenis_hari from hrm.lembur where karyawan_id = %s
                                      and status_pengajuan = 'DISETUJUI' and tanggal between %s and %s""",
                                  (kid, mulai, akhir)).fetchall()
            hari_kerja = jadwal or kalender
            pk = conn.execute("""
                insert into hrm.payroll_karyawan (periode_payroll_id, karyawan_id, departemen_id, gaji_pokok_snapshot,
                                                  status_ptkp_snapshot, hari_kerja, hari_hadir)
                values (%s, %s, %s, %s, %s, %s, %s)
                on conflict (periode_payroll_id, karyawan_id) do update
                   set departemen_id = excluded.departemen_id, gaji_pokok_snapshot = excluded.gaji_pokok_snapshot,
                       status_ptkp_snapshot = excluded.status_ptkp_snapshot, hari_kerja = excluded.hari_kerja,
                       hari_hadir = excluded.hari_hadir
                returning payroll_karyawan_id""",
                               (periode_id, kid, k["departemen_id"], k["gaji_pokok"], k["status_ptkp"],
                                hari_kerja, ab["hadir"])).fetchone()["payroll_karyawan_id"]
            # Hasil tarikan Finance (komisi, pinjaman) dipertahankan; komponen lain dihitung ulang.
            conn.execute("""delete from hrm.detail_payroll dp using hrm.komponen_gaji kg
                             where dp.komponen_id = kg.komponen_id and dp.payroll_karyawan_id = %s
                               and kg.sumber_komponen <> 'FINANCE'""", (pk,))
            finance = conn.execute("""select dp.nominal, kg.jenis_komponen from hrm.detail_payroll dp
                                        join hrm.komponen_gaji kg using (komponen_id) where dp.payroll_karyawan_id = %s""",
                                   (pk,)).fetchall()
            referral = conn.execute("""select count(*) as n from hrm.pemakaian_referral
                                          where karyawan_id = %s and dipakai_pada::date between %s and %s""",
                                    (kid, mulai, akhir)).fetchone()["n"]
            tiket = conn.execute("""select count(*) as n from hrm.tugas_tiket
                                     where karyawan_id = %s and status = 'SELESAI'
                                       and (selesai_pada at time zone 'Asia/Jakarta')::date between %s and %s""",
                                 (kid, mulai, akhir)).fetchone()["n"]
            # Masuk atau keluar di tengah periode: gaji dibayar sebanding hari kerja kalender yang dijalani.
            aktif_dari, aktif_sampai = max(mulai, k["tgl_masuk"]), min(akhir, k["tgl_keluar"] or akhir)
            prorata = (hari_kerja_kalender(aktif_dari, aktif_sampai), kalender)
            baris = hitung_karyawan(k, hari_kerja, ab["tepat"], ab["alpa"], lembur, referral, tiket, prorata)
            baris.append(_pph(baris, komponen, k["status_ptkp"], finance))
            for kode, nominal, qty, tarif, dasar, ket in baris:
                conn.execute("""insert into hrm.detail_payroll (payroll_karyawan_id, komponen_id, nominal, kuantitas, tarif,
                                                                dasar_perhitungan, keterangan)
                                values (%s, %s, %s, %s, %s, %s, %s)""",
                             (pk, komponen[kode]["komponen_id"], nominal, qty, tarif, dasar, ket))
            if lembur:
                conn.execute("update hrm.lembur set periode_payroll_id = %s where lembur_id = any(%s)",
                             (periode_id, [r["lembur_id"] for r in lembur]))
            tot = conn.execute("""select coalesce(sum(dp.nominal) filter (where kg.jenis_komponen = 'PENDAPATAN'), 0) as p,
                                         coalesce(sum(dp.nominal) filter (where kg.jenis_komponen = 'POTONGAN'), 0) as t,
                                         coalesce(sum(dp.nominal) filter (where kg.jenis_komponen = 'BEBAN_PERUSAHAAN'), 0) as b
                                    from hrm.detail_payroll dp join hrm.komponen_gaji kg using (komponen_id)
                                   where dp.payroll_karyawan_id = %s""", (pk,)).fetchone()
            conn.execute("""update hrm.payroll_karyawan set total_pendapatan = %s, total_potongan = %s,
                                   total_beban_perusahaan = %s, gaji_bersih = %s, status_perhitungan = 'CALCULATED'
                             where payroll_karyawan_id = %s""",
                         (tot["p"], tot["t"], tot["b"], tot["p"] - tot["t"], pk))
            hasil.append((kid, tot["p"] - tot["t"]))
        conn.execute("""update hrm.periode_payroll set status_periode = 'CALCULATED', dihitung_oleh_id = %s, tgl_dihitung = now()
                         where periode_payroll_id = %s""", (penghitung_id, periode_id))
        conn.execute("delete from hrm.ringkasan_biaya where periode_payroll_id = %s", (periode_id,))
        conn.execute("select hrm.fn_susun_ringkasan_biaya(%s)", (periode_id,))
    return hasil


def periode_berikut(hari):
    """Usulan periode payroll berikutnya: 21 bulan lalu s.d. 20 bulan ini, dibayar tanggal 28."""
    akhir = date(hari.year, hari.month, 20)
    if hari.day > 20:
        akhir = date(hari.year + (hari.month == 12), hari.month % 12 + 1, 20)
    awal_bulan_lalu = date(akhir.year - (akhir.month == 1), (akhir.month - 2) % 12 + 1, 21)
    return {"kode": f"PAY-{akhir.year}-{akhir.month:02d}", "mulai": awal_bulan_lalu, "akhir": akhir,
            "bayar": date(akhir.year, akhir.month, 28)}
