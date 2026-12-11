"""Jembatan event lama CRM (workorder.*, kit.reconciled) ke tabel tugas teknisi HRM.

Diuji lewat webhook nyata supaya penamaan dan payload yang dikirim CRM hari ini ikut terbukti.
"""
import hashlib
import hmac
import json
import os
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from core import db
from main import create_app

JWT_BERSAMA = "j" * 40
HMAC_BERSAMA = "hmac-bersama-uji"


@pytest.fixture(scope="module")
def client():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL belum diisi")
    cfg = {"DATABASE_URL": dsn, "DB_POOL_MAX": 2, "JWT_SECRET": "b" * 40, "JWT_MENIT": 60,
           "CLIENT_SECRET": {}, "WEBHOOK_SECRET": {}, "WEBHOOK_URL": {}, "BASE_URL": {},
           "SECRET_HRM_DI": {}, "HARI_DEMO": "2026-11-24",
           "TELCONUSA_JWT_SECRET": JWT_BERSAMA, "TELCONUSA_HMAC_SECRET": HMAC_BERSAMA, "TELCONUSA_JWT_MENIT": 60}
    with TestClient(create_app(cfg)) as c:
        yield c


def layanan(modul="crm", scopes=("employees:read", "employees:available")):
    now = int(time.time())
    token = jwt.encode({"sub": f"svc:{modul}", "role": "SERVICE", "scopes": list(scopes),
                        "iat": now, "exp": now + 300}, JWT_BERSAMA, "HS256")
    return {"Authorization": "Bearer " + token}


def kirim(client, jenis, data, eid):
    body = json.dumps({"event_id": eid, "event_type": jenis, "version": 1,
                       "occurred_at": "2026-11-24T10:00:00+07:00", "source": "crm",
                       "correlation_id": data.get("work_order_code", "X"), "data": data}).encode()
    tanda = hmac.new(HMAC_BERSAMA.encode(), body, hashlib.sha256).hexdigest()
    return client.post("/internal/events", content=body,
                       headers={"Content-Type": "application/json", "X-TelcoNusa-Signature": tanda})


def tersedia(client):
    r = client.get("/api/v1/employees/available?role=TECHNICIAN", headers=layanan())
    assert r.status_code == 200, r.text
    return {row["employee_code"]: row for row in r.json()}


def test_workorder_assigned_menandai_teknisi_sibuk(client):
    r = kirim(client, "workorder.assigned",
              {"work_order_code": "WO-LEGACY-1", "technician_employee_id": "EMP-0043"}, "evt_legacy_1")
    assert r.status_code == 200 and r.json()["status"] == "processed", r.text
    assert tersedia(client)["EMP-0043"]["is_busy"] is True


def test_kit_reconciled_membebaskan_teknisi(client):
    r = kirim(client, "kit.reconciled",
              {"work_order_code": "WO-LEGACY-1", "ont_serial_number": "SN-1", "cable_used_meters": 25},
              "evt_legacy_2")
    assert r.status_code == 200 and r.json()["status"] == "processed", r.text
    assert tersedia(client)["EMP-0043"]["is_busy"] is False


def test_kit_reconciled_tanpa_penugasan_diabaikan(client):
    r = kirim(client, "kit.reconciled", {"work_order_code": "WO-TANPA-TUGAS"}, "evt_legacy_3")
    assert r.status_code == 200 and r.json()["status"] == "ignored", r.text


def test_rating_lama_tanpa_ticket_code_disimpan(client):
    r = kirim(client, "technician.rated",
              {"work_order_code": "WO-LEGACY-2", "technician_employee_id": "EMP-0042",
               "rating_score": 4, "rating_comment": "rapi"}, "evt_legacy_4")
    assert r.status_code == 200 and r.json()["status"] == "processed", r.text
    row = db.satu("select skor, komentar from hrm.rating_teknisi where ticket_code = %s", ("WO-LEGACY-2",))
    assert row == {"skor": 4, "komentar": "rapi"}


def test_rating_dengan_work_order_masuk_ke_tiket_pasangannya(client):
    """Urutan nyata dari CRM: WO tanpa tiket, WO dipasangkan ke tiket, tiket selesai, rating hanya membawa WO."""
    kirim(client, "workorder.assigned", {"work_order_code": "WO-PAS-1", "technician_employee_id": "EMP-0042"},
          "evt_pas_1")
    kirim(client, "technician.rated", {"work_order_code": "WO-PAS-1", "technician_employee_id": "EMP-0045",
                                       "rating_score": 3}, "evt_pas_2")
    kirim(client, "workorder.assigned", {"ticket_code": "TKT-PAS-1", "work_order_code": "WO-PAS-1",
                                         "technician_employee_id": "EMP-0045"}, "evt_pas_3")
    kirim(client, "ticket.assigned", {"ticket_code": "TKT-PAS-1", "technician_employee_id": "EMP-0045",
                                      "assigned_by": "EMP-0007", "city_code": "BDG"}, "evt_pas_4")
    kirim(client, "ticket.resolved", {"ticket_code": "TKT-PAS-1", "technician_employee_id": "EMP-0045",
                                      "type": "INSTALLATION"}, "evt_pas_5")
    r = kirim(client, "technician.rated", {"work_order_code": "WO-PAS-1", "technician_employee_id": "EMP-0045",
                                           "rating_score": 5, "rating_comment": "mantap"}, "evt_pas_6")
    assert r.status_code == 200 and r.json()["status"] == "processed", r.text

    tiket = db.semua("select ticket_code, work_order_code, karyawan_id, status, ditugaskan_oleh "
                     "from hrm.tugas_tiket where ticket_code in ('WO-PAS-1', 'TKT-PAS-1')")
    assert tiket == [{"ticket_code": "TKT-PAS-1", "work_order_code": "WO-PAS-1", "karyawan_id": "EMP-0045",
                      "status": "SELESAI", "ditugaskan_oleh": "EMP-0007"}]
    rating = db.semua("select ticket_code, skor, komentar from hrm.rating_teknisi "
                      "where ticket_code in ('WO-PAS-1', 'TKT-PAS-1')")
    assert rating == [{"ticket_code": "TKT-PAS-1", "skor": 5, "komentar": "mantap"}]
