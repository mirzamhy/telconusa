"""SCM-D-09: skenario gagal dari spec bagian 11, lewat event bertanda tangan dan API HTTP."""
import pytest

from app.core import ledger
from app.procurement.models import PurchaseOrder, PurchaseRequest
from app.stock.models import StockRequest

from e2e_support import assert_balances_match_units, request_of, ticket, unit

ONT_IN_BDG = 20  # saldo seed ONT-01 di WH-BDG


@pytest.fixture
def ont_sold_out(open_ticket, seeded_db):
    """Tiket lain menahan seluruh ONT Bandung, sehingga ONT tersedia di WH-BDG menjadi 0."""
    holder = open_ticket("TKT-000900", items=[("ONT-01", ONT_IN_BDG, "UNIT")])
    assert holder.status == "READY_TO_ISSUE"
    seeded_db.expire_all()
    assert ledger.get_available(seeded_db, "WH-BDG", "ONT-01") == 0
    return holder


def _stock_pr(db, stock_request_no: str) -> PurchaseRequest:
    db.expire_all()
    return db.query(PurchaseRequest).filter_by(source="STOCK_REQUEST", stock_request_no=stock_request_no).one()


def test_sold_out_ont_goes_through_procurement_and_becomes_ready(
    client, auth, open_ticket, ont_sold_out, seeded_db, events_of, run_job, validate_event
):
    # Stok ONT 0 -> PENDING_STOCK dengan PR otomatis.
    request = open_ticket("TKT-000911")
    assert request.status == "PENDING_STOCK"
    pending = [data for _, data, _ in events_of("stockrequest.pending")]
    assert len(pending) == 1
    validate_event("stockrequest.pending", pending[0])
    assert pending[0]["missing_items"] == [{"item_sku": "ONT-01", "qty_short": 1}]
    pr_no = pending[0]["purchase_request_no"]
    assert _stock_pr(seeded_db, request.stock_request_no).pr_no == pr_no
    assert ledger.get_balance(seeded_db, "WH-BDG", "CBL-FO").qty_reserved == 0, "tidak ada reservasi sebagian"

    # Pekerjaan cek anggaran; Finance (palsu) menyetujui.
    assert pr_no in run_job("procurement.check_budgets")
    assert _stock_pr(seeded_db, request.stock_request_no).status == "BUDGET_OK"

    # PR -> PO -> persetujuan Finance (Rp350.000).
    created = client.post(
        f"/api/v1/purchase-requests/{pr_no}/create-po",
        json={"vendor_code": "VEN-0001", "unit_prices": [{"item_sku": "ONT-01", "unit_price": 350_000}]},
        headers=auth("PROCUREMENT_STAFF", "EMP-0021"),
    )
    assert created.status_code == 201, created.text
    po_no = created.json()["po_no"]
    assert created.json()["status"] == "PENDING_APPROVAL"

    approved = client.post(
        f"/api/v1/purchase-orders/{po_no}/approve", json={"comment": "Untuk TKT-000911"},
        headers=auth("FINANCE_MANAGER", "EMP-0030"),
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"

    # Penerimaan barang mendaftarkan unit baru dan menilai ulang permintaan yang menunggu.
    receipt = client.post(
        f"/api/v1/purchase-orders/{po_no}/receipts",
        json={"warehouse_code": "WH-BDG", "lines": [{"item_sku": "ONT-01", "qty": 1}]},
        headers=auth("WAREHOUSE_STAFF", "EMP-0020"),
    )
    assert receipt.status_code == 201, receipt.text
    assert receipt.json()["po_status"] == "RECEIVED"
    [new_serial] = receipt.json()["serial_numbers"]

    request = request_of(seeded_db, "TKT-000911")
    assert request.status == "READY_TO_ISSUE"
    ready = [data["stock_request_no"] for _, data, _ in events_of("stockrequest.ready")]
    assert ready.count(request.stock_request_no) == 1
    seeded_db.expire_all()
    assert seeded_db.query(PurchaseOrder).filter_by(po_no=po_no).one().status == "RECEIVED"

    # Unit yang baru diterima itulah yang direservasi untuk tiket ini.
    reserved = unit(seeded_db, new_serial)
    assert (reserved.status, reserved.stock_request_no) == ("RESERVED", request.stock_request_no)
    assert ledger.get_balance(seeded_db, "WH-BDG", "ONT-01").qty_physical == ONT_IN_BDG + 1
    assert_balances_match_units(seeded_db)


@pytest.mark.parametrize("same_event_id", [True, False], ids=["redelivery", "duplicate-ticket"])
def test_duplicate_ticket_created_makes_one_request(send, seeded_db, events_of, same_event_id):
    data = ticket("TKT-000920")
    first = send("ticket.created", data, event_id="EVT-D09-0001")
    second = send("ticket.created", data, event_id="EVT-D09-0001" if same_event_id else "EVT-D09-0002")
    assert first.status_code == 200 and second.status_code == 200, (first.text, second.text)

    seeded_db.expire_all()
    assert seeded_db.query(StockRequest).filter_by(ticket_code="TKT-000920").count() == 1
    assert ledger.get_balance(seeded_db, "WH-BDG", "ONT-01").qty_reserved == 1
    assert ledger.get_balance(seeded_db, "WH-BDG", "CBL-FO").qty_reserved == 50
    assert len(events_of("stockrequest.ready")) == 1
    assert_balances_match_units(seeded_db)


def test_finance_down_keeps_the_pr_pending_and_events_in_the_outbox(
    open_ticket, ont_sold_out, seeded_db, events_of, run_job, finance
):
    finance.mode = "down"
    request = open_ticket("TKT-000930")
    assert request.status == "PENDING_STOCK"

    assert run_job("procurement.check_budgets") == []
    assert finance.calls >= 1, "Finance memang dihubungi"
    pr = _stock_pr(seeded_db, request.stock_request_no)
    assert pr.status == "PENDING_BUDGET" and pr.budget_checked_at is None

    # Event menunggu relay di outbox; tidak ada yang hilang karena Finance mati.
    pending = events_of("stockrequest.pending")
    assert [(data["stock_request_no"], status) for _, data, status in pending] == [(request.stock_request_no, "PENDING")]

    # Finance pulih: putaran berikutnya menjawab PR yang sama.
    finance.mode = "approve"
    assert pr.pr_no in run_job("procurement.check_budgets")
    assert _stock_pr(seeded_db, request.stock_request_no).status == "BUDGET_OK"


@pytest.mark.parametrize("signature", [None, "sha256=deadbeef"], ids=["unsigned", "bad-signature"])
def test_event_without_a_valid_signature_is_401_and_changes_nothing(client, signed_event, seeded_db, signature):
    raw, headers, _ = signed_event("ticket.created", ticket("TKT-000950"), "TKT-000950")
    headers = {key: value for key, value in headers.items() if key != "X-TelcoNusa-Signature"}
    if signature:
        headers["X-TelcoNusa-Signature"] = signature

    response = client.post("/internal/events", content=raw, headers=headers)

    assert response.status_code == 401, response.text
    seeded_db.expire_all()
    assert seeded_db.query(StockRequest).filter_by(ticket_code="TKT-000950").count() == 0
    assert ledger.get_balance(seeded_db, "WH-BDG", "ONT-01").qty_reserved == 0
