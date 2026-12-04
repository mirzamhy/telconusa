import json
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("JWT_SECRET", "test-jwt-secret-crm-at-least-32-chars")
os.environ.setdefault("HMAC_WEBHOOK_SECRET", "test-hmac-secret-crm-at-least-32-chars")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

CRM_API_DIR = Path(__file__).resolve().parents[1]
SERVICES_DIR = CRM_API_DIR.parent
for p in (str(CRM_API_DIR), str(SERVICES_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from shared.auth import create_access_token, hash_password  # noqa: E402
from shared.events import build_envelope, sign_payload  # noqa: E402

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    CatalogProduct,
    CoverageArea,
    Customer,
    Order,
    OutboxEvent,
    Subscription,
    Ticket,
)


@pytest.fixture()
def crm_env(monkeypatch, tmp_path):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    async def fake_validate_referral(code: str, correlation_id: str):
        if code == "REF-EMP0017":
            return "EMP-0017"
        return None

    async def fake_fetch_kit(sku: str, correlation_id: str):
        return [
            {"item_sku": "ONT-01", "qty": 1, "unit": "UNIT"},
            {"item_sku": "CBL-FO", "qty": 50, "unit": "METER"},
        ]

    monkeypatch.setattr("app.main.UPLOAD_ROOT", tmp_path / "uploads")
    monkeypatch.setattr("app.main._validate_referral", fake_validate_referral)
    monkeypatch.setattr("app.main._fetch_package_kit", fake_fetch_kit)
    app.dependency_overrides[get_db] = override_get_db

    db = TestingSessionLocal()
    db.add(CoverageArea(city_code="BDG", city_name="Bandung", district="Coblong", postal_code="40132", is_covered=True))
    db.add(CatalogProduct(
        sku="HOME-50",
        name="TelcoHome Fiber 50 Mbps",
        business_line="HOME",
        unit_price=400000,
        billing_cycle="MONTHLY",
    ))
    db.add(CatalogProduct(
        sku="MOB-PRE-10",
        name="Paket Data 5G 10 GB",
        business_line="PREPAID",
        unit_price=50000,
        billing_cycle="ONE_TIME",
    ))
    db.add(Customer(
        id="cust-1",
        customer_code="CUS-000001",
        full_name="Andi Pratama",
        email="andi@example.com",
        whatsapp_number="6281234567890",
        password_hash=hash_password("secret123"),
    ))
    db.add(Customer(
        id="cust-2",
        customer_code="CUS-000002",
        full_name="Budi Santoso",
        email="budi@example.com",
        whatsapp_number="6281234567891",
        password_hash=hash_password("secret123"),
    ))
    db.commit()
    db.close()

    client = TestClient(app)
    yield client, TestingSessionLocal
    app.dependency_overrides.clear()


def _post_signed(client: TestClient, event_type: str, source: str, corr_id: str, data: dict):
    env = build_envelope(event_type, source, corr_id, data)
    raw = env.model_dump_json().encode("utf-8")
    sig = sign_payload(raw)
    return client.post("/internal/events", content=raw, headers={"X-TelcoNusa-Signature": sig})


def test_canonical_flow_and_security_guards(crm_env):
    client, SessionLocal = crm_env
    cust_token = create_access_token({"sub": "CUS-000001", "role": "CUSTOMER", "name": "Andi"})
    other_cust_token = create_access_token({"sub": "CUS-000002", "role": "CUSTOMER", "name": "Budi"})
    mgr_token = create_access_token({"sub": "EMP-0010", "role": "CRM_MANAGER", "name": "Manager"})
    tech_token = create_access_token({"sub": "EMP-0042", "role": "TECHNICIAN", "name": "Rina"})
    other_tech_token = create_access_token({"sub": "EMP-9999", "role": "TECHNICIAN", "name": "Other"})

    # 1. Create order for another recipient with referral
    r_ord = client.post(
        "/api/v1/orders",
        json={
            "recipient": {"name": "Ibu Siti", "whatsapp": "628111222333", "email": "siti@mail.com"},
            "install_address": {"address": "Jl. Dago No. 10", "city_code": "BDG", "postal_code": "40132"},
            "sku": "HOME-50",
            "referral_code": "REF-EMP0017",
        },
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert r_ord.status_code == 201
    ord_data = r_ord.json()
    order_no = ord_data["order_no"]
    sub_code = ord_data["subscription_code"]
    assert ord_data["status"] == "SUBMITTED"
    assert ord_data["subtotal"] == 550000

    # Verify outbox has invoice.requested + referral.used
    db = SessionLocal()
    outbox_types = [e.event_type for e in db.query(OutboxEvent).all()]
    assert "invoice.requested" in outbox_types
    assert "referral.used" in outbox_types
    db.close()

    # 2. Unsigned event must be rejected with 401
    env = build_envelope("invoice.issued", "finance", order_no, {"order_no": order_no})
    assert client.post("/internal/events", content=env.model_dump_json()).status_code == 401

    # 3. invoice.issued -> AWAITING_PAYMENT, invoice.paid -> PAID + auto ticket.created
    assert _post_signed(client, "invoice.issued", "finance", order_no, {"order_no": order_no}).status_code == 200
    assert _post_signed(client, "invoice.paid", "finance", order_no, {"order_no": order_no}).status_code == 200

    db = SessionLocal()
    order = db.query(Order).filter_by(order_no=order_no).first()
    ticket = db.query(Ticket).filter_by(order_id=order.id).first()
    assert order.status == "PAID"
    assert ticket is not None
    assert ticket.type == "INSTALLATION"
    assert ticket.status == "OPEN"
    t_code = ticket.ticket_code
    assert len(json.loads(ticket.required_items_json)) == 2
    db.close()

    # 4. SCM stock events update materials_status
    assert _post_signed(client, "stockrequest.ready", "scm", t_code, {
        "stock_request_no": "SR-2026-000001", "ticket_code": t_code, "status": "READY_TO_ISSUE",
    }).status_code == 200
    assert _post_signed(client, "stock.issued", "scm", t_code, {
        "stock_request_no": "SR-2026-000001", "ticket_code": t_code,
        "lines": [{"item_sku": "ONT-01", "qty": 1, "unit": "UNIT"}],
    }).status_code == 200

    # 5. Manager assigns technician
    r_assign = client.post(
        f"/api/v1/tickets/{t_code}/assign",
        json={"technician_employee_id": "EMP-0042"},
        headers={"Authorization": f"Bearer {mgr_token}"},
    )
    assert r_assign.status_code == 200
    assert r_assign.json()["status"] == "ASSIGNED"

    # 6. Wrong technician cannot start or resolve
    assert client.post(
        f"/api/v1/tickets/{t_code}/start",
        headers={"Authorization": f"Bearer {other_tech_token}"},
    ).status_code == 403

    # 7. Assigned technician starts ticket
    r_start = client.post(
        f"/api/v1/tickets/{t_code}/start",
        headers={"Authorization": f"Bearer {tech_token}"},
    )
    assert r_start.status_code == 200
    assert r_start.json()["status"] == "IN_PROGRESS"

    # 8. Resolve without photo must be rejected (409)
    site_payload = {
        "site_profile": {
            "latitude": -6.8842,
            "longitude": 107.6138,
            "ont_serial_number": "SN-ONT-2026-000010",
            "signal_dbm": -18.5,
            "speedtest_mbps": 53.2,
            "site_condition_notes": "Tiang ODP depan rumah, kabel rapi.",
        },
        "resolution_notes": "Terpasang dan teruji",
    }
    assert client.post(
        f"/api/v1/tickets/{t_code}/resolve",
        json=site_payload,
        headers={"Authorization": f"Bearer {tech_token}"},
    ).status_code == 409

    # 9. Upload photo + report items + resolve
    r_photo = client.post(
        f"/api/v1/tickets/{t_code}/photos",
        files={"file": ("bukti.jpg", b"fake-jpeg-bytes", "image/jpeg")},
        headers={"Authorization": f"Bearer {tech_token}"},
    )
    assert r_photo.status_code == 201
    assert r_photo.json()["photo_count"] == 1

    r_items = client.post(
        f"/api/v1/tickets/{t_code}/items-report",
        json={"lines": [{"item_sku": "ONT-01", "used": 1, "returned": 0}]},
        headers={"Authorization": f"Bearer {tech_token}"},
    )
    assert r_items.status_code == 200

    r_res = client.post(
        f"/api/v1/tickets/{t_code}/resolve",
        json=site_payload,
        headers={"Authorization": f"Bearer {tech_token}"},
    )
    assert r_res.status_code == 200
    assert r_res.json()["status"] == "RESOLVED"
    assert r_res.json()["subscription_status"] == "ACTIVE"

    # Late invoice.paid must NOT overwrite COMPLETED order
    assert _post_signed(client, "invoice.paid", "finance", order_no, {"order_no": order_no}).status_code == 200
    db = SessionLocal()
    assert db.query(Order).filter_by(order_no=order_no).first().status == "COMPLETED"
    assert db.query(Subscription).filter_by(subscription_code=sub_code).first().status == "ACTIVE"
    db.close()

    # 10. Rating: only owner, once
    assert client.post(
        f"/api/v1/tickets/{t_code}/rating",
        json={"rating_score": 5},
        headers={"Authorization": f"Bearer {other_cust_token}"},
    ).status_code == 403

    r_rate = client.post(
        f"/api/v1/tickets/{t_code}/rating",
        json={"rating_score": 5, "rating_comment": "Mantap"},
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert r_rate.status_code == 201

    assert client.post(
        f"/api/v1/tickets/{t_code}/rating",
        json={"rating_score": 4},
        headers={"Authorization": f"Bearer {cust_token}"},
    ).status_code == 409

    # 11. Site profile endpoint returns recorded data
    r_sp = client.get(
        f"/api/v1/subscriptions/{sub_code}/site-profile",
        headers={"Authorization": f"Bearer {tech_token}"},
    )
    assert r_sp.status_code == 200
    assert r_sp.json()["ont_serial_number"] == "SN-ONT-2026-000010"


def test_prepaid_order_does_not_create_ticket(crm_env):
    client, SessionLocal = crm_env
    cust_token = create_access_token({"sub": "CUS-000001", "role": "CUSTOMER", "name": "Andi"})

    r_ord = client.post(
        "/api/v1/orders",
        json={
            "recipient": {"name": "Andi", "whatsapp": "6281234567890"},
            "install_address": {"address": "Jl. Dago No. 10", "city_code": "BDG", "postal_code": "99999"},
            "sku": "MOB-PRE-10",
        },
        headers={"Authorization": f"Bearer {cust_token}"},
    )
    assert r_ord.status_code == 201
    order_no = r_ord.json()["order_no"]

    _post_signed(client, "invoice.issued", "finance", order_no, {"order_no": order_no})
    _post_signed(client, "invoice.paid", "finance", order_no, {"order_no": order_no})

    db = SessionLocal()
    order = db.query(Order).filter_by(order_no=order_no).first()
    assert order.status == "PAID"
    assert db.query(Ticket).filter_by(order_id=order.id).count() == 0
    db.close()
