"""Tes modul layanan mandiri, Staf HR, dan Payroll terhadap database uji (supabase/01-06).

Berjalan sesudah test_integrasi dan test_keputusan (urutan nama file), jadi PAY-2026-11 sudah dibayar
dan PAY-2026-12 berstatus Draf dengan tarikan Finance (komisi 40.000, pinjaman 250.000) untuk Rina.
"""
import os
import re
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from core import db
from core.waktu import WIB
from main import create_app
from modules.akun import services as akun

PW = "demo-rahasia-123"


@pytest.fixture(scope="module")
def client():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL belum diisi")
    cfg = {"DATABASE_URL": dsn, "DB_POOL_MAX": 2, "JWT_SECRET": "w" * 40, "JWT_MENIT": 60,
           "CLIENT_SECRET": {"CRM": "rahasia-crm"}, "WEBHOOK_SECRET": {}, "WEBHOOK_URL": {},
           "BASE_URL": {}, "SECRET_HRM_DI": {}, "HARI_DEMO": "2026-11-24", "DEMO": True}
    with TestClient(create_app(cfg)) as c:
        akun.buat_akun_demo(PW)
        if not akun.karyawan_punya_akun("EMP-0001"):
            akun.buat_akun("EMP-0001", "hendra", PW, ["KARYAWAN"])
        yield c


def masuk(c, username):
    c.cookies.clear()
    token = re.search(r'name="csrf" value="([^"]+)"', c.get("/masuk").text).group(1)
    assert c.post("/masuk", data={"username": username, "password": PW, "csrf": token, "lanjut": "/"},
                  follow_redirects=False).status_code == 303


def kirim(c, url, **data):
    data["csrf"] = re.search(r'name="csrf" value="([^"]+)"', c.get("/").text).group(1)
    r = c.post(url, data=data, follow_redirects=False)
    assert r.status_code == 303, (url, r.status_code, r.text[:300])
    return r, unquote(r.cookies.get("hrm_flash") or "")


# ---------- Absensi saya dan koreksi ----------

def test_absen_masuk_lalu_pulang(client):
    masuk(client, "hendra")
    _, pesan = kirim(client, "/absensi-saya/masuk")
    assert "Absen masuk" in pesan
    a = db.satu("select * from hrm.absensi where karyawan_id = 'EMP-0001' and tgl_absensi = '2026-11-24'")
    assert a and a["metode_absensi"] == "WEB" and a["status_absensi"] == "HADIR"
    assert "sudah tercatat" in kirim(client, "/absensi-saya/masuk")[1]
    kirim(client, "/absensi-saya/pulang")
    assert db.satu("select jam_pulang from hrm.absensi where karyawan_id = 'EMP-0001' and tgl_absensi = '2026-11-24'")["jam_pulang"]
    assert "sudah tercatat" in kirim(client, "/absensi-saya/pulang")[1]
    assert client.get("/absensi-saya").status_code == 200


def test_koreksi_disetujui_staf_hr(client):
    masuk(client, "rina")
    _, pesan = kirim(client, "/absensi-saya/koreksi", tanggal="2026-11-23", jenis="LUPA_MASUK", jam_masuk="06:40",
                     alasan="GPS tidak terbaca di basement")
    assert "diajukan" in pesan
    kid = db.satu("select koreksi_id from hrm.koreksi_absensi where karyawan_id = 'EMP-0042' and tanggal = '2026-11-23'")["koreksi_id"]
    masuk(client, "lina")
    assert "Koreksi absen menunggu" in client.get("/absensi").text
    kirim(client, f"/absensi/koreksi/{kid}", keputusan="setuju")
    a = db.satu("select * from hrm.absensi where karyawan_id = 'EMP-0042' and tgl_absensi = '2026-11-23'")
    wib = a["jam_masuk"].astimezone(WIB)
    assert a["metode_absensi"] == "KOREKSI" and (wib.hour, wib.minute) == (6, 40)


def test_koreksi_di_periode_payroll_terkunci_ditahan(client):
    kid = db.satu("select koreksi_id from hrm.koreksi_absensi where karyawan_id = 'EMP-0042' and tanggal = '2026-11-20'")["koreksi_id"]
    masuk(client, "lina")
    _, pesan = kirim(client, f"/absensi/koreksi/{kid}", keputusan="setuju")
    assert "sudah dihitung" in pesan
    assert db.satu("select status_koreksi from hrm.koreksi_absensi where koreksi_id = %s", (kid,))["status_koreksi"] == "DIAJUKAN"


# ---------- Cuti & lembur ----------

def test_ajukan_dan_batalkan_cuti(client):
    masuk(client, "rina")
    _, pesan = kirim(client, "/cuti-saya/cuti", jenis="TAHUNAN", mulai="2026-12-28", akhir="2026-12-30", alasan="Akhir tahun")
    assert "3 hari diajukan" in pesan
    assert "Sudah ada pengajuan" in kirim(client, "/cuti-saya/cuti", jenis="TAHUNAN", mulai="2026-12-29", akhir="2026-12-29")[1]
    assert "kurang untuk" in kirim(client, "/cuti-saya/cuti", jenis="TAHUNAN", mulai="2026-12-01", akhir="2026-12-18")[1]
    c = db.satu("select * from hrm.cuti where karyawan_id = 'EMP-0042' and tgl_mulai = '2026-12-28'")
    assert c["status_pengajuan"] == "DIAJUKAN" and c["durasi_hari"] == 3
    kirim(client, f"/cuti-saya/cuti/{c['cuti_id']}/batal")
    assert db.satu("select status_pengajuan from hrm.cuti where cuti_id = %s", (c["cuti_id"],))["status_pengajuan"] == "DIBATALKAN"


def test_aturan_lembur(client):
    masuk(client, "rina")
    assert "Lembur biasa diajukan sebelum" in kirim(client, "/cuti-saya/lembur", tanggal="2026-11-20", jam_mulai="17:00",
                                                    jam_selesai="19:00", alasan="x")[1]
    assert "nomor tiket" in kirim(client, "/cuti-saya/lembur", tanggal="2026-11-24", jam_mulai="17:00",
                                  jam_selesai="19:00", alasan="gangguan", darurat="1")[1]
    assert "paling lama 4 jam" in kirim(client, "/cuti-saya/lembur", tanggal="2026-11-26", jam_mulai="16:00",
                                        jam_selesai="21:00", alasan="x")[1]
    kirim(client, "/cuti-saya/lembur", tanggal="2026-11-26", jam_mulai="22:30", jam_selesai="00:30", alasan="Migrasi ODP malam")
    l = db.satu("select * from hrm.lembur where karyawan_id = 'EMP-0042' and tanggal = '2026-11-26'")
    assert l["total_jam"] == 2 and l["status_pengajuan"] == "DIAJUKAN" and l["jenis_hari"] == "KERJA"


# ---------- Staf HR ----------

def test_atur_shift_dan_saldo(client):
    masuk(client, "lina")
    _, pesan = kirim(client, "/absensi/jadwal", karyawan="EMP-0043", mulai="2026-11-26", akhir="2026-11-29", shift="SFT-PAGI",
                     lokasi="WO-000150", lewati="1")
    assert "2 jadwal" in pesan  # Kamis dan Jumat, Sabtu-Minggu dilewati
    assert "hari ini" in kirim(client, "/absensi/jadwal", karyawan="EMP-0043", mulai="2026-11-20", akhir="2026-11-21", shift="SFT-PAGI")[1]
    _, pesan = kirim(client, "/cuti/saldo-awal", tahun="2027")
    assert "dibuat untuk" in pesan
    assert db.satu("select count(*) as n from hrm.saldo_cuti where tahun = 2027")["n"] >= 15
    assert "tidak boleh lebih kecil" in kirim(client, "/cuti/saldo", karyawan_id="EMP-0044", tahun="2026", hak="2")[1]


def test_kinerja_sertifikat_disiplin(client):
    masuk(client, "lina")
    kirim(client, "/kinerja/penilaian", karyawan_id="EMP-0042", tahun="2026", kuartal="4", kpi="88", perilaku="80",
          kehadiran="", sumber="INTERNAL")
    p = db.satu("select * from hrm.penilaian_kinerja where karyawan_id = 'EMP-0042' and tahun = 2026 and kuartal = 4")
    assert p and p["penilai_id"] == "EMP-0010" and 0 <= p["nilai_kehadiran"] <= 100
    assert "diri sendiri" in kirim(client, "/kinerja/penilaian", karyawan_id="EMP-0010", tahun="2026", kuartal="4",
                                   kpi="90", perilaku="90", kehadiran="90")[1]
    assert "CRM" in kirim(client, "/kinerja/penilaian", karyawan_id="EMP-0043", tahun="2026", kuartal="4", kpi="",
                          perilaku="80", kehadiran="90", sumber="CRM")[1]  # alamat CRM belum diisi
    kirim(client, "/kinerja/sertifikat", karyawan_id="EMP-0045", jenis="K3_KETINGGIAN", nama="K3 Bekerja di Ketinggian",
          nomor="K3H-2026-0045", terbit="2026-11-20", kedaluwarsa="2029-11-20")
    assert "sudah terdaftar" in kirim(client, "/kinerja/sertifikat", karyawan_id="EMP-0045", jenis="K3_KETINGGIAN",
                                      nama="K3", nomor="K3H-2026-0045", terbit="2026-11-20")[1]
    assert "wajib punya tanggal akhir" in kirim(client, "/kinerja/disiplin", karyawan_id="EMP-0045", jenis="SKORSING",
                                                alasan="x", mulai="2026-11-24")[1]
    kirim(client, "/kinerja/disiplin", karyawan_id="EMP-0045", jenis="SKORSING", alasan="Tidak memakai APD", mulai="2026-11-25",
          akhir="2026-11-27")
    tersedia = db.semua("select karyawan_id from hrm.fn_karyawan_tersedia('TEKNISI', 'AREA-JKT-SEL', '2026-11-25', 'SFT-PAGI')")
    assert "EMP-0045" not in [r["karyawan_id"] for r in tersedia]  # skorsing menutup penugasan dari CRM


def test_rekrutmen_sampai_offboarding(client):
    masuk(client, "lina")
    jabatan = db.satu("select jabatan_id from hrm.jabatan where nama_jabatan = 'Teknisi Lapangan'")["jabatan_id"]
    kirim(client, "/rekrutmen/pelamar", jabatan_id=str(jabatan), nama="Andi Kurniawan", email="andi@contoh.test")
    pid = db.satu("select pelamar_id from hrm.pelamar where email = 'andi@contoh.test'")["pelamar_id"]
    assert "Hanya pelamar" in kirim(client, f"/rekrutmen/{pid}/terima", tgl_masuk="2026-12-01", gaji="5000000", area_id="2")[1]
    for tahap in ("BERKAS", "TES", "WAWANCARA", "PENAWARAN"):
        kirim(client, f"/rekrutmen/{pid}/seleksi", tahap=tahap, hasil="LULUS")
    assert db.satu("select status_lamaran from hrm.pelamar where pelamar_id = %s", (pid,))["status_lamaran"] == "DITAWARI"
    area = db.satu("select area_id from hrm.area_kerja where kode = 'AREA-JKT-SEL'")["area_id"]
    r, pesan = kirim(client, f"/rekrutmen/{pid}/terima", tgl_masuk="2026-11-24", gaji="5000000", area_id=str(area),
                     atasan_id="EMP-0007", ptkp="TK/0")
    kid = r.headers["location"].rsplit("/", 1)[1]
    assert "diterima" in pesan and "Cek anggaran dilewati" in pesan
    k = db.satu("select * from hrm.karyawan where karyawan_id = %s", (kid,))
    assert k["status_kerja"] == "ONBOARDING" and k["pelamar_id"] == pid
    assert db.satu("select 1 from hrm.catatan_event where jenis_event = 'employee.hired' and referensi_id = %s", (kid,))
    assert db.satu("select jenis_kontrak from hrm.kontrak_kerja where karyawan_id = %s", (kid,))["jenis_kontrak"] == "PROBATION"
    kirim(client, f"/rekrutmen/onboarding/{kid}/selesai")
    assert db.satu("select status_kerja from hrm.karyawan where karyawan_id = %s", (kid,))["status_kerja"] == "PROBATION"
    ev = db.satu("""select payload from hrm.catatan_event where jenis_event = 'employee.updated' and referensi_id = %s
                   order by dibuat_pada desc limit 1""", (kid,))
    assert ev["payload"]["data"]["changed_fields"] == ["status"] and ev["payload"]["data"]["status"] == "PROBATION"
    # Perubahan gaji tidak boleh bocor lewat event ke modul lain.
    sebelum = db.satu("select count(*) as n from hrm.catatan_event where jenis_event = 'employee.updated'")["n"]
    db.satu("update hrm.karyawan set gaji_pokok = gaji_pokok + 1 where karyawan_id = %s returning 1", (kid,))
    assert db.satu("select count(*) as n from hrm.catatan_event where jenis_event = 'employee.updated'")["n"] == sebelum

    assert client.get(f"/karyawan/{kid}").status_code == 200
    assert "Calon atasan adalah bawahan" in kirim(client, "/karyawan/EMP-0007/ubah", jabatan_id=str(jabatan), atasan_id="EMP-0042",
                                                   gaji="9000000")[1]
    assert "minimal 30 hari" in kirim(client, f"/karyawan/{kid}/offboarding", jenis="RESIGN", efektif="2026-12-01",
                                      alasan="Pindah kota")[1]
    kirim(client, f"/karyawan/{kid}/offboarding", jenis="PHK", efektif="2026-11-24", alasan="Gagal masa percobaan")
    assert db.satu("select 1 from hrm.catatan_event where jenis_event = 'employee.offboarding' and referensi_id = %s", (kid,))
    kirim(client, f"/karyawan/{kid}/offboarding/selesai")
    k = db.satu("select * from hrm.karyawan where karyawan_id = %s", (kid,))
    assert k["status_kerja"] == "TERMINATED" and str(k["tgl_keluar"]) == "2026-11-24"
    assert db.satu("""select 1 from hrm.catatan_event where jenis_event = 'employee.terminated' and referensi_id = %s""", (kid,))


def test_kehadiran_tim(client):
    masuk(client, "teguh")
    html = client.get("/tim").text
    assert "Rina" in html and "Bayu" in html


# ---------- Payroll dan slip ----------

def test_slip_terbit_setelah_payroll_paid(client):
    assert db.satu("select status_terbit from hrm.slip_gaji where nomor_slip = 'SLIP-2026-11-0042'")["status_terbit"] == "TERBIT"
    masuk(client, "rina")
    html = client.get("/slip-saya").text
    assert "SLIP-2026-11-0042" in html and "Rp6.432.209" in html
    lain = db.satu("""select pk.payroll_karyawan_id from hrm.payroll_karyawan pk join hrm.periode_payroll p using (periode_payroll_id)
                       where p.kode_periode = 'PAY-2027-01' limit 1""")
    assert client.get(f"/slip-saya/{lain['payroll_karyawan_id']}").status_code == 404


def test_hitung_payroll_pakai_absensi_dan_tarikan_finance(client):
    per = db.satu("select * from hrm.periode_payroll where kode_periode = 'PAY-2026-12'")
    assert per["status_periode"] == "DRAFT"
    masuk(client, "dimas")
    _, pesan = kirim(client, f"/payroll/{per['periode_payroll_id']}/hitung")
    assert "karyawan dihitung" in pesan
    assert db.satu("select status_periode from hrm.periode_payroll where kode_periode = 'PAY-2026-12'")["status_periode"] == "CALCULATED"
    rina = db.satu("""select * from hrm.payroll_karyawan where periode_payroll_id = %s and karyawan_id = 'EMP-0042'""",
                   (per["periode_payroll_id"],))
    rincian = {r["kode_komponen"]: r["nominal"] for r in db.semua(
        """select kg.kode_komponen, dp.nominal from hrm.detail_payroll dp join hrm.komponen_gaji kg using (komponen_id)
            where dp.payroll_karyawan_id = %s""", (rina["payroll_karyawan_id"],))}
    # 23 Nov hadir tepat waktu (koreksi), 24 Nov hadir: 2 x 25.000. Komisi dan pinjaman dari Finance tetap ada.
    assert rincian["TRANSPORT_MAKAN"] == 50_000 and rincian["KOMISI"] == 40_000 and rincian["POT_PINJAMAN"] == 250_000
    assert rina["total_pendapatan"] == 6_090_000
    assert rincian["PPH21"] == 63_624  # TER A 1% x (6.090.000 + 240.000 + 14.400 + 18.000)
    assert rina["gaji_bersih"] == 6_090_000 - 60_000 - 120_000 - 60_000 - 63_624 - 250_000
    jumlah = db.satu("select count(*) as n from hrm.payroll_karyawan where periode_payroll_id = %s", (per["periode_payroll_id"],))["n"]
    assert jumlah >= 15
    assert db.satu("select count(*) as n from hrm.ringkasan_biaya where periode_payroll_id = %s", (per["periode_payroll_id"],))["n"] >= 5
    assert "Hanya periode berstatus Draf" in kirim(client, f"/payroll/{per['periode_payroll_id']}/hitung")[1]


def test_buat_periode_dan_hak_akses(client):
    masuk(client, "dimas")
    assert "bertumpuk" in kirim(client, "/payroll/baru", kode="PAY-2026-13", mulai="2026-12-01", akhir="2026-12-31",
                                bayar="2026-12-31")[1]
    kirim(client, "/payroll/baru", kode="PAY-2027-06", mulai="2027-05-21", akhir="2027-06-20", bayar="2027-06-28")
    assert db.satu("select status_periode from hrm.periode_payroll where kode_periode = 'PAY-2027-06'")["status_periode"] == "DRAFT"
    assert client.get("/komponen-gaji").status_code == 200 and client.get("/slip?p=PAY-2026-11").status_code == 200
    masuk(client, "sari")  # Manajer HR boleh melihat periode tetapi tidak menghitung
    assert client.get("/payroll").status_code == 200
    pid = db.satu("select periode_payroll_id from hrm.periode_payroll where kode_periode = 'PAY-2027-06'")["periode_payroll_id"]
    token = re.search(r'name="csrf" value="([^"]+)"', client.get("/").text).group(1)
    assert client.post(f"/payroll/{pid}/hitung", data={"csrf": token}, follow_redirects=False).status_code == 403


# ---------- Tambah karyawan langsung dan data master ----------

def _form(c, url, **data):
    data["csrf"] = re.search(r'name="csrf" value="([^"]+)"', c.get("/").text).group(1)
    return c.post(url, data=data, follow_redirects=False)


def test_tambah_karyawan_langsung(client):
    masuk(client, "lina")
    assert "Tambah karyawan" in client.get("/karyawan/baru").text
    jab = db.satu("select jabatan_id from hrm.jabatan order by jabatan_id limit 1")["jabatan_id"]
    r = _form(client, "/karyawan/baru", nama="Budi Lama", nik="3201010101010001", jabatan_id=jab, area_id="",
              atasan_id="", email="budi.lama@telkonusa.test", telepon="0812", tgl_masuk="2026-11-02",
              jenis_kontrak="PROBATION", kontrak_akhir="", gaji=7000000, ptkp="K/1", bank="BCA", rekening="123")
    assert r.status_code == 303, r.text[:300]
    kid = r.headers["location"].rsplit("/", 1)[1]
    k = db.satu("select * from hrm.karyawan where karyawan_id = %s", (kid,))
    assert k["nama_lengkap"] == "Budi Lama" and k["status_kerja"] == "PROBATION" and k["gaji_pokok"] == 7000000
    kk = db.satu("select * from hrm.kontrak_kerja where karyawan_id = %s", (kid,))
    assert kk["jenis_kontrak"] == "PROBATION" and (kk["tgl_akhir"] - kk["tgl_mulai"]).days == 89
    assert db.satu("""select 1 from hrm.catatan_event where jenis_event = 'employee.hired' and referensi_id = %s""", (kid,))
    halaman = client.get(f"/karyawan/{kid}")
    assert halaman.status_code == 200 and "Akun dibuat: login dengan email budi.lama@telkonusa.test" in halaman.text
    # akun login langsung dibuat, username dari email, peran sesuai jabatan (Direktur Utama -> ATASAN)
    akun = db.satu("""select p.username, array_agg(r.nama_peran order by r.nama_peran) as peran
                         from hrm.pengguna p join hrm.pengguna_peran using (pengguna_id) join hrm.peran r using (peran_id)
                        where p.karyawan_id = %s group by p.username""", (kid,))
    assert akun == {"username": "budi.lama", "peran": ["ATASAN", "KARYAWAN"]}

    # email dobel dan PKWT tanpa tanggal akhir ditolak dengan pesan, isian tetap ada
    r = _form(client, "/karyawan/baru", nama="Budi Dua", jabatan_id=jab, email="budi.lama@telkonusa.test",
              tgl_masuk="2026-11-02", jenis_kontrak="PKWTT", gaji=5000000, ptkp="TK/0")
    assert r.status_code == 422 and "sudah dipakai" in r.text and "Budi Dua" in r.text
    r = _form(client, "/karyawan/baru", nama="Budi Tiga", jabatan_id=jab, tgl_masuk="2026-11-02",
              jenis_kontrak="PKWT", gaji=5000000, ptkp="TK/0", onboarding="1")
    assert r.status_code == 422 and "tanggal akhir" in r.text


def test_tambah_karyawan_onboarding_dan_hak_akses(client):
    masuk(client, "lina")
    jab = db.satu("select jabatan_id from hrm.jabatan order by jabatan_id limit 1")["jabatan_id"]
    sales = db.satu("select jabatan_id from hrm.jabatan where nama_jabatan = 'Sales Executive'")["jabatan_id"]
    r = _form(client, "/karyawan/baru", nama="Citra Baru", jabatan_id=sales, tgl_masuk="2026-12-01",
              jenis_kontrak="PKWTT", gaji=6000000, ptkp="TK/0", onboarding="1")
    kid = r.headers["location"].rsplit("/", 1)[1]
    # staf sales langsung punya kode referral dan akun (tanpa email: username dari nama depan)
    assert db.satu("select kode from hrm.kode_referral where karyawan_id = %s", (kid,))["kode"] == "REF-" + kid.replace("-", "")
    assert db.satu("select username from hrm.pengguna where karyawan_id = %s", (kid,))["username"].startswith("citra")
    assert db.satu("select status_kerja from hrm.karyawan where karyawan_id = %s", (kid,))["status_kerja"] == "ONBOARDING"
    assert db.satu("select 1 from hrm.onboarding where karyawan_id = %s", (kid,))
    masuk(client, "rina")
    assert client.get("/karyawan/baru").status_code == 403


def test_data_master(client):
    masuk(client, "lina")
    for tab in ("departemen", "jabatan", "area"):
        assert client.get(f"/data-master?tab={tab}").status_code == 200
    _, pesan = kirim(client, "/data-master/departemen", nama="Riset", pusat_biaya="cc-910")
    d = db.satu("select * from hrm.departemen where nama_departemen = 'Riset'")
    assert d["kode_pusat_biaya"] == "CC-910" and d["kode"].startswith("DEP-") and "ditambahkan" in pesan
    assert "sudah dipakai" in kirim(client, "/data-master/departemen", nama="Riset 2", pusat_biaya="CC-910")[1]

    kirim(client, "/data-master/jabatan", departemen_id=d["departemen_id"], nama="Peneliti Jaringan",
          kelompok="KANTOR", tunjangan=750000)
    j = db.satu("select * from hrm.jabatan where nama_jabatan = 'Peneliti Jaringan'")
    assert j["kode"].startswith("POS-") and j["tunjangan_jabatan"] == 750000
    assert "sudah ada" in kirim(client, "/data-master/jabatan", departemen_id=d["departemen_id"],
                                 nama="peneliti jaringan", kelompok="KANTOR", tunjangan=0)[1]
    kirim(client, f"/data-master/jabatan/{j['jabatan_id']}/tunjangan", tunjangan=900000)
    assert db.satu("select tunjangan_jabatan from hrm.jabatan where jabatan_id = %s",
                   (j["jabatan_id"],))["tunjangan_jabatan"] == 900000

    kirim(client, "/data-master/area", kode="area-sby", nama="Area Layanan Surabaya", kota="Surabaya",
          jenis="AREA_LAYANAN", latitude=-7.2575, longitude=112.7521, radius=8000)
    assert db.satu("select kota from hrm.area_kerja where kode = 'AREA-SBY'")["kota"] == "Surabaya"
    assert "Koordinat" in kirim(client, "/data-master/area", kode="AREA-X", nama="Area X", kota="Kota X", jenis="KANTOR",
                                 latitude=120, longitude=0, radius=10)[1]

    masuk(client, "rina")
    assert client.get("/data-master").status_code == 403


def test_password_scrypt_lama_diganti_argon2_saat_masuk(client):
    import hashlib
    salt = bytes(range(16))
    h = hashlib.scrypt(PW.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    db.satu("update hrm.pengguna set password_hash = %s where username = 'hendra' returning 1",
            (f"scrypt${2 ** 14}$8$1${salt.hex()}${h.hex()}",))
    masuk(client, "hendra")
    assert db.satu("select password_hash from hrm.pengguna where username = 'hendra'")["password_hash"].startswith("$argon2")
    masuk(client, "hendra")
