"""Handler event masuk Slice A (CRM -> SCM)."""
from typing import Any

from sqlalchemy.orm import Session

from app.assets.models import SerializedUnit
from app.core.events import handler
from app.stock import service
from app.stock.models import StockRequest


@handler("ticket.created")
def on_ticket_created(db: Session, envelope: dict[str, Any]) -> None:
    service.create_from_ticket(db, envelope.get("data") or {}, envelope.get("correlation_id"))


@handler("ticket.assigned")
def on_ticket_assigned(db: Session, envelope: dict[str, Any]) -> None:
    service.apply_assignment(db, envelope.get("data") or {})


@handler("ticket.items_reported")
def on_ticket_items_reported(db: Session, envelope: dict[str, Any]) -> None:
    service.report_items(db, envelope.get("data") or {})


@handler("kit.reconciled")
def on_kit_reconciled(db: Session, envelope: dict[str, Any]) -> None:
    """Jembatan CRM versi lama: penyelesaian work order membawa `stock_request_no`.

    CRM belum mengirim rincian per barang, hanya jumlah kabel terpakai dan serial ONT.
    Baris laporan dibentuk dari barang yang benar-benar dikeluarkan agar
    `ticket.items_reported` tetap satu-satunya jalur kontrak.
    """
    data = envelope.get("data") or {}
    stock_request_no = data.get("stock_request_no")
    if stock_request_no:
        request = service.get_by_no(db, stock_request_no)
    elif data.get("ticket_code"):
        request = (
            db.query(StockRequest)
            .filter(StockRequest.ticket_code == data["ticket_code"])
            .order_by(StockRequest.stock_request_no.desc())
            .first()
        )
        if request is None:
            return
    else:
        return
    if request.status != "ISSUED":
        return
    lines: list[dict[str, Any]] = []
    for line in request.lines:
        qty = line.qty_issued
        if line.unit.upper() == "UNIT":
            # Pakai serial yang benar-benar dikeluarkan untuk permintaan ini; serial dari CRM
            # hanya dipakai kalau memang termasuk unit yang dipegang teknisi.
            issued = [
                unit.serial_number
                for unit in db.query(SerializedUnit)
                .filter_by(stock_request_no=request.stock_request_no, item_sku=line.item_sku,
                           status="WITH_TECHNICIAN")
                .order_by(SerializedUnit.serial_number)
                .all()
            ]
            wanted = data.get("ont_serial_number")
            installed = [wanted] if wanted in issued else issued[:qty]
            lines.append({"item_sku": line.item_sku, "used": qty, "returned": 0,
                          "serial_numbers_installed": installed})
        else:
            used = min(int(data.get("cable_used_meters") or qty), qty)
            lines.append({"item_sku": line.item_sku, "used": used, "returned": qty - used})
    service.report_items(db, {
        "stock_request_no": stock_request_no,
        "ticket_code": request.ticket_code,
        "reported_by": "crm",
        "lines": lines,
    })
