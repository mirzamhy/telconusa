"""SCM-D-06: API audit log."""
import json
from datetime import datetime

import httpx
import pytest

from app.core import ledger
from app.core.models import AuditLog
from app.core.ports import ports
from app.procurement import finance_client
from app.stock.models import StockRequest


def _ticket(ticket_code: str) -> dict:
    # Hanya barang non-serial agar alur tidak memerlukan AssetPort (Slice C).
    return {
        "ticket_code": ticket_code,
        "type": "INSTALLATION",
        "order_no": "ORD-2026-000125",
        "subscription_code": "SUB-000012",
        "customer_code": "CUS-000456",
        "install_address": {"address_code": "ADR-000010", "address": "Jl. Dago No. 12", "city_code": "BDG", "postal_code": "40135"},
        "recipient": {"name": "Andi", "whatsapp": "6281234567890", "email": "andi@gmail.com"},
        "required_items": [{"item_sku": "CBL-FO", "qty": 50, "unit": "METER"}],
    }


@pytest.fixture
def ready_request(client, signed_event, seeded_db):
    raw, headers, _ = signed_event("ticket.created", _ticket("TKT-000321"), "TKT-000321")
    assert client.post("/internal/events", content=raw, headers=headers).status_code == 200
    seeded_db.expire_all()
    request = seeded_db.query(StockRequest).filter_by(ticket_code="TKT-000321").one()
    assert request.status == "READY_TO_ISSUE"
    return request.stock_request_no


def _logs(client, auth, query: str = "", role: str = "SCM_MANAGER"):
    response = client.get(f"/api/v1/audit-logs{query}", headers=auth(role))
    assert response.status_code == 200, response.text
    return response


def test_cancel_appears_with_actor_and_correlation_id(client, auth, ready_request):
    headers = {**auth("WAREHOUSE_STAFF", sub="EMP-0077"), "X-Correlation-Id": "TKT-000321"}
    response = client.post(f"/api/v1/stock-requests/{ready_request}/cancel", json={"reason": "Pelanggan batal"}, headers=headers)
    assert response.status_code == 200, response.text

    rows = _logs(client, auth, f"?entity=StockRequest&entity_id={ready_request}").json()
    cancel = [row for row in rows if row["action"] == "stock_request.cancel"]
    assert len(cancel) == 1
    assert cancel[0]["actor"] == "EMP-0077"
    assert cancel[0]["role"] == "WAREHOUSE_STAFF"
    assert cancel[0]["correlation_id"] == "TKT-000321"
    assert cancel[0]["detail"] == {"reason": "Pelanggan batal"}
    assert cancel[0]["at"].endswith("+07:00")


@pytest.fixture
def finance_approves(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        return httpx.Response(
            200, json={"cost_center_code": body["cost_center_code"], "requested": body["amount"], "remaining": 215_000_000, "approved": True}
        )

    monkeypatch.setattr(finance_client, "transport", httpx.MockTransport(handler))


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_po_decision_appears_with_actor_and_correlation_id(client, auth, seeded_db, finance_approves, decision):
    created = client.post(
        "/api/v1/purchase-orders", json={"vendor_code": "VEN-0001", "item_sku": "ONT-01", "qty": 2},
        headers=auth("PROCUREMENT_STAFF", sub="EMP-0021"),
    )
    assert created.status_code == 201, created.text
    po_no = created.json()["po_no"]

    response = client.post(
        f"/api/v1/purchase-orders/{po_no}/{decision}", json={"comment": "Cek vendor"}, headers=auth("FINANCE_MANAGER", sub="EMP-0030")
    )
    assert response.status_code == 200, response.text

    rows = _logs(client, auth, f"?entity=PurchaseOrder&entity_id={po_no}").json()
    decided = [row for row in rows if row["action"] == f"purchase_order.{decision}"]
    assert len(decided) == 1
    assert (decided[0]["actor"], decided[0]["role"]) == ("EMP-0030", "FINANCE_MANAGER")
    assert decided[0]["correlation_id"] == po_no
    assert decided[0]["detail"]["comment"] == "Cek vendor"
    assert decided[0]["detail"]["status"] == ("APPROVED" if decision == "approve" else "REJECTED")
    assert any(row["action"] == "purchase_order.create" and row["actor"] == "EMP-0021" for row in rows)


def _unit_with_technician(db, request_no: str) -> str:
    """Satu ONT dikeluarkan ke teknisi lewat `AssetPort`, seperti alur pengeluaran Slice A."""
    ledger.reserve(db, warehouse_code="WH-BDG", item_sku="ONT-01", qty=1, ref_type="STOCK_REQUEST", ref_no=request_no)
    (serial,) = ports.assets.reserve_units(db, item_sku="ONT-01", warehouse_code="WH-BDG", qty=1, stock_request_no=request_no)
    ledger.issue(db, warehouse_code="WH-BDG", item_sku="ONT-01", qty=1, ref_type="STOCK_REQUEST", ref_no=request_no)
    ports.assets.mark_with_technician(db, stock_request_no=request_no, serial_numbers=[serial], technician_employee_id="EMP-0042")
    return serial


def _unit_post(client, auth, serial, action, body, role, sub, correlation_id):
    headers = {**auth(role, sub=sub), "X-Correlation-Id": correlation_id}
    response = client.post(f"/api/v1/assets/units/{serial}/{action}", json=body, headers=headers)
    assert response.status_code == 200, response.text


def test_unit_inspection_and_write_off_appear_with_actor_and_correlation_id(client, auth, seeded_db):
    serial = _unit_with_technician(seeded_db, "SR-2026-000901")
    ports.assets.mark_returned(seeded_db, serial_numbers=[serial])
    seeded_db.commit()

    _unit_post(client, auth, serial, "inspect", {"result": "FAULTY", "notes": "Port LAN mati"}, "WAREHOUSE_STAFF", "EMP-0020", "TKT-000901")
    _unit_post(client, auth, serial, "write-off", {"reason": "Rusak permanen"}, "SCM_MANAGER", "EMP-0005", "TKT-000901")

    rows = _logs(client, auth, f"?entity=SerializedUnit&entity_id={serial}").json()
    by_action = {row["action"]: row for row in rows}
    assert set(by_action) == {"UNIT_INSPECTED", "UNIT_WRITTEN_OFF"}
    inspected, written_off = by_action["UNIT_INSPECTED"], by_action["UNIT_WRITTEN_OFF"]
    assert (inspected["actor"], inspected["role"], inspected["correlation_id"]) == ("EMP-0020", "WAREHOUSE_STAFF", "TKT-000901")
    assert inspected["detail"] == {"result": "FAULTY", "notes": "Port LAN mati", "to_status": "FAULTY"}
    assert (written_off["actor"], written_off["role"], written_off["correlation_id"]) == ("EMP-0005", "SCM_MANAGER", "TKT-000901")
    assert written_off["detail"] == {"reason": "Rusak permanen", "from_status": "FAULTY"}


def test_unit_marked_lost_appears_with_actor_and_correlation_id(client, auth, seeded_db):
    serial = _unit_with_technician(seeded_db, "SR-2026-000902")
    seeded_db.commit()

    _unit_post(client, auth, serial, "mark-lost", {"reason": "Tidak kembali dari lapangan"}, "WAREHOUSE_STAFF", "EMP-0020", "TKT-000902")

    [row] = _logs(client, auth, f"?entity=SerializedUnit&entity_id={serial}").json()
    assert (row["action"], row["actor"], row["correlation_id"]) == ("UNIT_MARKED_LOST", "EMP-0020", "TKT-000902")
    assert row["detail"]["from_status"] == "WITH_TECHNICIAN"
    assert row["detail"]["technician_employee_id"] == "EMP-0042"


def test_catalog_writes_carry_request_correlation_id(client, auth, seeded_db):
    headers = {**auth("SCM_MANAGER", sub="EMP-0005"), "X-Correlation-Id": "UI-ABC123"}
    body = {"sku": "SPL-14", "name": "Splitter 1:4", "unit": "PCS", "unit_cost": 25000}
    assert client.post("/api/v1/items", json=body, headers=headers).status_code == 201
    assert client.patch("/api/v1/vendors/VEN-0001", json={"rating_score": "4.90"}, headers=headers).status_code == 200
    put = {"lines": [{"item_sku": "SPL-14", "qty": 1}]}
    assert client.put("/api/v1/package-kits/B2B-10", json=put, headers=headers).status_code == 200

    rows = _logs(client, auth, "?actor=EMP-0005").json()
    assert {(row["action"], row["entity"], row["entity_id"]) for row in rows} == {
        ("item.create", "Item", "SPL-14"),
        ("vendor.update", "Vendor", "VEN-0001"),
        ("package_kit.replace", "PackageKit", "B2B-10"),
    }
    assert {row["correlation_id"] for row in rows} == {"UI-ABC123"}


def test_filters_and_pagination(client, auth, seeded_db):
    for n in range(5):
        seeded_db.add(
            AuditLog(actor="EMP-0001" if n % 2 else "system", role="SCM_MANAGER", action="item.update", entity="Item",
                     entity_id="ONT-01" if n < 3 else "CBL-FO", at=datetime(2026, 11, 20, 1, n))
        )
    seeded_db.commit()

    response = _logs(client, auth, "?entity=Item&entity_id=ONT-01&limit=2", role="DIRECTOR")
    assert response.headers["X-Total-Count"] == "3"
    rows = response.json()
    assert [row["at"] for row in rows] == ["2026-11-20T08:02:00+07:00", "2026-11-20T08:01:00+07:00"]
    assert _logs(client, auth, "?entity=Item&entity_id=ONT-01&limit=2&page=2").json()[0]["at"] == "2026-11-20T08:00:00+07:00"
    assert _logs(client, auth, "?actor=system").headers["X-Total-Count"] == "3"


@pytest.mark.parametrize("role", ["WAREHOUSE_STAFF", "PROCUREMENT_STAFF", "FINANCE_MANAGER", "CS_AGENT"])
def test_other_roles_are_forbidden(client, auth, seeded_db, role):
    response = client.get("/api/v1/audit-logs", headers=auth(role))
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_anonymous_is_401(client, seeded_db):
    assert client.get("/api/v1/audit-logs").status_code == 401
