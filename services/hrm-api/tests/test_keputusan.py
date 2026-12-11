"""Tes Menunggu saya (Manajer HR): cuti tahap 2 dan persetujuan payroll tahap HR. Jalankan lewat scripts/uji_lokal.py."""
import os
import re
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from core import db
from main import create_app
from modules.akun import services as akun
from modules.persetujuan import services as persetujuan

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
        yield c


def masuk(c, username):
    c.cookies.clear()
    token = re.search(r'name="csrf" value="([^"]+)"', c.get("/masuk").text).group(1)
    assert c.post("/masuk", data={"username": username, "password": PW, "csrf": token, "lanjut": "/"},
                  follow_redirects=False).status_code == 303


def putus(c, jenis, nomor, keputusan, catatan=""):
    token = re.search(r'name="csrf" value="([^"]+)"', c.get("/").text).group(1)
    r = c.post(f"/keputusan/{jenis}/{nomor}", follow_redirects=False,
               data={"keputusan": keputusan, "catatan": catatan, "csrf": token})
    assert r.status_code == 303 and r.headers["location"] == "/keputusan"
    return unquote(r.cookies.get("hrm_flash") or "")


def cuti(karyawan_id, mulai):
    return db.satu("select * from hrm.cuti where karyawan_id = %s and tgl_mulai = %s", (karyawan_id, mulai))


def terpakai(karyawan_id):
    return db.satu("""select sc.terpakai_hari from hrm.saldo_cuti sc join hrm.jenis_cuti jc using (jenis_cuti_id)
                       where sc.karyawan_id = %s and jc.kode = 'TAHUNAN' and sc.tahun = 2026""", (karyawan_id,))["terpakai_hari"]


def status_periode(pid):
    return db.satu("select status_periode from hrm.periode_payroll where periode_payroll_id = %s", (pid,))["status_periode"]


def buat_periode(kode, mulai, akhir, penghitung="EMP-0003", ringkasan=True):
    with db.transaksi() as conn:
        pid = conn.execute("""insert into hrm.periode_payroll (kode_periode, periode_mulai, periode_akhir, tgl_bayar_rencana, dibuat_oleh_id)
                              values (%s, %s, %s, %s, 'EMP-0003') returning periode_payroll_id""",
                           (kode, mulai, akhir, akhir)).fetchone()["periode_payroll_id"]
        conn.execute("""insert into hrm.payroll_karyawan (periode_payroll_id, karyawan_id, departemen_id, gaji_pokok_snapshot,
                                                          total_pendapatan, total_potongan, total_beban_perusahaan, gaji_bersih,
                                                          status_perhitungan)
                        select %s, k.karyawan_id, j.departemen_id, k.gaji_pokok, 6000000, 300000, 600000, 5700000, 'CALCULATED'
                          from hrm.karyawan k join hrm.jabatan j using (jabatan_id) where k.karyawan_id = 'EMP-0042'""", (pid,))
        conn.execute("update hrm.periode_payroll set status_periode = 'CALCULATED', dihitung_oleh_id = %s where periode_payroll_id = %s",
                     (penghitung, pid))
        if ringkasan:
            conn.execute("select hrm.fn_susun_ringkasan_biaya(%s)", (pid,))
    return pid


def test_halaman_menunggu_saya(client):
    masuk(client, "sari")
    html = client.get("/keputusan").text
    assert "Cuti tahap 2" in html and "Fajar Nugroho" in html


def test_cuti_tahap2_disetujui_potong_saldo(client):
    c = cuti("EMP-0005", "2026-12-14")
    sebelum = terpakai("EMP-0005")
    masuk(client, "sari")
    assert "disetujui" in putus(client, "cuti", c["cuti_id"], "setuju")
    assert cuti("EMP-0005", "2026-12-14")["status_pengajuan"] == "DISETUJUI"
    assert terpakai("EMP-0005") == sebelum + 5
    t2 = db.satu("select * from hrm.persetujuan_cuti where cuti_id = %s and urutan_tahap = 2", (c["cuti_id"],))
    assert t2["keputusan"] == "DISETUJUI" and t2["waktu_keputusan"]
    assert "sudah diputuskan" in putus(client, "cuti", c["cuti_id"], "setuju")
    assert terpakai("EMP-0005") == sebelum + 5


def test_cuti_tahap2_tolak_wajib_alasan(client):
    db.satu("""insert into hrm.cuti (karyawan_id, jenis_cuti_id, tgl_mulai, tgl_akhir, durasi_hari, alasan)
               select 'EMP-0043', jenis_cuti_id, '2026-12-14', '2026-12-17', 4, 'uji' from hrm.jenis_cuti where kode = 'TAHUNAN'
               returning cuti_id""")
    nomor = cuti("EMP-0043", "2026-12-14")["cuti_id"]
    persetujuan.putuskan_cuti("EMP-0007", nomor, True)  # tahap 1 oleh Teguh
    masuk(client, "sari")
    assert "alasan" in putus(client, "cuti", nomor, "tolak", " ")
    assert cuti("EMP-0043", "2026-12-14")["status_pengajuan"] == "DISETUJUI_TAHAP_1"
    putus(client, "cuti", nomor, "tolak", "Tim teknisi Jaksel kurang orang minggu itu")
    assert cuti("EMP-0043", "2026-12-14")["status_pengajuan"] == "DITOLAK"
    assert db.satu("select keputusan from hrm.persetujuan_cuti where cuti_id = %s and urutan_tahap = 2",
                   (nomor,))["keputusan"] == "DITOLAK"


def test_payroll_disetujui_dan_kabar_ke_finance(client):
    pid = buat_periode("PAY-2027-01", "2026-12-21", "2027-01-20")
    masuk(client, "sari")
    assert "dikirim ke Finance" in putus(client, "payroll", pid, "setuju")
    assert status_periode(pid) == "HR_APPROVED"
    ev = db.satu("""select * from hrm.catatan_event where jenis_event = 'payroll.approved' and referensi_id = 'PAY-2027-01'""")
    assert ev and ev["arah"] == "KELUAR" and ev["modul_mitra"] == "FINANCE"
    assert "sudah diputuskan" in putus(client, "payroll", pid, "setuju")


def test_payroll_dikembalikan_ke_draf(client):
    pid = buat_periode("PAY-2027-02", "2027-01-21", "2027-02-20")
    masuk(client, "sari")
    assert "perlu diperbaiki" in putus(client, "payroll", pid, "tolak", "")
    assert status_periode(pid) == "CALCULATED"
    putus(client, "payroll", pid, "tolak", "Lembur Rina belum termasuk")
    assert status_periode(pid) == "DRAFT"
    assert db.satu("select keputusan, catatan from hrm.persetujuan_payroll where periode_payroll_id = %s",
                   (pid,))["keputusan"] == "DITOLAK"


def test_penghitung_tidak_boleh_menyetujui(client):
    pid = buat_periode("PAY-2027-03", "2027-02-21", "2027-03-20", penghitung="EMP-0002")
    masuk(client, "sari")
    assert "Manajer HR lain" in putus(client, "payroll", pid, "setuju")
    assert status_periode(pid) == "CALCULATED"


def test_tanpa_ringkasan_pusat_biaya_ditahan(client):
    pid = buat_periode("PAY-2027-04", "2027-03-21", "2027-04-20", ringkasan=False)
    masuk(client, "sari")
    assert "pusat biaya" in putus(client, "payroll", pid, "setuju")
    assert status_periode(pid) == "CALCULATED"


def test_peran_lain_tidak_bisa_membuka(client):
    masuk(client, "teguh")
    assert client.get("/keputusan", follow_redirects=False).status_code == 403
