"""Kontrak monorepo TelcoNusa (github.com/mirzamhy/telconusa): login, token layanan, referral,
event /internal/events, dan pengiriman event bertanda tangan X-TelcoNusa-Signature."""
import hashlib
import hmac
import json
import os
import time
from datetime import date

import jwt
import pytest
from fastapi.testclient import TestClient

from core import db
from main import create_app
from modules.akun import services as akun

JWT_BERSAMA = "j" * 40
HMAC_BERSAMA = "hmac-bersama-uji"
PW = "mitra-rahasia-123"


@pytest.fixture(scope="module")
def client():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL belum diisi")
    cfg = {"DATABASE_URL": dsn, "DB_POOL_MAX": 2, "JWT_SECRET": "b" * 40, "JWT_MENIT": 60,
           "CLIENT_SECRET": {"CRM": "rahasia-crm"}, "WEBHOOK_SECRET": {}, "WEBHOOK_URL": {}, "BASE_URL": {},
           "SECRET_HRM_DI": {}, "HARI_DEMO": "2026-11-24",
           "TELCONUSA_JWT_SECRET": JWT_BERSAMA, "TELCONUSA_HMAC_SECRET": HMAC_BERSAMA, "TELCONUSA_JWT_MENIT": 60}
    with TestClient(create_app(cfg)) as c:
        if not akun.karyawan_punya_akun("EMP-0006"):
            akun.buat_akun("EMP-0006", "agus", PW, ["KARYAWAN"])
        yield c


def token(klaim):
    now = int(time.time())
    return {"Authorization": "Bearer " + jwt.encode({**klaim, "iat": now, "exp": now + 300}, JWT_BERSAMA, "HS256")}


def layanan(modul="crm", scopes=("employees:read",)):
    return token({"sub": f"svc:{modul}", "role": "SERVICE", "scopes": list(scopes)})


def kirim(client, event, rahasia=HMAC_BERSAMA):
    body = json.dumps(event).encode()
    tt = hmac.new(rahasia.encode(), body, hashlib.sha256).hexdigest()
    return client.post("/internal/events", content=body,
                       headers={"Content-Type": "application/json", "X-TelcoNusa-Signature": tt})


def ev(jenis, data, eid):
    return {"event_id": eid, "event_type": jenis, "version": 1, "occurred_at": "2026-11-24T10:00:00+07:00",
            "source": "crm", "correlation_id": data.get("ticket_code", "X"), "data": data}


def test_login_dengan_email_kantor(client):
    r = client.post("/api/v1/auth/login", json={"email": "agus@telkonusa.test", "password": PW})
    assert r.status_code == 200, r.text
    u = r.json()["user"]
    assert u == {"code": "EMP-0006", "name": "Agus Setiawan", "email": "agus@telkonusa.test",
                 "role": "SCM_MANAGER", "department": "DEP-SCM", "city_code": "BDG"}
    klaim = jwt.decode(r.json()["access_token"], JWT_BERSAMA, algorithms=["HS256"])
    assert klaim["sub"] == "EMP-0006" and klaim["role"] == "SCM_MANAGER"
    me = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer " + r.json()["access_token"]})
    assert me.json()["user"]["code"] == "EMP-0006"


def test_login_salah_ditolak(client):
    r = client.post("/api/v1/auth/login", json={"email": "agus@telkonusa.test", "password": "salah-sekali"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_karyawan_tersedia_bentuk_kontrak(client):
    r = client.get("/api/v1/employees/available?role=TECHNICIAN", headers=layanan())
    assert r.status_code == 200, r.text
    rina = next(x for x in r.json() if x["employee_code"] == "EMP-0042")
    assert set(rina) == {"employee_code", "full_name", "city_code", "shift_name", "is_busy", "open_tickets", "kpi_score"}
    assert rina["city_code"] == "JKT" and rina["shift_name"] == "MORNING"


def test_teknisi_cuti_tidak_ditawarkan_ke_crm(client):
    # Teknisi aktif ditawarkan ke CRM, kecuali sedang cuti yang sudah disetujui.
    from integrasi_api import telconusa
    hari = date(2026, 11, 24)

    def kode():
        return {x["employee_code"] for x in telconusa.karyawan_tersedia("TECHNICIAN", None, hari)}
    assert {"EMP-0042", "EMP-0045"} <= kode()  # Yoga tanpa sertifikat pun ikut ditawarkan
    with db.transaksi() as conn:
        cuti = conn.execute("""insert into hrm.cuti (karyawan_id, jenis_cuti_id, tgl_mulai, tgl_akhir, durasi_hari, alasan,
                                                     status_pengajuan)
                               select 'EMP-0042', jenis_cuti_id, %s, %s, 1, 'uji', 'DISETUJUI'
                                 from hrm.jenis_cuti where kode = 'TAHUNAN' returning cuti_id""", (hari, hari)).fetchone()
    try:
        assert "EMP-0042" not in kode()
    finally:
        with db.transaksi() as conn:
            conn.execute("delete from hrm.cuti where cuti_id = %s", (cuti["cuti_id"],))
    assert "EMP-0042" in kode()


def test_detail_karyawan_bentuk_kontrak(client):
    r = client.get("/api/v1/employees/EMP-0042", headers=layanan())
    assert r.json()["role"] == "TECHNICIAN" and r.json()["department_code"] == "DEP-OPS"
    assert r.json()["cost_center_code"] == "CC-OPS"


def test_token_layanan_tanpa_scope_dan_token_user_ditolak(client):
    assert client.get("/api/v1/employees/EMP-0042", headers=layanan(scopes=())).status_code == 403
    user = token({"sub": "EMP-0006", "role": "SCM_MANAGER"})
    assert client.get("/api/v1/employees/EMP-0042", headers=user).status_code == 403


def test_kontrak_blueprint_tetap_jalan(client):
    t = client.post("/api/v1/auth/token", json={"grant_type": "client_credentials", "client_id": "CRM",
                                                 "client_secret": "rahasia-crm"}).json()["access_token"]
    r = client.get("/api/v1/employees/EMP-0042", headers={"Authorization": "Bearer " + t})
    assert r.json()["employee_id"] == "EMP-0042" and "employee_code" not in r.json()


def test_event_tanpa_tanda_tangan_ditolak(client):
    body = json.dumps(ev("ticket.assigned", {"ticket_code": "TKT-9"}, "evt_tn_tanpa"))
    r = client.post("/internal/events", content=body, headers={"Content-Type": "application/json"})
    assert r.status_code == 401
    assert kirim(client, ev("ticket.assigned", {}, "evt_tn_salah"), rahasia="bukan").status_code == 401


def test_tiket_membuat_teknisi_sibuk_lalu_bebas(client):
    data = {"ticket_code": "TKT-000901", "subscription_code": "SUB-000012", "technician_employee_id": "EMP-0042",
            "assigned_by": "EMP-0007", "city_code": "JKT", "assigned_at": "2026-11-24T10:00:00+07:00"}
    r = kirim(client, ev("ticket.assigned", data, "evt_tn_assign_1"))
    assert r.json() == {"status": "processed", "event_id": "evt_tn_assign_1"}
    assert kirim(client, ev("ticket.assigned", data, "evt_tn_assign_1")).json()["status"] == "duplicate_ignored"

    def rina():
        rows = client.get("/api/v1/employees/available?role=TECHNICIAN", headers=layanan()).json()
        return next(x for x in rows if x["employee_code"] == "EMP-0042")
    assert rina()["is_busy"] is True and rina()["open_tickets"] == 1

    kirim(client, ev("ticket.resolved", {"ticket_code": "TKT-000901", "type": "INSTALLATION",
                                         "technician_employee_id": "EMP-0042",
                                         "resolved_at": "2026-11-24T15:00:00+07:00", "photo_count": 2},
                     "evt_tn_resolve_1"))
    assert rina()["is_busy"] is False and rina()["open_tickets"] == 0


def test_rating_disimpan(client):
    r = kirim(client, ev("technician.rated", {"ticket_code": "TKT-000901", "technician_employee_id": "EMP-0042",
                                              "rating_score": 5, "rating_comment": "Rapi"}, "evt_tn_rate_1"))
    assert r.json()["status"] == "processed"
    assert db.satu("select skor from hrm.rating_teknisi where ticket_code = 'TKT-000901'")["skor"] == 5


def test_referral_cek_buat_dan_dipakai(client):
    r = client.get("/api/v1/referrals/REF-EMP0047")
    assert r.json() == {"code": "REF-EMP0047", "employee_code": "EMP-0047",
                        "employee_name": "Rizky Ananda", "is_active": True}
    assert client.get("/api/v1/referrals/TIDAK-ADA").status_code == 404

    hr = token({"sub": "EMP-0010", "role": "HR_STAFF"})
    assert client.post("/api/v1/referrals", json={"employee_code": "EMP-0047"}, headers=hr).status_code == 409
    assert client.post("/api/v1/referrals", json={"employee_code": "EMP-0042"}, headers=hr).status_code == 422
    bukan_hr = token({"sub": "EMP-0006", "role": "SCM_MANAGER"})
    assert client.post("/api/v1/referrals", json={"employee_code": "EMP-0047"}, headers=bukan_hr).status_code == 403

    data = {"referral_code": "REF-EMP0047", "order_no": "ORD-2026-000125", "subscription_code": "SUB-000012",
            "customer_code": "CUS-000456", "sku": "HOME-50", "sales_employee_id": "EMP-0047"}
    assert kirim(client, ev("referral.used", data, "evt_tn_ref_1")).json()["status"] == "processed"
    assert db.satu("select karyawan_id from hrm.pemakaian_referral where event_id = 'evt_tn_ref_1'")["karyawan_id"] == "EMP-0047"


def test_outbox_menandatangani_gaya_telconusa(monkeypatch):
    from modules.integrasi import outbox
    terkirim = []

    class Jawab:
        status_code = 200

    def palsu(url, data, timeout, headers):
        terkirim.append((url, data, headers))
        return Jawab()
    monkeypatch.setattr(outbox.requests, "post", palsu)
    cfg = {"WEBHOOK_URL": {"CRM": "http://crm:8001/internal/events"}, "WEBHOOK_SECRET": {},
           "TELCONUSA_HMAC_SECRET": HMAC_BERSAMA, "KONTRAK": {}}
    galat = outbox.kirim_satu({"payload": {"event_id": "evt_k"}, "modul_mitra": "CRM", "correlation_id": None,
                               "event_id": "evt_k"}, cfg)
    assert galat == []
    url, body, headers = terkirim[0]
    assert headers["X-TelcoNusa-Signature"] == hmac.new(HMAC_BERSAMA.encode(), body, hashlib.sha256).hexdigest()


def test_cors_login_dari_web_lain_tanpa_cookie(client):
    r = client.options("/api/v1/auth/login", headers={
        "Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type,ngrok-skip-browser-warning"})
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "*"
    assert "access-control-allow-credentials" not in r.headers


def test_cors_menerima_web_tim_lain_lewat_ngrok():
    """CORS_ORIGINS berisi localhost saja, tapi web tim lain yang dibuka lewat ngrok tetap boleh login."""
    cfg = {"DATABASE_URL": "postgresql://x/y", "DB_POOL_MAX": 1, "JWT_SECRET": "z" * 40, "JWT_MENIT": 60,
           "CLIENT_SECRET": {}, "WEBHOOK_SECRET": {}, "WEBHOOK_URL": {}, "BASE_URL": {}, "SECRET_HRM_DI": {},
           "CORS_ORIGINS": ["http://localhost:3001"]}
    from main import create_app
    from fastapi.testclient import TestClient
    c = TestClient(create_app(cfg))
    def preflight(origin):
        return c.options("/api/v1/auth/login", headers={
            "Origin": origin, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,ngrok-skip-browser-warning"})
    for origin in ("http://localhost:3001", "https://tim-crm.ngrok-free.dev", "https://abc-12.ngrok-free.app"):
        r = preflight(origin)
        assert r.status_code == 200 and r.headers["access-control-allow-origin"] == origin, origin
    for origin in ("https://jahat.example.com", "http://tim-crm.ngrok-free.dev", "https://x.ngrok-free.dev.jahat.com"):
        assert preflight(origin).status_code == 400, origin
