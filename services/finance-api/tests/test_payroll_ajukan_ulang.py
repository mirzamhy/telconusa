"""Payroll yang ditolak Finance bisa dihitung ulang HRM lalu diajukan lagi."""
import app.main as finance


class _Jawaban:
    status_code = 200
    headers = {"content-type": "application/json"}

    def json(self):
        return {"status": "ok"}


class _KlienHRM:
    """Pengganti httpx.AsyncClient: mencatat panggilan ke HRM tanpa jaringan."""
    panggilan: list[dict] = []

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, url, json=None, headers=None):
        _KlienHRM.panggilan.append({"url": url, "json": json, "headers": headers})
        return _Jawaban()


async def _tanpa_publish(*args, **kwargs):
    return None


def _kirim_approved(client, event_id, gross=1_000_000):
    event = {
        "event_id": event_id,
        "event_type": "payroll.approved",
        "data": {"payroll_period": "2026-11", "total_gross": gross, "total_bpjs_company": 100_000,
                 "total_pph21": 50_000, "total_net": 800_000},
    }
    r = client.post("/internal/events", json=event)
    assert r.status_code == 200, r.text


def _menunggu(client, headers):
    r = client.get("/api/v1/payroll-runs/pending", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_payroll_ditolak_bisa_diajukan_ulang(client, finance_manager, monkeypatch):
    monkeypatch.setattr(finance.httpx, "AsyncClient", _KlienHRM)
    monkeypatch.setattr(finance, "publish_event", _tanpa_publish)
    _KlienHRM.panggilan = []

    _kirim_approved(client, "evt_putaran_1")
    pertama = _menunggu(client, finance_manager)
    assert [p["payroll_run_id"] for p in pertama] == ["PAY-2026-11"]

    r = client.post("/api/v1/payroll-runs/PAY-2026-11/decision", headers=finance_manager,
                    json={"action": "reject", "note": "Lembur belum diperiksa"})
    assert r.status_code == 200, r.text
    assert _menunggu(client, finance_manager) == []

    # HRM menghitung ulang dan Manajer HR menyetujui lagi: muncul lagi dengan jurnal baru.
    _kirim_approved(client, "evt_putaran_2", gross=1_100_000)
    kedua = _menunggu(client, finance_manager)
    assert [p["payroll_run_id"] for p in kedua] == ["PAY-2026-11"]
    assert kedua[0]["journal_no"] != pertama[0]["journal_no"]
    assert kedua[0]["gross"] == 1_100_000

    r = client.post("/api/v1/payroll-runs/PAY-2026-11/decision", headers=finance_manager,
                    json={"action": "approve"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "PAID"
    assert _menunggu(client, finance_manager) == []

    # Setiap putaran memakai Idempotency-Key sendiri, jadi HRM tidak membalas dengan jawaban lama.
    kunci = [p["headers"]["Idempotency-Key"] for p in _KlienHRM.panggilan]
    assert len(kunci) == 2 and len(set(kunci)) == 2
    assert _KlienHRM.panggilan[1]["json"]["journal_ref"] == kedua[0]["journal_no"]

    r = client.post("/api/v1/payroll-runs/PAY-2026-11/decision", headers=finance_manager,
                    json={"action": "approve"})
    assert r.status_code == 409


def test_event_approved_ganda_tidak_membuat_jurnal_dobel(client, finance_manager):
    _kirim_approved(client, "evt_a")
    _kirim_approved(client, "evt_b")
    menunggu = _menunggu(client, finance_manager)
    assert len(menunggu) == 1 and menunggu[0]["gross"] == 1_000_000
