"""Isi beranda tiap peran dan angka penanda di menu."""
from datetime import timedelta

from core import db
from core.waktu import BULAN3, HARI3, WIB, _menit, _sekarang
from modules.integrasi.services import event_gagal, kode_galat, status_integrasi
from modules.payroll.services import (
    _komponen,
    _pusat_biaya,
    _ringkas_payroll,
    periode_aktif,
    periode_sebelum,
    tahap_periode,
)
from modules.persetujuan.services import antrean_atasan


def _n(sql, params=()):
    return db.satu(sql, params)["n"]


HITUNG = {
    "antrean_atasan": lambda p: len(antrean_atasan(p)),
    "keputusan_manajer": lambda p: _n("""select (select count(*) from hrm.persetujuan_cuti pc join hrm.cuti c using (cuti_id)
                                                where pc.urutan_tahap = 2 and pc.keputusan = 'MENUNGGU' and pc.penyetuju_id = %s
                                                  and c.status_pengajuan = 'DISETUJUI_TAHAP_1')
                                              + (select count(*) from hrm.periode_payroll where status_periode = 'CALCULATED') as n""",
                                         (p.karyawan_id,)),
    "cuti_menunggu": lambda p: _n("""select count(*) as n from hrm.cuti
                                      where status_pengajuan in ('DIAJUKAN', 'DISETUJUI_TAHAP_1')"""),
    "event_gagal": lambda p: _n("""select count(*) as n from hrm.catatan_event
                                    where arah = 'KELUAR' and status_proses in ('GAGAL', 'DEAD_LETTER')"""),
}


def angka_menu(p):
    from web.menu import menu_untuk
    return {m.kunci: HITUNG[m.hitung](p) for m in menu_untuk(p.peran) if m.hitung}


def kehadiran(hari):
    """Ringkasan kehadiran karyawan aktif dan probation pada satu hari."""
    d = db.satu("""
        select count(*) as total,
               count(*) filter (where a.status_absensi = 'HADIR') as hadir,
               count(*) filter (where a.status_absensi in ('TERLAMBAT', 'SETENGAH_HARI')) as terlambat,
               count(*) filter (where a.status_absensi in ('CUTI', 'SAKIT', 'IZIN')
                                   or (a.absensi_id is null and exists (
                                        select 1 from hrm.cuti c where c.karyawan_id = k.karyawan_id
                                           and c.status_pengajuan = 'DISETUJUI'
                                           and %(h)s between c.tgl_mulai and c.tgl_akhir))) as cuti
          from hrm.karyawan k
          left join hrm.absensi a on a.karyawan_id = k.karyawan_id and a.tgl_absensi = %(h)s
         where k.status_kerja in ('AKTIF', 'PROBATION')""", {"h": hari})
    d = dict(d)
    d["masuk"] = d["hadir"] + d["terlambat"]
    d["belum"] = d["total"] - d["masuk"] - d["cuti"]
    d["persen"] = round(d["masuk"] / d["total"] * 100) if d["total"] else 0
    return d


def jam_kerja(k, hari):
    """Tujuh hari kerja terakhir yang ada absen masuknya, untuk grafik jam kerja karyawan."""
    rows = db.semua("""
        select a.tgl_absensi, a.jam_masuk, a.jam_pulang, a.status_absensi, a.menit_terlambat,
               ka.jam_pulang_usulan
          from hrm.absensi a
          left join hrm.koreksi_absensi ka on ka.absensi_id = a.absensi_id and ka.status_koreksi = 'DIAJUKAN'
         where a.karyawan_id = %s and a.tgl_absensi <= %s and a.jam_masuk is not null
         order by a.tgl_absensi desc limit 7""", (k, hari))
    sekarang = _sekarang()
    hasil = []
    for r in reversed(rows):
        t = r["tgl_absensi"]
        d = {"tanggal": t, "status": r["status_absensi"], "telat": r["menit_terlambat"], "masuk": r["jam_masuk"],
             "pulang": r["jam_pulang"], "l": f"{HARI3[t.weekday()]} {t.day}"}
        if r["jam_pulang"]:
            d["menit"] = _menit(r["jam_masuk"], r["jam_pulang"])
        elif t == hari:
            d["menit"] = max(0, min(_menit(r["jam_masuk"], sekarang), 9 * 60))
            d["berjalan"] = True
        elif r["jam_pulang_usulan"]:
            d["menit"] = _menit(r["jam_masuk"], r["jam_pulang_usulan"])
            d["koreksi"] = True
        else:
            d["menit"] = None
        hasil.append(d)
    return hasil


def _grafik_jam(rows):
    data, sorot, tip = [], -1, ""
    for i, r in enumerate(rows):
        warna = ("var(--primary)" if r.get("berjalan") else
                 "var(--warn)" if r["status"] == "TERLAMBAT" or r.get("koreksi") else None)
        data.append({"l": r["l"], "v": None if r["menit"] is None else r["menit"] / 60, "warna": warna,
                     "putus": r.get("koreksi"), "judul": f'{r["l"]}: {(r["menit"] or 0) // 60} jam'})
        if r["status"] == "TERLAMBAT" and sorot < 0:
            t = r["tanggal"]
            sorot = i
            tip = (f'<b>{HARI3[t.weekday()]}, {t.day} {BULAN3[t.month - 1]}</b>'
                   f'<span>Terlambat {r["telat"]} menit</span>')
    return {"data": data, "sorot": sorot, "tip": tip}


def beranda_karyawan(p, hari):
    k = p.karyawan_id
    jk = jam_kerja(k, hari)
    senin = hari - timedelta(days=hari.weekday())
    minggu = [r for r in jk if r["tanggal"] >= senin and r["menit"] is not None]
    jadwal = db.semua("""select js.tanggal, s.nama_shift, s.jam_mulai, s.jam_selesai, js.lokasi_tugas, js.status_jadwal
                           from hrm.jadwal_shift js join hrm.shift s using (shift_id)
                          where js.karyawan_id = %s and js.tanggal between %s and %s
                          order by js.tanggal""", (k, hari, hari + timedelta(days=3)))
    return {
        "kini": next((j for j in jadwal if j["tanggal"] == hari and j["status_jadwal"] != "LIBUR"), None),
        "absen": db.satu("""select jam_masuk, jam_pulang, status_absensi, menit_terlambat from hrm.absensi
                             where karyawan_id = %s and tgl_absensi = %s""", (k, hari)),
        "jadwal": jadwal,
        "saldo": db.satu("""select sc.hak_hari, sc.terpakai_hari
                              from hrm.saldo_cuti sc join hrm.jenis_cuti jc using (jenis_cuti_id)
                             where sc.karyawan_id = %s and jc.kode = 'TAHUNAN' and sc.tahun = %s""", (k, hari.year)),
        "pengajuan": db.semua("""
            select * from (
              select 'leave' as ikon, jc.nama_jenis || ' ' || replace(trim_scale(c.durasi_hari)::text, '.', ',') || ' hari' as judul,
                     c.tgl_mulai as tanggal, c.tgl_akhir as sampai, null as ket, c.status_pengajuan as status, c.tgl_pengajuan as waktu
                from hrm.cuti c join hrm.jenis_cuti jc using (jenis_cuti_id) where c.karyawan_id = %(k)s
              union all
              select 'clock', case when l.darurat then 'Lembur darurat ' else 'Lembur ' end
                              || replace(trim_scale(l.total_jam)::text, '.', ',') || ' jam',
                     l.tanggal, l.tanggal, l.tiket_id, l.status_pengajuan, l.jam_mulai
                from hrm.lembur l where l.karyawan_id = %(k)s
              union all
              select 'doc', 'Koreksi absen', ka.tanggal, ka.tanggal,
                     case ka.jenis_koreksi when 'LUPA_PULANG' then 'lupa absen pulang' when 'LUPA_MASUK' then 'lupa absen masuk'
                          else 'ubah status' end,
                     ka.status_koreksi, ka.tgl_pengajuan
                from hrm.koreksi_absensi ka where ka.karyawan_id = %(k)s
            ) x order by waktu desc limit 4""", {"k": k}),
        "slip": db.satu("""
            select pp.kode_periode, pp.periode_mulai, pp.periode_akhir, pp.tgl_bayar_rencana,
                   pk.total_pendapatan, pk.total_potongan, pk.gaji_bersih,
                   coalesce(sum(dp.nominal) filter (where kg.kode_komponen = 'PPH21'), 0) as pph21,
                   coalesce(sum(dp.nominal) filter (where kg.jenis_komponen = 'POTONGAN' and kg.kode_komponen <> 'PPH21'), 0) as potongan_lain,
                   t.tgl_transfer, t.ref_pembayaran_finance
              from hrm.slip_gaji sg
              join hrm.payroll_karyawan pk using (payroll_karyawan_id)
              join hrm.periode_payroll pp using (periode_payroll_id)
              left join hrm.detail_payroll dp on dp.payroll_karyawan_id = pk.payroll_karyawan_id
              left join hrm.komponen_gaji kg on kg.komponen_id = dp.komponen_id
              left join hrm.hasil_transfer_gaji t on t.payroll_karyawan_id = pk.payroll_karyawan_id
             where pk.karyawan_id = %s and sg.status_terbit = 'TERBIT'
             group by pp.periode_payroll_id, pk.payroll_karyawan_id, t.transfer_id
             order by pp.periode_akhir desc limit 1""", (k,)),
        "sertifikat": db.semua("""select nama_sertifikat, tgl_kedaluwarsa, tgl_kedaluwarsa - %s as sisa_hari
                                    from hrm.sertifikat
                                   where karyawan_id = %s and status_sertifikat = 'AKTIF' and tgl_kedaluwarsa <= %s
                                   order by tgl_kedaluwarsa""", (hari, k, hari + timedelta(days=60))),
        "jam_kerja": jk,
        "grafik_jam": _grafik_jam(jk),
        "menit_minggu": sum(r["menit"] for r in minggu),
        "hari_minggu": len(minggu),
        "koreksi_tunda": next((r for r in jk if r.get("koreksi")), None),
    }


def label_shift(nama):
    """'Teknisi pagi' -> 'Pagi', 'Support shift 1' -> 'Support 1', 'Kantor Senin-Jumat' -> 'Kantor'."""
    n = nama.replace("Teknisi ", "").replace(" shift", "").split(" Senin")[0]
    return n[:1].upper() + n[1:]


def _kelas_shift(jam_mulai):
    if jam_mulai is None:
        return ""
    return "pagi" if jam_mulai.hour < 12 else "siang"


def beranda_atasan(p, hari):
    sekarang = _sekarang()
    tim = db.semua("""
        select k.karyawan_id, k.nama_lengkap as nama, j.nama_jabatan as jabatan,
               a.jam_masuk, a.status_absensi, a.menit_terlambat,
               s.nama_shift, s.jam_mulai as shift_mulai, s.jam_selesai as shift_selesai,
               (select c.tgl_akhir from hrm.cuti c where c.karyawan_id = k.karyawan_id and c.status_pengajuan = 'DISETUJUI'
                   and %(h)s between c.tgl_mulai and c.tgl_akhir limit 1) as cuti_sampai,
               (select jc.nama_jenis from hrm.cuti c join hrm.jenis_cuti jc using (jenis_cuti_id)
                 where c.karyawan_id = k.karyawan_id and c.status_pengajuan = 'DISETUJUI'
                   and %(h)s between c.tgl_mulai and c.tgl_akhir limit 1) as cuti_jenis
          from hrm.karyawan k
          join hrm.jabatan j using (jabatan_id)
          left join hrm.absensi a on a.karyawan_id = k.karyawan_id and a.tgl_absensi = %(h)s
          left join hrm.jadwal_shift js on js.karyawan_id = k.karyawan_id and js.tanggal = %(h)s and js.status_jadwal = 'TERJADWAL'
          left join hrm.shift s on s.shift_id = js.shift_id
         where k.atasan_id = %(k)s and k.status_kerja in ('AKTIF', 'PROBATION')
         order by k.nama_lengkap""", {"k": p.karyawan_id, "h": hari})
    tim = [dict(t) for t in tim]
    for t in tim:
        if t["cuti_sampai"]:
            t["ket"], t["pil"] = f'{t["cuti_jenis"]} s.d. {t["cuti_sampai"].day} {BULAN3[t["cuti_sampai"].month - 1]}', ("leave", "Cuti")
        elif t["jam_masuk"]:
            jm = t["jam_masuk"].astimezone(WIB)
            telat = f' · {t["menit_terlambat"]} menit' if t["menit_terlambat"] else ""
            t["ket"] = f"Masuk {jm.hour:02d}.{jm.minute:02d}{telat}"
            t["pil"] = ("warn", "Terlambat") if t["status_absensi"] == "TERLAMBAT" else ("ok", "Hadir")
        elif t["shift_mulai"] and hari == sekarang.date() and t["shift_mulai"] > sekarang.time():
            t["ket"], t["pil"] = f'Shift mulai {t["shift_mulai"].hour:02d}.{t["shift_mulai"].minute:02d}', ("", "Belum mulai")
        elif t["shift_mulai"] is None:
            t["ket"], t["pil"] = "Tidak ada jadwal hari ini", ("", "Libur")
        else:
            t["ket"], t["pil"] = "Belum ada absen masuk", ("bad", "Belum absen")

    hari5 = [hari + timedelta(days=i) for i in range(5)]
    ids = [t["karyawan_id"] for t in tim] or [""]
    jadwal = db.semua("""select js.karyawan_id, js.tanggal, s.nama_shift, s.jam_mulai, s.jam_selesai, js.lokasi_tugas
                           from hrm.jadwal_shift js join hrm.shift s using (shift_id)
                          where js.karyawan_id = any(%s) and js.tanggal between %s and %s and js.status_jadwal = 'TERJADWAL'""",
                      (ids, hari5[0], hari5[-1]))
    cuti = db.semua("""select c.karyawan_id, c.tgl_mulai, c.tgl_akhir, jc.nama_jenis, c.status_pengajuan
                         from hrm.cuti c join hrm.jenis_cuti jc using (jenis_cuti_id)
                        where c.karyawan_id = any(%s) and c.status_pengajuan in ('DIAJUKAN', 'DISETUJUI_TAHAP_1', 'DISETUJUI')
                          and c.tgl_mulai <= %s and c.tgl_akhir >= %s""", (ids, hari5[-1], hari5[0]))
    grid = {t["karyawan_id"]: [[] for _ in hari5] for t in tim}
    for j in jadwal:
        i = (j["tanggal"] - hari).days
        jm, js_ = j["jam_mulai"], j["jam_selesai"]
        grid[j["karyawan_id"]][i].append({"kelas": _kelas_shift(jm), "judul": label_shift(j["nama_shift"]),
                                          "ket": j["lokasi_tugas"] or f"{jm.hour:02d}.{jm.minute:02d}–{js_.hour:02d}.{js_.minute:02d}"})
    for c in cuti:
        for i, d in enumerate(hari5):
            if c["tgl_mulai"] <= d <= c["tgl_akhir"]:
                disetujui = c["status_pengajuan"] == "DISETUJUI"
                grid[c["karyawan_id"]][i] = [{"kelas": "cuti" if disetujui else "ajuan", "judul": c["nama_jenis"],
                                              "ket": "disetujui" if disetujui else "menunggu keputusan"}]
    lembur = {r["karyawan_id"]: r for r in db.semua("""
        select l.karyawan_id,
               coalesce(sum(l.total_jam) filter (where l.status_pengajuan = 'DISETUJUI'), 0) as jam,
               coalesce(sum(l.total_jam) filter (where l.status_pengajuan = 'DIAJUKAN'), 0) as menunggu
          from hrm.lembur l join hrm.karyawan k using (karyawan_id)
         where k.atasan_id = %s and date_trunc('month', l.tanggal) = date_trunc('month', %s::date)
         group by l.karyawan_id""", (p.karyawan_id, hari))}
    antrean = antrean_atasan(p)
    return {"tim": tim, "antrean": antrean, "hari5": hari5, "grid": grid,
            "hari3": HARI3, "lembur": lembur,
            "lembur_jam": sum(r["jam"] for r in lembur.values()),
            "lembur_menunggu": sum(r["menunggu"] for r in lembur.values()),
            "hadir": sum(1 for t in tim if t["jam_masuk"]),
            "terlambat": sum(1 for t in tim if t["status_absensi"] == "TERLAMBAT"),
            "jumlah_cuti": sum(1 for t in tim if t["cuti_sampai"]),
            "jumlah_cuti_antrean": sum(1 for a in antrean if a["jenis"] == "cuti"),
            "cuti_nama": [t["nama"] for t in tim if t["cuti_sampai"]],
            "cuti_sampai": min((t["cuti_sampai"] for t in tim if t["cuti_sampai"]), default=None)}


def beranda_staf_hr(p, hari):
    ringkas = db.satu("""
        select (select count(*) from hrm.karyawan where status_kerja in ('AKTIF', 'PROBATION')) as aktif,
               (select count(*) from hrm.karyawan where status_kerja = 'ONBOARDING') as onboarding,
               (select count(*) from hrm.departemen) as departemen,
               (select count(*) from hrm.cuti where status_pengajuan = 'DIAJUKAN') as cuti_atasan,
               (select count(*) from hrm.cuti where status_pengajuan = 'DISETUJUI_TAHAP_1') as cuti_tahap2,
               (select count(*) from hrm.lembur where status_pengajuan = 'DIAJUKAN') as lembur,
               (select count(*) from hrm.koreksi_absensi where status_koreksi = 'DIAJUKAN') as koreksi,
               (select count(*) from hrm.onboarding where status_proses = 'BERJALAN') as onboarding_jalan""")
    tindak = db.semua("""
        select x.*, k.nama_lengkap as nama, j.nama_jabatan as jabatan, d.nama_departemen as departemen from (
          select 1 as urut, o.karyawan_id, 'Onboarding' as hal, 'Mulai ' as ket, o.tgl_mulai as tanggal,
                 null::int as sisa_hari, '/rekrutmen' as url, 'Lengkapi' as aksi
            from hrm.onboarding o where o.status_proses = 'BERJALAN'
          union all
          select 2, ka.karyawan_id,
                 'Koreksi absen · ' || case ka.jenis_koreksi when 'LUPA_PULANG' then 'lupa pulang'
                                         when 'LUPA_MASUK' then 'lupa masuk' else 'ubah status' end,
                 'Untuk ', ka.tanggal, null, '/absensi', 'Periksa'
            from hrm.koreksi_absensi ka where ka.status_koreksi = 'DIAJUKAN'
          union all
          select 3, kk.karyawan_id, 'Kontrak ' || lower(kk.jenis_kontrak) || ' berakhir', 'Berakhir ',
                 kk.tgl_akhir, kk.tgl_akhir - %(h)s, '/karyawan', 'Tinjau'
            from hrm.kontrak_kerja kk where kk.tgl_akhir between %(h)s and %(batas)s
          union all
          select 4, s.karyawan_id, s.nama_sertifikat, 'Kedaluwarsa ', s.tgl_kedaluwarsa,
                 s.tgl_kedaluwarsa - %(h)s, '/sertifikat', 'Ingatkan'
            from hrm.sertifikat s where s.status_sertifikat = 'AKTIF' and s.tgl_kedaluwarsa between %(h)s and %(batas)s
        ) x
        join hrm.karyawan k on k.karyawan_id = x.karyawan_id
        join hrm.jabatan j on j.jabatan_id = k.jabatan_id
        join hrm.departemen d on d.departemen_id = j.departemen_id
        order by x.urut, x.sisa_hari nulls first limit 8""", {"h": hari, "batas": hari + timedelta(days=60)})
    dep = db.semua("""select nama_departemen, jumlah_karyawan_aktif as jumlah from hrm.v_departemen
                       order by jumlah_karyawan_aktif desc, nama_departemen""")
    return {"ringkas": ringkas, "tindak": tindak, "departemen": dep,
            "dep_maks": max([d["jumlah"] for d in dep] + [1]), "hadir": kehadiran(hari), "gagal": event_gagal(),
            "kode_galat": kode_galat}


def beranda_staf_payroll(p, hari):
    per = periode_aktif()
    if not per:
        return {"periode": None}
    pid = per["periode_payroll_id"]
    masukan = db.semua("""
        select k.karyawan_id, k.nama_lengkap as nama, kg.nama_komponen, kg.sumber_komponen, kg.jenis_komponen,
               dp.nominal, dp.keterangan
          from hrm.detail_payroll dp
          join hrm.komponen_gaji kg using (komponen_id)
          join hrm.payroll_karyawan pk using (payroll_karyawan_id)
          join hrm.karyawan k on k.karyawan_id = pk.karyawan_id
         where pk.periode_payroll_id = %s and kg.sumber_komponen in ('FINANCE', 'LEMBUR')
         order by kg.sumber_komponen, k.nama_lengkap limit 10""", (pid,))
    lembur = db.satu("""select coalesce(sum(total_jam), 0) as jam from hrm.lembur
                         where status_pengajuan = 'DISETUJUI' and tanggal between %s and %s""",
                     (per["periode_mulai"], per["periode_akhir"]))["jam"]
    komisi_event = db.satu("""select dibuat_pada from hrm.catatan_event
                               where arah = 'MASUK' and jenis_event = 'commission.finalized' and referensi_id = %s
                               order by dibuat_pada desc limit 1""", (per["kode_periode"],))
    sebelum = periode_sebelum(per)
    riwayat = db.semua("""select p.kode_periode, p.status_periode, p.tgl_bayar_rencana, p.ref_jurnal_finance,
                                 coalesce(sum(pk.total_pendapatan + pk.total_beban_perusahaan), 0) as biaya
                            from hrm.periode_payroll p left join hrm.payroll_karyawan pk using (periode_payroll_id)
                           group by p.periode_payroll_id order by p.periode_mulai desc limit 4""")
    return {"periode": per, "tahap": tahap_periode(per["status_periode"]),
            "ringkas": _ringkas_payroll(pid), "lalu": _ringkas_payroll(sebelum["periode_payroll_id"]) if sebelum else None,
            "sebelum": sebelum, "masukan": masukan, "lembur_jam": lembur,
            "pendapatan": _komponen(pid, ["PENDAPATAN"]), "potongan": _komponen(pid, ["POTONGAN", "BEBAN_PERUSAHAAN"]),
            "komisi_event": komisi_event,
            "komisi_ditarik": any(m["sumber_komponen"] == "FINANCE" for m in masukan),
            "riwayat": riwayat, "pusat_biaya": _pusat_biaya(pid),
            "saya_penghitung": per["dihitung_oleh_id"] == p.karyawan_id}


def beranda_manajer_hr(p, hari):
    per = periode_aktif()
    keputusan = db.semua("""
        select * from (
          select k.karyawan_id, k.nama_lengkap as nama,
                 jc.nama_jenis || ' ' || replace(trim_scale(c.durasi_hari)::text, '.', ',') || ' hari' as judul,
                 'Mulai' as ket, c.tgl_mulai as tanggal, null::int as sisa_hari, 'cuti' as jenis
            from hrm.cuti c join hrm.jenis_cuti jc using (jenis_cuti_id) join hrm.karyawan k using (karyawan_id)
           where c.status_pengajuan = 'DISETUJUI_TAHAP_1'
          union all
          select k.karyawan_id, k.nama_lengkap, 'Kontrak ' || lower(kk.jenis_kontrak), 'Berakhir', kk.tgl_akhir,
                 kk.tgl_akhir - %s, 'kontrak'
            from hrm.kontrak_kerja kk join hrm.karyawan k using (karyawan_id)
           where kk.tgl_akhir between %s and %s
        ) x order by jenis, tanggal""", (hari, hari, hari + timedelta(days=60)))
    kontrak = [x for x in keputusan if x["jenis"] == "kontrak"]
    sebelum = periode_sebelum(per) if per else None
    return {"periode": per, "ringkas": _ringkas_payroll(per["periode_payroll_id"]) if per else None,
            "lalu": _ringkas_payroll(sebelum["periode_payroll_id"]) if sebelum else None, "sebelum": sebelum,
            "pusat_biaya": _pusat_biaya(per["periode_payroll_id"]) if per else [],
            "keputusan": keputusan, "kontrak": kontrak, "integrasi": status_integrasi(hari),
            "jumlah_keputusan": HITUNG["keputusan_manajer"](p),
            "hadir": kehadiran(hari), "gagal": event_gagal(), "kode_galat": kode_galat,
            "saya_penghitung": bool(per) and per["dihitung_oleh_id"] == p.karyawan_id}
