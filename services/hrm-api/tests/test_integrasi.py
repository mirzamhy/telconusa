"""Uji alur integrasi HRM terhadap database yang baru diisi supabase/01-06.

Jalankan berurutan (tes saling bergantung):
    set TEST_DATABASE_URL=postgresql://...  lalu  py -m pytest -v
"""
import json
import os

import pytest
from fastapi.testclient import TestClient

from core import db
from core.keamanan import tanda_tangan
from main import create_app

SECRET = {"CRM": "rahasia-crm", "SCM": "rahasia-scm", "FINANCE": "rahasia-finance"}
HOOK = {"CRM": "hook-crm", "SCM": "hook-scm", "FINANCE": "hook-finance"}


@pytest.fixture(scope="module")
def app():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL belum diisi")
    cfg = {
        "DATABASE_URL": dsn, "DB_POOL_MAX": 1, "JWT_SECRET": "x" * 40, "JWT_MENIT": 60,
        "CLIENT_SECRET": SECRET, "WEBHOOK_SECRET": HOOK,
        "WEBHOOK_URL": {m: f"https://{m.lower()}.test/api/v1/events" for m in SECRET},
        "BASE_URL": {m: f"https://{m.lower()}.test" for m in SECRET},
        "SECRET_HRM_DI": {m: "s" for m in SECRET},
    }
    return create_app(cfg)


@pytest.fixture(scope="module")
def client(app):
    # Context manager menjalankan lifespan, jadi pool database dibuka dan ditutup di sini.
    with TestClient(app) as c:
        yield c


def token(client, modul):
    r = client.post("/api/v1/auth/token", json={"grant_type": "client_credentials",
                                                 "client_id": modul, "client_secret": SECRET[modul]})
    assert r.status_code == 200
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def test_health(client):
    assert client.get("/api/v1/health").json()["database"] == "ok"


def test_token_salah_ditolak(client):
    r = client.post("/api/v1/auth/token", json={"grant_type": "client_credentials",
                                                 "client_id": "SCM", "client_secret": "salah"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "INVALID_CLIENT"


def test_scope_dibatasi(client):
    r = client.get("/api/v1/payroll-runs/PAY-2026-11/summary", headers=token(client, "SCM"))
    assert r.status_code == 403


def test_detail_karyawan_tanpa_data_pribadi(client):
    r = client.get("/api/v1/employees/EMP-0042", headers=token(client, "CRM"))
    assert r.status_code == 200
    assert r.json()["position"]["work_group"] == "TEKNISI"
    teks = json.dumps(r.json())
    assert "gaji" not in teks and "rekening" not in teks and "nik" not in teks


def test_rantai_penyetuju_po(client):
    r = client.get("/api/v1/employees/EMP-0008/approvers?doc_type=PURCHASE_ORDER&amount=50000000",
                   headers=token(client, "SCM"))
    assert [a["position"] for a in r.json()["approvers"]] == ["Manajer SCM", "Manajer Keuangan"]


def test_pengaju_tidak_menyetujui_sendiri(client):
    # PO dari Manajer SCM sendiri: tahap 1 naik ke atasannya (Direktur Utama).
    r = client.get("/api/v1/employees/EMP-0006/approvers?doc_type=PURCHASE_ORDER&amount=5000000",
                   headers=token(client, "SCM"))
    assert [a["position"] for a in r.json()["approvers"]] == ["Direktur Utama"]


def test_teknisi_tersedia(client):
    r = client.get("/api/v1/employees/available?role=TEKNISI&area=AREA-JKT-SEL&date=2026-11-24&shift=SFT-PAGI",
                   headers=token(client, "CRM"))
    # Rina dan Yoga terjadwal shift pagi hari itu dan tidak cuti, jadi keduanya bisa ditugaskan.
    assert [x["employee_id"] for x in r.json()["data"]] == ["EMP-0042", "EMP-0045"]
    assert "certificates" not in r.json()["data"][0]


def test_ringkasan_belum_siap_sebelum_hr(client):
    r = client.get("/api/v1/payroll-runs/PAY-2026-11/summary", headers=token(client, "FINANCE"))
    assert r.status_code == 409


def test_ringkasan_setelah_hr_approve(client):
    with db.transaksi() as conn:
        conn.execute("insert into hrm.persetujuan_payroll (periode_payroll_id, tahap, penyetuju_id, keputusan) "
                     "select periode_payroll_id, 'HR', 'EMP-0002', 'DISETUJUI' from hrm.periode_payroll "
                     "where kode_periode = 'PAY-2026-11'")
    r = client.get("/api/v1/payroll-runs/PAY-2026-11/summary", headers=token(client, "FINANCE"))
    assert r.status_code == 200
    assert r.json()["totals"]["net_pay"] == 6432209
    assert r.json()["totals"]["total_cost"] == 7374515


def test_approval_finance_salah_orang(client):
    h = dict(token(client, "FINANCE"), **{"Idempotency-Key": "k-salah"})
    r = client.post("/api/v1/payroll-runs/PAY-2026-11/approval", headers=h,
                    json={"decision": "APPROVED", "approver_id": "EMP-0005"})
    assert r.status_code == 403


def test_approval_finance_idempoten(client):
    h = dict(token(client, "FINANCE"), **{"Idempotency-Key": "k-1"})
    body = {"decision": "APPROVED", "approver_id": "EMP-0004", "journal_ref": "JV-2026-11-0099"}
    r1 = client.post("/api/v1/payroll-runs/PAY-2026-11/approval", headers=h, json=body)
    r2 = client.post("/api/v1/payroll-runs/PAY-2026-11/approval", headers=h, json=body)
    assert r1.status_code == 200 and r1.json()["status"] == "FINANCE_APPROVED"
    assert r2.json() == r1.json()


def kirim_event(client, sumber, event):
    body = json.dumps(event).encode()
    return client.post("/api/v1/events", content=body,
                       headers={"Content-Type": "application/json", "X-Event-Source": sumber, "X-Signature": tanda_tangan(HOOK[sumber], body)})


def test_webhook_tanda_tangan_salah(client):
    r = client.post("/api/v1/events", json={"x": 1},
                    headers={"X-Event-Source": "FINANCE", "X-Signature": "sha256=palsu"})
    assert r.status_code == 401


def test_webhook_payroll_paid_dan_duplikat(client):
    event = {"event_id": "evt_fin_001", "event_type": "payroll.paid", "version": 1, "source": "finance",
             "correlation_id": "PAY-2026-11",
             "data": {"payroll_run_id": "PAY-2026-11", "payment_ref": "JE-000123",
                      "paid_at": "2026-11-28T09:00:00+07:00"}}
    r1 = kirim_event(client, "FINANCE", event)
    r2 = kirim_event(client, "FINANCE", event)
    assert r1.json()["status"] == "DIPROSES"
    assert r2.json()["status"] == "DUPLICATE"
    status = db.satu("select status_periode from hrm.periode_payroll where kode_periode = 'PAY-2026-11'")
    assert status["status_periode"] == "PAID"
    # tanpa rincian per karyawan: semua karyawan di periode tercatat dibayar dengan referensi jurnal Finance
    belum = db.satu("""select count(*) filter (where t.status_transfer is distinct from 'BERHASIL') as belum,
                              count(*) filter (where t.ref_pembayaran_finance = 'JE-000123') as ref
                         from hrm.payroll_karyawan pk join hrm.periode_payroll p using (periode_payroll_id)
                         left join hrm.hasil_transfer_gaji t using (payroll_karyawan_id)
                        where p.kode_periode = 'PAY-2026-11'""")
    assert belum["belum"] == 0 and belum["ref"] >= 1


def test_outbox_terkirim_dengan_hmac(app, client, monkeypatch):
    diterima = []

    class Resp:
        status_code = 200

    def palsu_post(url, data, headers, timeout):
        diterima.append((url, data, headers))
        return Resp()

    monkeypatch.setattr("modules.integrasi.outbox.requests.post", palsu_post)
    from modules.integrasi.outbox import kirim_batch
    n = kirim_batch(app.state.cfg, batas=100)
    assert n >= 9
    url, data, headers = next(d for d in diterima if json.loads(d[1])["event_type"] == "payroll.approved")
    assert url.startswith("https://finance.test")
    assert headers["X-Signature"] == tanda_tangan(HOOK["FINANCE"], data)
    # DEAD_LETTER tidak diambil worker lagi (data contoh punya satu, menunggu "Kirim ulang").
    sisa = db.satu("select count(*) as n from hrm.catatan_event "
                   "where arah='KELUAR' and status_proses not in ('TERKIRIM','DEAD_LETTER')")
    assert sisa["n"] == 0


def test_outbox_gagal_dijadwalkan_ulang(app, client, monkeypatch):
    with db.transaksi() as conn:
        conn.execute("update hrm.karyawan set status_kerja = 'RESIGNED', tgl_keluar = '2026-12-31' "
                     "where karyawan_id = 'EMP-0005'")

    def mati(*a, **k):
        import requests
        raise requests.ConnectionError()

    monkeypatch.setattr("modules.integrasi.outbox.requests.post", mati)
    from modules.integrasi.outbox import kirim_batch
    assert kirim_batch(app.state.cfg) == 0
    ev = db.satu("select * from hrm.catatan_event where jenis_event = 'employee.terminated'")
    assert ev["status_proses"] == "GAGAL" and ev["jumlah_percobaan"] == 1 and ev["coba_lagi_pada"]


def test_tarik_komisi_dan_pinjaman(app, client, monkeypatch):
    with db.transaksi() as conn:
        conn.execute("insert into hrm.periode_payroll (kode_periode, periode_mulai, periode_akhir, "
                     "tgl_bayar_rencana, dibuat_oleh_id) values ('PAY-2026-12','2026-11-21','2026-12-20',"
                     "'2026-12-28','EMP-0003')")
        conn.execute("insert into hrm.payroll_karyawan (periode_payroll_id, karyawan_id, departemen_id, "
                     "gaji_pokok_snapshot) select p.periode_payroll_id, 'EMP-0042', j.departemen_id, 5000000 "
                     "from hrm.periode_payroll p, hrm.karyawan k join hrm.jabatan j using (jabatan_id) "
                     "where p.kode_periode = 'PAY-2026-12' and k.karyawan_id = 'EMP-0042'")
    monkeypatch.setattr("modules.payroll.finance.ambil_komisi",
                        lambda app, p: [{"employee_id": "EMP-0042", "commission_id": "COM-000077", "amount": 40000}])
    monkeypatch.setattr("modules.payroll.finance.ambil_pinjaman",
                        lambda app, p: [{"employee_id": "EMP-0042", "loan_id": "LOAN-0012", "installment": 250000}])
    from modules.payroll.finance import tarik_komponen_finance
    hasil = tarik_komponen_finance(app.state.cfg, "PAY-2026-12")
    hasil2 = tarik_komponen_finance(app.state.cfg, "PAY-2026-12")
    assert hasil == hasil2 == {"komisi": 1, "pinjaman": 1, "karyawan_tidak_ada_di_periode": [],
                               "belum_disediakan": []}
    n = db.satu("select count(*) as n from hrm.detail_payroll where ref_sumber_external in ('COM-000077','LOAN-0012')")
    assert n["n"] == 2


def test_tarik_finance_endpoint_belum_ada_dihitung_nol(app, client, monkeypatch):
    # Finance monorepo belum punya /commissions dan /employee-loans: 404 tidak boleh menghentikan payroll.
    from core.errors import ApiError

    def belum_ada(app, p):
        raise ApiError(502, "PARTNER_ERROR", "FINANCE menolak: endpoint belum disediakan", {"partner_status": 404})

    # Periode sendiri, supaya komisi PAY-2026-12 yang dipakai test_modul tidak ikut terhapus.
    with db.transaksi() as conn:
        conn.execute("insert into hrm.periode_payroll (kode_periode, periode_mulai, periode_akhir, "
                     "tgl_bayar_rencana, dibuat_oleh_id) values ('PAY-2030-01','2029-12-21','2030-01-20',"
                     "'2030-01-28','EMP-0003')")
    monkeypatch.setattr("modules.payroll.finance.ambil_komisi", belum_ada)
    monkeypatch.setattr("modules.payroll.finance.ambil_pinjaman", belum_ada)
    from modules.payroll.finance import tarik_komponen_finance
    try:
        hasil = tarik_komponen_finance(app.state.cfg, "PAY-2030-01")
    finally:
        with db.transaksi() as conn:
            conn.execute("delete from hrm.periode_payroll where kode_periode = 'PAY-2030-01'")
    assert hasil["komisi"] == 0 and hasil["pinjaman"] == 0
    assert hasil["belum_disediakan"] == ["komisi", "pinjaman"]


def test_tarik_finance_galat_lain_tetap_dilaporkan(app, client, monkeypatch):
    from core.errors import ApiError

    def mati(app, p):
        raise ApiError(503, "PARTNER_UNAVAILABLE", "Tunnel FINANCE sedang mati")

    monkeypatch.setattr("modules.payroll.finance.ambil_komisi", mati)
    from modules.payroll.finance import tarik_komponen_finance
    with pytest.raises(ApiError):
        tarik_komponen_finance(app.state.cfg, "PAY-2026-12")


def test_worker_outbox_tetap_jalan_walau_gagal(monkeypatch):
    # Worker di dalam API harus terus berputar walaupun satu putaran error.
    import asyncio

    from main import jalankan_outbox
    panggilan = []

    def palsu(cfg):
        panggilan.append(1)
        if len(panggilan) == 1:
            raise RuntimeError("database sibuk")
        return 0

    monkeypatch.setattr("modules.integrasi.outbox.kirim_batch", palsu)

    async def jalan():
        tugas = asyncio.create_task(jalankan_outbox({"OUTBOX_JEDA_DETIK": 0.05}))
        await asyncio.sleep(0.3)
        tugas.cancel()

    asyncio.run(jalan())
    assert len(panggilan) >= 3
