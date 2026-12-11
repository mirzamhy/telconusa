"""Tes modul Persetujuan (tahap 1 atasan) terhadap database uji (supabase/01-06). Jalankan lewat scripts/uji_lokal.py."""
import os
import re
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from core import db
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
        yield c


def masuk(c, username):
    c.cookies.clear()
    token = re.search(r'name="csrf" value="([^"]+)"', c.get("/masuk").text).group(1)
    assert c.post("/masuk", data={"username": username, "password": PW, "csrf": token, "lanjut": "/"},
                  follow_redirects=False).status_code == 303


def putus(c, jenis, nomor, keputusan, catatan="", kembali="/persetujuan"):
    token = re.search(r'name="csrf" value="([^"]+)"', c.get("/").text).group(1)
    return c.post(f"/persetujuan/{jenis}/{nomor}", follow_redirects=False,
                  data={"keputusan": keputusan, "catatan": catatan, "kembali": kembali, "csrf": token})


def pesan(r):
    return unquote(r.cookies.get("hrm_flash") or "")


def cuti(karyawan_id, mulai):
    return db.satu("select * from hrm.cuti where karyawan_id = %s and tgl_mulai = %s", (karyawan_id, mulai))


def ajukan_cuti(karyawan_id, mulai, akhir, hari, jenis="TAHUNAN"):
    db.satu("""insert into hrm.cuti (karyawan_id, jenis_cuti_id, tgl_mulai, tgl_akhir, durasi_hari, alasan)
               select %s, jenis_cuti_id, %s, %s, %s, 'uji' from hrm.jenis_cuti where kode = %s
               returning cuti_id""", (karyawan_id, mulai, akhir, hari, jenis))
    return cuti(karyawan_id, mulai)["cuti_id"]


def terpakai(karyawan_id):
    return db.satu("""select sc.terpakai_hari from hrm.saldo_cuti sc join hrm.jenis_cuti jc using (jenis_cuti_id)
                       where sc.karyawan_id = %s and jc.kode = 'TAHUNAN' and sc.tahun = 2026""", (karyawan_id,))["terpakai_hari"]


def test_antrean_hanya_tim_sendiri(client):
    masuk(client, "teguh")
    html = client.get("/persetujuan").text
    for nama in ("Rina Marlina", "Nadia Rahmawati", "Yoga Prasetyo"):
        assert nama in html
    assert "Fajar Nugroho" not in html  # bawahan Maya, bukan Teguh


def test_cuti_pendek_langsung_disetujui_dan_potong_saldo(client):
    masuk(client, "teguh")
    c = cuti("EMP-0042", "2026-12-21")
    sebelum = terpakai("EMP-0042")
    r = putus(client, "cuti", c["cuti_id"], "setuju")
    assert r.status_code == 303 and r.headers["location"] == "/persetujuan"
    assert cuti("EMP-0042", "2026-12-21")["status_pengajuan"] == "DISETUJUI"
    assert terpakai("EMP-0042") == sebelum + 2
    t = db.satu("select * from hrm.persetujuan_cuti where cuti_id = %s and urutan_tahap = 1", (c["cuti_id"],))
    assert t["penyetuju_id"] == "EMP-0007" and t["keputusan"] == "DISETUJUI"
    ev = db.satu("""select * from hrm.catatan_event where jenis_event = 'leave.approved' and referensi_id = %s""",
                 (str(c["cuti_id"]),))
    assert ev["modul_mitra"] == "CRM" and ev["payload"]["data"]["employee_id"] == "EMP-0042"
    assert ev["payload"]["data"]["start_date"] == "2026-12-21"


def test_tidak_bisa_diputuskan_dua_kali(client):
    masuk(client, "teguh")
    c = cuti("EMP-0042", "2026-12-21")
    sebelum = terpakai("EMP-0042")
    r = putus(client, "cuti", c["cuti_id"], "tolak", "salah klik")
    assert "sudah diputuskan" in pesan(r)
    assert cuti("EMP-0042", "2026-12-21")["status_pengajuan"] == "DISETUJUI"
    assert terpakai("EMP-0042") == sebelum


def test_tolak_wajib_alasan(client):
    masuk(client, "teguh")
    nomor = cuti("EMP-0046", "2026-11-27")["cuti_id"]
    r = putus(client, "cuti", nomor, "tolak", "   ")
    assert "alasan" in pesan(r)
    assert cuti("EMP-0046", "2026-11-27")["status_pengajuan"] == "DIAJUKAN"
    putus(client, "cuti", nomor, "tolak", "Jumat sudah ada dua agen yang libur")
    assert cuti("EMP-0046", "2026-11-27")["status_pengajuan"] == "DITOLAK"
    t = db.satu("select * from hrm.persetujuan_cuti where cuti_id = %s", (nomor,))
    assert t["keputusan"] == "DITOLAK" and "dua agen" in t["catatan"]


def test_lembur_disetujui(client):
    masuk(client, "teguh")
    nomor = db.satu("select lembur_id from hrm.lembur where karyawan_id = 'EMP-0045' and tanggal = '2026-11-23'")["lembur_id"]
    r = putus(client, "lembur", nomor, "setuju", kembali="/")
    assert r.headers["location"] == "/"
    assert db.satu("select status_pengajuan from hrm.lembur where lembur_id = %s", (nomor,))["status_pengajuan"] == "DISETUJUI"
    assert db.satu("select keputusan from hrm.persetujuan_lembur where lembur_id = %s", (nomor,))["keputusan"] == "DISETUJUI"


def test_cuti_panjang_lanjut_ke_manajer_hr(client):
    nomor = ajukan_cuti("EMP-0043", "2026-12-07", "2026-12-11", 5)
    sebelum = terpakai("EMP-0043")
    masuk(client, "teguh")
    r = putus(client, "cuti", nomor, "setuju")
    assert "tahap 1" in pesan(r)
    assert cuti("EMP-0043", "2026-12-07")["status_pengajuan"] == "DISETUJUI_TAHAP_1"
    t2 = db.satu("select * from hrm.persetujuan_cuti where cuti_id = %s and urutan_tahap = 2", (nomor,))
    assert t2["penyetuju_id"] == "EMP-0002" and t2["keputusan"] == "MENUNGGU" and t2["batas_waktu"]
    assert terpakai("EMP-0043") == sebelum  # saldo baru dipotong setelah tahap 2


def test_saldo_kurang_tidak_bisa_disetujui(client):
    nomor = ajukan_cuti("EMP-0044", "2026-12-14", "2026-12-22", 7)  # sisa Putri 6 hari
    masuk(client, "teguh")
    r = putus(client, "cuti", nomor, "setuju")
    assert "tinggal 6 hari" in pesan(r)
    assert cuti("EMP-0044", "2026-12-14")["status_pengajuan"] == "DIAJUKAN"


def test_bukan_penyetuju_ditolak(client):
    nomor = ajukan_cuti("EMP-0008", "2026-12-01", "2026-12-01", 1)  # Dewi, atasannya Agus
    masuk(client, "teguh")
    r = putus(client, "cuti", nomor, "setuju")
    assert "bukan penyetuju" in pesan(r)
    assert cuti("EMP-0008", "2026-12-01")["status_pengajuan"] == "DIAJUKAN"


def test_peran_lain_tidak_bisa_membuka(client):
    masuk(client, "lina")
    assert client.get("/persetujuan", follow_redirects=False).status_code == 403
    token = re.search(r'name="csrf" value="([^"]+)"', client.get("/").text).group(1)
    r = client.post("/persetujuan/cuti/1", data={"keputusan": "setuju", "csrf": token}, follow_redirects=False)
    assert r.status_code == 403


def test_kembali_hanya_ke_alamat_sendiri(client):
    nomor = ajukan_cuti("EMP-0043", "2026-12-28", "2026-12-28", 1)
    masuk(client, "teguh")
    r = putus(client, "cuti", nomor, "setuju", kembali="https://contoh.test/")
    assert r.headers["location"] == "/persetujuan"
