import json
import logging
import uuid
from datetime import date, datetime
from typing import Optional

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from shared.auth import (
    CRM_STAFF_ROLES,
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)
from shared.config import settings
from shared.endpoint_admin import make_router as make_endpoint_router, startup_load as load_endpoints
from shared.events import publish_event, verify_signature
from shared.schemas import WIB, HealthResponse, now_wib_iso
from shared.service_auth import service_headers
from shared.transitions import MACHINES

from app.database import SessionLocal, get_db
from app.models import (
    Campaign,
    CatalogProduct,
    CoverageArea,
    Customer,
    CustomerInstallAddress,
    Order,
    OutboxEvent,
    ProcessedEvent,
    Subscription,
    TechnicianRating,
    Ticket,
    WorkOrder,
)

app = FastAPI(
    title="TelcoNusa CRM API",
    version="2.1.0",
    description="Divisi CRM — Storefront Personal, Registrasi Pelanggan, Order + Referral (Auth-Gated), Work Order Teknisi, Tiket SLA & CS 24/7, Rating Teknisi.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(make_endpoint_router(get_db, ("CRM_MANAGER", "DIRECTOR"), ("hrm", "scm", "finance")))


@app.on_event("startup")
def _load_endpoint_overrides() -> None:
    load_endpoints(SessionLocal)


class CustomerRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=120)
    whatsapp_number: str = Field(..., min_length=8, max_length=20)
    password: str = Field(..., min_length=6, max_length=128)
    nik_or_npwp: Optional[str] = None


class CustomerLoginRequest(BaseModel):
    email: str
    password: str


class AuthenticatedOrderRequest(BaseModel):
    install_address: str = Field(..., min_length=5)
    city_code: str = Field(..., pattern="^(JKT|BDG|SBY)$")
    postal_code: str = Field(..., min_length=3, max_length=10)
    sku: str
    referral_code: Optional[str] = None
    customer_code: Optional[str] = None


class PublicOrderRequest(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    whatsapp_number: Optional[str] = None
    install_address: str = Field(..., min_length=5)
    city_code: str = Field(..., pattern="^(JKT|BDG|SBY)$")
    postal_code: str = Field(..., min_length=3, max_length=10)
    sku: str
    referral_code: Optional[str] = None


class PublicSupportRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=120)
    whatsapp_number: Optional[str] = None
    priority: str = Field(default="P3", pattern="^P[1-4]$")
    subject: str = Field(..., min_length=3, max_length=160)
    description: str = Field(..., min_length=5)


class TechnicianRatingRequest(BaseModel):
    work_order_id: str
    rating_score: int = Field(..., ge=1, le=5)
    rating_comment: Optional[str] = None


class WorkOrderAssignRequest(BaseModel):
    technician_employee_id: str


class WorkOrderUpdateRequest(BaseModel):
    installation_status: str
    ont_serial_number: Optional[str] = None
    cable_used_meters: Optional[int] = None
    signal_dbm: Optional[float] = None
    speedtest_mbps: Optional[float] = None
    site_condition_notes: Optional[str] = None


class TicketCreateRequest(BaseModel):
    subscription_code: Optional[str] = None
    type: str = Field(default="COMPLAINT", pattern="^(MAINTENANCE|COMPLAINT)$")
    customer_code: Optional[str] = None
    priority: str = Field(default="P2", pattern="^P[1-4]$")
    subject: str = Field(..., min_length=3, max_length=160)
    description: str = Field(..., min_length=3)


class TicketAssignRequest(BaseModel):
    technician_employee_id: str


class TicketItemsReportLine(BaseModel):
    item_sku: str
    used: int = Field(..., ge=0)
    returned: int = Field(..., ge=0)
    serial_numbers_installed: Optional[list[str]] = None


class TicketItemsReportRequest(BaseModel):
    lines: list[TicketItemsReportLine] = Field(..., min_length=1)


class SiteProfileRequest(BaseModel):
    latitude: float
    longitude: float
    ont_serial_number: str
    signal_dbm: float
    speedtest_mbps: float
    site_condition_notes: str


class TicketResolveRequest(BaseModel):
    site_profile: SiteProfileRequest
    resolution_notes: Optional[str] = None


class TicketRatingRequest(BaseModel):
    rating_score: int = Field(..., ge=1, le=5)
    rating_comment: Optional[str] = None


logger = logging.getLogger("telconusa.crm")

INSTALLATION_LABELS = {
    "OPEN": "Menunggu penugasan",
    "ASSIGNED": "Menunggu penugasan",
    "IN_PROGRESS": "Sedang diproses",
    "REOPENED": "Sedang diproses",
    "RESOLVED": "Selesai",
    "CLOSED": "Selesai",
    "CANCELLED": "Selesai",
}

LABEL_STATUSES = {
    "Menunggu penugasan": ("OPEN", "ASSIGNED"),
    "Sedang diproses": ("IN_PROGRESS", "REOPENED"),
    "Selesai": ("RESOLVED", "CLOSED", "CANCELLED"),
}


def _next_customer_code(db: Session) -> str:
    n = db.query(Customer).count() + 459
    while db.query(Customer).filter_by(customer_code=f"CUS-{n:06d}").first():
        n += 1
    return f"CUS-{n:06d}"


def _next_address_code(db: Session) -> str:
    n = db.query(CustomerInstallAddress).count() + 1
    while db.query(CustomerInstallAddress).filter_by(address_code=f"ADR-{n:06d}").first():
        n += 1
    return f"ADR-{n:06d}"


def _next_order_no(db: Session) -> str:
    n = db.query(Order).count() + 124
    while db.query(Order).filter_by(order_no=f"ORD-2026-{n:06d}").first():
        n += 1
    return f"ORD-2026-{n:06d}"


def _next_wo_code(db: Session) -> str:
    n = db.query(WorkOrder).count() + 1
    while db.query(WorkOrder).filter_by(work_order_code=f"WO-{n:06d}").first():
        n += 1
    return f"WO-{n:06d}"


def _next_ticket_code(db: Session) -> str:
    n = db.query(Ticket).count() + 1
    while db.query(Ticket).filter_by(ticket_code=f"TKT-{n:06d}").first():
        n += 1
    return f"TKT-{n:06d}"


def _next_subscription_code(db: Session) -> str:
    n = db.query(Subscription).count() + 1
    while db.query(Subscription).filter_by(subscription_code=f"SUB-{n:06d}").first():
        n += 1
    return f"SUB-{n:06d}"


def _now_wib() -> datetime:
    return datetime.now(WIB).replace(tzinfo=None)


def _move_order(order: Order, target: str) -> None:
    """Ikuti transisi sah; loncatan SUBMITTED -> PAID lewat AWAITING_PAYMENT."""
    if MACHINES["ORDER"].can(order.status, "AWAITING_PAYMENT") and MACHINES["ORDER"].can("AWAITING_PAYMENT", target):
        order.status = "AWAITING_PAYMENT"
    if MACHINES["ORDER"].can(order.status, target):
        order.status = target


def _installation_label(status: str) -> str:
    return INSTALLATION_LABELS.get(status, "Sedang diproses")


def _enqueue_event(db: Session, event_type: str, correlation_id: str, payload: dict) -> None:
    db.add(OutboxEvent(event_type=event_type, correlation_id=correlation_id, payload_json=json.dumps(payload)))


def _address_payload(addr: Optional[CustomerInstallAddress]) -> dict:
    if not addr:
        return {"address_code": "", "address": "-", "city_code": "", "postal_code": ""}
    return {
        "address_code": addr.address_code,
        "address": addr.install_address,
        "city_code": addr.city_code,
        "postal_code": addr.postal_code,
    }


def _recipient_payload(cust: Optional[Customer]) -> dict:
    if not cust:
        return {"name": "-", "whatsapp": "-"}
    recipient = {"name": cust.full_name, "whatsapp": cust.whatsapp_number}
    if cust.email:
        recipient["email"] = cust.email
    return recipient


def _site_profile_json(profile: SiteProfileRequest) -> str:
    return json.dumps(profile.model_dump())


def _load_site_profile(ticket: Ticket) -> Optional[dict]:
    if not ticket.site_profile:
        return None
    try:
        return json.loads(ticket.site_profile)
    except ValueError:
        return None


def _subscription_of(db: Session, ticket: Ticket) -> Optional[Subscription]:
    if not ticket.subscription_id:
        return None
    return db.query(Subscription).filter_by(id=ticket.subscription_id).first()


def _address_for(db: Session, subscription: Optional[Subscription], customer_id: str) -> Optional[CustomerInstallAddress]:
    if subscription and subscription.install_address_id:
        addr = db.query(CustomerInstallAddress).filter_by(id=subscription.install_address_id).first()
        if addr:
            return addr
    return (
        db.query(CustomerInstallAddress)
        .filter_by(customer_id=customer_id)
        .order_by(CustomerInstallAddress.address_code)
        .first()
    )


def _ticket_for_order(db: Session, order_id: str) -> Optional[Ticket]:
    """Tiket instalasi milik order ini (lewat langganan), kalau ada."""
    subscription = db.query(Subscription).filter_by(order_id=order_id).first()
    if not subscription:
        return None
    return (
        db.query(Ticket)
        .filter(Ticket.subscription_id == subscription.id, Ticket.ticket_type == "INSTALLATION")
        .first()
    )


def _order_of(db: Session, subscription: Optional[Subscription]) -> Optional[Order]:
    if not subscription:
        return None
    return db.query(Order).filter_by(id=subscription.order_id).first()


def _assert_assigned_technician(ticket: Ticket, user: dict) -> None:
    assigned = ticket.assigned_technician_id
    if assigned and assigned != user.get("sub"):
        raise HTTPException(status_code=403, detail="Tiket ini ditugaskan ke teknisi lain")


async def _fetch_required_items(sku: str) -> list[dict]:
    """Salinan daftar barang paket dari SCM; [] bila SCM tidak dapat dihubungi."""
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(
                f"{settings.SCM_API_URL}/api/v1/package-kits/{sku}",
                headers=service_headers("crm", ["packagekits:read"]),
            )
    except Exception as exc:
        logger.warning("Gagal mengambil package kit %s dari SCM: %s", sku, exc)
        return []
    if response.status_code != 200:
        logger.warning("SCM menolak package kit %s dengan HTTP %s", sku, response.status_code)
        return []
    items = response.json().get("items") or []
    return [
        {"item_sku": item["item_sku"], "qty": int(item["qty"]), "unit": item["unit"]}
        for item in items
        if item.get("item_sku") and item.get("qty") is not None and item.get("unit")
    ]


async def _create_installation_ticket(
    db: Session, order: Order, subscription: Subscription, cust: Customer
) -> Optional[dict]:
    """Buat tiket INSTALLATION untuk langganan yang baru dibayar; None bila sudah ada."""
    existing = (
        db.query(Ticket)
        .filter(Ticket.subscription_id == subscription.id, Ticket.ticket_type == "INSTALLATION")
        .first()
    )
    if existing:
        return None

    addr = _address_for(db, subscription, cust.id)
    required_items = await _fetch_required_items(subscription.sku)
    ticket = Ticket(
        ticket_code=_next_ticket_code(db),
        customer_id=cust.id,
        subscription_id=subscription.id,
        ticket_type="INSTALLATION",
        priority="P2",
        subject=f"Pemasangan {subscription.sku}"[:160],
        description=f"Tiket pemasangan otomatis untuk {order.order_no}",
        status="OPEN",
        photo_count=0,
        materials_status="NOT_REQUESTED",
    )
    db.add(ticket)
    db.flush()

    payload = {
        "ticket_code": ticket.ticket_code,
        "type": "INSTALLATION",
        "order_no": order.order_no,
        "subscription_code": subscription.subscription_code,
        "customer_code": cust.customer_code,
        "install_address": _address_payload(addr),
        "recipient": _recipient_payload(cust),
        "required_items": required_items,
    }
    _enqueue_event(db, "ticket.created", ticket.ticket_code, payload)
    return payload


def _apply_materials_status(db: Session, data: dict, status: str) -> None:
    ticket = db.query(Ticket).filter_by(ticket_code=data.get("ticket_code")).first()
    if not ticket:
        return
    if data.get("stock_request_no"):
        ticket.stock_request_no = data["stock_request_no"]
    if data.get("purchase_request_no"):
        ticket.purchase_request_no = data["purchase_request_no"]
    ticket.materials_status = status


async def _ticket_detail_payload(db: Session, ticket: Ticket) -> dict:
    subscription = _subscription_of(db, ticket)
    customer = db.query(Customer).filter_by(id=ticket.customer_id).first()
    addr = _address_for(db, subscription, ticket.customer_id)
    required_items = await _fetch_required_items(subscription.sku) if subscription else []
    photos = [
        f"uploads/{ticket.ticket_code}/{index}.jpg"
        for index in range(1, (ticket.photo_count or 0) + 1)
    ]
    payload = {
        "ticket_code": ticket.ticket_code,
        "type": ticket.ticket_type,
        "status": ticket.status,
        "installation_label": _installation_label(ticket.status),
        "subscription_code": subscription.subscription_code if subscription else "",
        "customer_name": customer.full_name if customer else "",
        "city_code": addr.city_code if addr else "",
        "technician_employee_id": ticket.assigned_technician_id,
        "materials_status": ticket.materials_status or "NOT_REQUESTED",
        "recipient": _recipient_payload(customer),
        "install_address": _address_payload(addr),
        "required_items": required_items,
        "issued_items": [],
        "photos": photos,
    }
    site_profile = _load_site_profile(ticket)
    if site_profile is not None:
        payload["site_profile"] = site_profile
    return payload


async def _create_order_workflow(
    db: Session,
    cust: Customer,
    install_address: str,
    city_code: str,
    postal_code: str,
    sku: str,
    referral_code: Optional[str],
) -> dict:
    product = db.query(CatalogProduct).filter_by(sku=sku, is_active=True).first()
    if not product:
        raise HTTPException(status_code=404, detail=f"SKU {sku} tidak ditemukan")

    addr_code = _next_address_code(db)
    addr = CustomerInstallAddress(
        address_code=addr_code,
        customer_id=cust.id,
        label=f"Alamat {city_code} #{addr_code[-3:]}",
        install_address=install_address.strip(),
        city_code=city_code,
        postal_code=postal_code.strip(),
    )
    db.add(addr)
    db.flush()

    order_status = "SUBMITTED"

    install_fee = 150000 if product.business_line == "HOME" else 0
    subtotal = int(product.unit_price) + install_fee
    order_no = _next_order_no(db)

    sales_emp_id = None
    cleaned_ref = referral_code.strip() if referral_code and referral_code.strip() else None
    if cleaned_ref:
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                ref_res = await client.get(f"{settings.HRM_API_URL}/api/v1/referrals/{cleaned_ref}")
                if ref_res.status_code == 200:
                    sales_emp_id = ref_res.json().get("employee_code")
        except Exception:
            pass

    order = Order(
        order_no=order_no,
        customer_id=cust.id,
        install_address_id=addr.id,
        sku=product.sku,
        business_line=product.business_line,
        sales_employee_id=sales_emp_id,
        referral_code=cleaned_ref,
        subtotal=subtotal,
        status=order_status,
    )
    db.add(order)
    db.flush()

    sub_code = _next_subscription_code(db)
    db.add(Subscription(
        subscription_code=sub_code,
        order_id=order.id,
        customer_id=cust.id,
        install_address_id=addr.id,
        sku=product.sku,
        monthly_price=int(product.unit_price),
        status="PENDING",
    ))
    db.flush()

    wo_code = _next_wo_code(db)
    wo = WorkOrder(
        work_order_code=wo_code,
        order_id=order.id,
        install_address_id=addr.id,
        installation_status="PENDING_ASSIGNMENT",
        scheduled_date=date.today(),
    )
    db.add(wo)

    items = [
        {
            "sku": product.sku,
            "qty": 1,
            "unit_price": int(product.unit_price),
            "discount": 0,
        }
    ]
    if install_fee:
        items.append({
            "sku": "SVC-INST-H" if product.business_line == "HOME" else "SVC-INST-B",
            "qty": 1,
            "unit_price": install_fee,
            "discount": 0,
        })

    invoice_payload = {
        "order_no": order_no,
        "subscription_code": sub_code,
        "customer_code": cust.customer_code,
        "business_line": product.business_line,
        "payer": _recipient_payload(cust),
        "recipient": _recipient_payload(cust),
        "install_address": _address_payload(addr),
        "items": items,
        "subtotal": subtotal,
        "monthly_price": int(product.unit_price),
        "currency": "IDR",
    }
    if cleaned_ref:
        invoice_payload["referral_code"] = cleaned_ref
    if sales_emp_id:
        invoice_payload["sales_employee_id"] = sales_emp_id
    _enqueue_event(db, "invoice.requested", order_no, invoice_payload)

    referral_payload = None
    if cleaned_ref and sales_emp_id:
        referral_payload = {
            "referral_code": cleaned_ref,
            "order_no": order_no,
            "subscription_code": sub_code,
            "customer_code": cust.customer_code,
            "sku": product.sku,
            "sales_employee_id": sales_emp_id,
        }
        _enqueue_event(db, "referral.used", order_no, referral_payload)
    db.commit()

    await publish_event("invoice.requested", "crm", order_no, invoice_payload)
    if referral_payload:
        await publish_event("referral.used", "crm", order_no, referral_payload)

    return {
        "order_no": order_no,
        "subscription_code": sub_code,
        "customer_code": cust.customer_code,
        "work_order_code": wo_code,
        "status": order_status,
        "subtotal": subtotal,
        "tax_amount": round(subtotal * settings.PPN_RATE),
        "estimated_total_with_ppn": round(subtotal * (1 + settings.PPN_RATE)),
    }


@app.get("/health", response_model=HealthResponse)
def health():
    return HealthResponse(service="crm-api", transport=settings.EVENT_TRANSPORT, timestamp=now_wib_iso())


@app.get("/api/v1/catalog")
def list_catalog(business_line: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(CatalogProduct).filter(CatalogProduct.is_active == True)
    if business_line:
        q = q.filter(CatalogProduct.business_line == business_line.upper())
    items = q.all()
    return [
        {
            "sku": p.sku,
            "name": p.name,
            "business_line": p.business_line,
            "unit_price": p.unit_price,
            "billing_cycle": p.billing_cycle,
            "description": p.description,
            "speed_label": p.speed_label,
        }
        for p in items
    ]


@app.get("/api/v1/coverage")
def check_coverage(postal_code: Optional[str] = None, db: Session = Depends(get_db)):
    if postal_code:
        area = db.query(CoverageArea).filter_by(postal_code=postal_code.strip(), is_covered=True).first()
        return {
            "postal_code": postal_code.strip(),
            "is_covered": area is not None,
            "city_code": area.city_code if area else None,
            "city_name": area.city_name if area else None,
            "district": area.district if area else None,
        }
    return [
        {
            "city_code": a.city_code,
            "city_name": a.city_name,
            "district": a.district,
            "postal_code": a.postal_code,
            "is_covered": a.is_covered,
        }
        for a in db.query(CoverageArea).all()
    ]


@app.post("/api/v1/auth/register", status_code=201)
def customer_register(body: CustomerRegisterRequest, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if db.query(Customer).filter_by(email=email).first():
        raise HTTPException(status_code=409, detail="Email sudah terdaftar. Silakan masuk dengan akun Anda.")

    nik_clean = (body.nik_or_npwp or "").strip() or None
    if nik_clean and db.query(Customer).filter_by(nik_or_npwp=nik_clean).first():
        raise HTTPException(status_code=409, detail="NIK/NPWP sudah terdaftar di sistem.")

    cust = Customer(
        customer_code=_next_customer_code(db),
        full_name=body.full_name.strip(),
        email=email,
        whatsapp_number=body.whatsapp_number.strip(),
        nik_or_npwp=nik_clean,
        password_hash=hash_password(body.password),
        segment="INDIVIDUAL",
    )
    db.add(cust)
    db.commit()
    db.refresh(cust)

    token = create_access_token({
        "sub": cust.customer_code,
        "role": "CUSTOMER",
        "name": cust.full_name,
        "email": cust.email,
    })
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "code": cust.customer_code,
            "name": cust.full_name,
            "email": cust.email,
            "whatsapp_number": cust.whatsapp_number,
            "role": "CUSTOMER",
        },
    }


@app.post("/api/v1/auth/login")
def customer_login(body: CustomerLoginRequest, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    cust = db.query(Customer).filter_by(email=email).first()
    if not cust or not verify_password(body.password, cust.password_hash):
        raise HTTPException(status_code=401, detail="Email atau password pelanggan salah")
    token = create_access_token({
        "sub": cust.customer_code,
        "role": "CUSTOMER",
        "name": cust.full_name,
        "email": cust.email,
    })
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "code": cust.customer_code,
            "name": cust.full_name,
            "email": cust.email,
            "whatsapp_number": cust.whatsapp_number,
            "role": "CUSTOMER",
        },
    }


@app.get("/api/v1/auth/me")
def get_me(user: dict = Depends(get_current_user)):
    return {"user": user}


@app.post("/api/v1/orders", status_code=201)
async def create_authenticated_order(
    body: AuthenticatedOrderRequest,
    user: dict = Depends(require_roles("CUSTOMER", *CRM_STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    if user.get("role") == "CUSTOMER":
        cust = db.query(Customer).filter_by(customer_code=user.get("sub")).first()
    else:
        target_code = body.customer_code or "CUS-000456"
        cust = db.query(Customer).filter_by(customer_code=target_code).first() or db.query(Customer).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Profil pelanggan tidak ditemukan")

    return await _create_order_workflow(
        db=db,
        cust=cust,
        install_address=body.install_address,
        city_code=body.city_code,
        postal_code=body.postal_code,
        sku=body.sku,
        referral_code=body.referral_code,
    )


@app.post("/api/v1/public/orders", status_code=201)
async def create_public_order(
    body: PublicOrderRequest,
    user: dict = Depends(require_roles("CUSTOMER", *CRM_STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    if user.get("role") == "CUSTOMER":
        cust = db.query(Customer).filter_by(customer_code=user.get("sub")).first()
    elif body.email:
        email = body.email.strip().lower()
        cust = db.query(Customer).filter_by(email=email).first()
        if not cust:
            cust = Customer(
                customer_code=_next_customer_code(db),
                full_name=(body.full_name or "Pelanggan TelcoNusa").strip(),
                email=email,
                whatsapp_number=(body.whatsapp_number or "-").strip(),
                nik_or_npwp=None,
                password_hash=hash_password("telconusa123"),
                segment="INDIVIDUAL",
            )
            db.add(cust)
            db.flush()
    else:
        cust = db.query(Customer).filter_by(customer_code="CUS-000456").first() or db.query(Customer).first()

    if not cust:
        raise HTTPException(status_code=404, detail="Profil pelanggan tidak ditemukan")

    return await _create_order_workflow(
        db=db,
        cust=cust,
        install_address=body.install_address,
        city_code=body.city_code,
        postal_code=body.postal_code,
        sku=body.sku,
        referral_code=body.referral_code,
    )


@app.post("/api/v1/public/support", status_code=201)
def create_public_support_ticket(body: PublicSupportRequest, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    cust = db.query(Customer).filter_by(email=email).first()
    if not cust:
        cust = Customer(
            customer_code=_next_customer_code(db),
            full_name=body.full_name.strip(),
            email=email,
            whatsapp_number=(body.whatsapp_number or "-").strip(),
            nik_or_npwp=None,
            password_hash=hash_password(uuid.uuid4().hex),
            segment="PROSPECT",
        )
        db.add(cust)
        db.flush()

    t_code = _next_ticket_code(db)
    t = Ticket(
        ticket_code=t_code,
        customer_id=cust.id,
        ticket_type="COMPLAINT",
        priority=body.priority,
        subject=body.subject.strip()[:160],
        description=body.description.strip(),
        status="OPEN",
    )
    db.add(t)
    db.commit()
    return {
        "ticket_code": t.ticket_code,
        "status": t.status,
        "priority": t.priority,
        "customer_code": cust.customer_code,
        "message": "Tiket layanan CS 24/7 berhasil dibuat dan diteruskan ke antrean tim CRM.",
    }


@app.get("/api/v1/portal/me")
async def get_customer_portal(
    user: dict = Depends(require_roles("CUSTOMER", "CRM_MANAGER", "DIRECTOR")),
    db: Session = Depends(get_db),
):
    if user.get("role") == "CUSTOMER":
        cust = db.query(Customer).filter_by(customer_code=user.get("sub")).first()
    else:
        cust = db.query(Customer).filter_by(customer_code="CUS-000456").first() or db.query(Customer).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Profil pelanggan tidak ditemukan")

    addresses = db.query(CustomerInstallAddress).filter_by(customer_id=cust.id).all()
    addr_map = {a.id: a for a in addresses}
    orders = db.query(Order).filter_by(customer_id=cust.id).order_by(Order.created_at.desc()).all()
    order_ids = [o.id for o in orders]
    order_map = {o.id: o for o in orders}
    subs = db.query(Subscription).filter_by(customer_id=cust.id).all()
    wos = db.query(WorkOrder).filter(WorkOrder.order_id.in_(order_ids)).order_by(WorkOrder.created_at.desc()).all() if order_ids else []
    tickets = db.query(Ticket).filter_by(customer_id=cust.id).order_by(Ticket.created_at.desc()).all()
    ratings = {r.work_order_id: r for r in db.query(TechnicianRating).filter_by(customer_id=cust.id).all()}

    invoices: list[dict] = []
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            r = await client.get(
                f"{settings.FINANCE_API_URL}/api/v1/internal/invoices-by-customer/{cust.customer_code}",
                headers={"X-TelcoNusa-Service-Key": settings.HMAC_WEBHOOK_SECRET},
            )
            if r.status_code == 200:
                invoices = r.json()
    except Exception:
        pass

    return {
        "customer": {
            "customer_code": cust.customer_code,
            "full_name": cust.full_name,
            "email": cust.email,
            "whatsapp_number": cust.whatsapp_number,
            "segment": cust.segment,
        },
        "addresses": [
            {
                "address_code": a.address_code,
                "label": a.label,
                "install_address": a.install_address,
                "city_code": a.city_code,
                "postal_code": a.postal_code,
                "site_condition_notes": a.site_condition_notes,
            }
            for a in addresses
        ],
        "subscriptions": [
            {
                "subscription_code": s.subscription_code,
                "sku": s.sku,
                "monthly_price": s.monthly_price,
                "status": s.status,
                "install_address": addr_map[s.install_address_id].install_address if s.install_address_id in addr_map else "-",
            }
            for s in subs
        ],
        "orders": [
            {
                "order_no": o.order_no,
                "sku": o.sku,
                "subtotal": o.subtotal,
                "referral_code": o.referral_code,
                "status": o.status,
                "install_address": addr_map[o.install_address_id].install_address if o.install_address_id in addr_map else "-",
            }
            for o in orders
        ],
        "work_orders": [
            {
                "id": w.id,
                "work_order_code": w.work_order_code,
                "order_no": order_map[w.order_id].order_no if w.order_id in order_map else "-",
                "order_status": order_map[w.order_id].status if w.order_id in order_map else "-",
                "sku": order_map[w.order_id].sku if w.order_id in order_map else "-",
                "technician_employee_id": w.technician_employee_id,
                "installation_status": w.installation_status,
                "install_address": addr_map[w.install_address_id].install_address if w.install_address_id in addr_map else "-",
                "speedtest_mbps": float(w.speedtest_mbps) if w.speedtest_mbps else None,
                "rating_score": ratings[w.id].rating_score if w.id in ratings else None,
                "rating_comment": ratings[w.id].rating_comment if w.id in ratings else None,
            }
            for w in wos
        ],
        "tickets": [
            {
                "ticket_code": t.ticket_code,
                "type": t.ticket_type,
                "priority": t.priority,
                "subject": t.subject,
                "description": t.description,
                "status": t.status,
                "installation_label": _installation_label(t.status),
                "materials_status": t.materials_status or "NOT_REQUESTED",
            }
            for t in tickets
        ],
        "invoices": invoices,
    }


@app.post("/api/v1/tickets", status_code=201)
async def create_ticket(
    body: TicketCreateRequest,
    user: dict = Depends(require_roles("CUSTOMER", *CRM_STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    own = None
    if user.get("role") == "CUSTOMER":
        own = db.query(Customer).filter_by(customer_code=user.get("sub")).first()
        if not own:
            raise HTTPException(status_code=404, detail="Pelanggan tidak ditemukan")

    subscription = None
    if body.subscription_code:
        subscription = db.query(Subscription).filter_by(subscription_code=body.subscription_code.strip()).first()
        if not subscription:
            raise HTTPException(status_code=404, detail="Langganan tidak ditemukan")

    customer = own
    if customer is None and body.customer_code:
        customer = db.query(Customer).filter_by(customer_code=body.customer_code).first()
        if not customer:
            raise HTTPException(status_code=404, detail="Pelanggan tidak ditemukan")
    if customer is None and subscription is not None:
        customer = db.query(Customer).filter_by(id=subscription.customer_id).first()
    if customer is None:
        raise HTTPException(status_code=404, detail="Pelanggan tidak ditemukan")

    if subscription is None:
        subscription = (
            db.query(Subscription)
            .filter_by(customer_id=customer.id)
            .order_by(Subscription.subscription_code.desc())
            .first()
        )
    if subscription is None:
        raise HTTPException(status_code=409, detail="Pelanggan belum memiliki langganan")
    if subscription.customer_id != customer.id:
        raise HTTPException(status_code=403, detail="Langganan bukan milik pelanggan ini")

    order = _order_of(db, subscription)
    addr = _address_for(db, subscription, customer.id)
    ticket = Ticket(
        ticket_code=_next_ticket_code(db),
        customer_id=customer.id,
        subscription_id=subscription.id,
        ticket_type=body.type,
        priority=body.priority,
        subject=body.subject.strip()[:160],
        description=body.description.strip(),
        status="OPEN",
        photo_count=0,
        materials_status="NOT_REQUESTED",
    )
    db.add(ticket)
    db.flush()

    payload = {
        "ticket_code": ticket.ticket_code,
        "type": ticket.ticket_type,
        "subscription_code": subscription.subscription_code,
        "customer_code": customer.customer_code,
        "install_address": _address_payload(addr),
        "recipient": _recipient_payload(customer),
        "required_items": [],
    }
    if order:
        payload["order_no"] = order.order_no
    _enqueue_event(db, "ticket.created", ticket.ticket_code, payload)
    db.commit()

    await publish_event("ticket.created", "crm", ticket.ticket_code, payload)
    return {
        "ticket_code": ticket.ticket_code,
        "status": ticket.status,
        "type": ticket.ticket_type,
        "priority": ticket.priority,
    }


@app.get("/api/v1/tickets")
def list_tickets(
    ticket_code: Optional[str] = None,
    type: Optional[str] = None,
    status: Optional[str] = None,
    installation_label: Optional[str] = None,
    subscription_code: Optional[str] = None,
    customer_name: Optional[str] = None,
    city_code: Optional[str] = None,
    technician_employee_id: Optional[str] = None,
    materials_status: Optional[str] = None,
    user: dict = Depends(require_roles("DIRECTOR", "CRM_MANAGER", "CS_AGENT")),
    db: Session = Depends(get_db),
):
    query = db.query(Ticket)
    if ticket_code:
        query = query.filter(Ticket.ticket_code == ticket_code)
    if type:
        query = query.filter(Ticket.ticket_type == type)
    if status:
        query = query.filter(Ticket.status == status)
    if technician_employee_id:
        query = query.filter(Ticket.assigned_technician_id == technician_employee_id)
    if materials_status:
        query = query.filter(Ticket.materials_status == materials_status)
    if installation_label:
        query = query.filter(Ticket.status.in_(LABEL_STATUSES.get(installation_label, ())))
    if subscription_code or city_code:
        query = query.outerjoin(Subscription, Subscription.id == Ticket.subscription_id)
        if subscription_code:
            query = query.filter(Subscription.subscription_code == subscription_code)
        if city_code:
            query = query.outerjoin(
                CustomerInstallAddress,
                CustomerInstallAddress.id == Subscription.install_address_id,
            ).filter(CustomerInstallAddress.city_code == city_code)
    if customer_name:
        query = query.join(Customer, Customer.id == Ticket.customer_id).filter(
            Customer.full_name.like(f"%{customer_name}%")
        )
    tickets = query.order_by(Ticket.created_at.desc()).all()

    customer_ids = {t.customer_id for t in tickets}
    customers = (
        {c.id: c for c in db.query(Customer).filter(Customer.id.in_(customer_ids)).all()}
        if customer_ids else {}
    )
    subscription_ids = {t.subscription_id for t in tickets if t.subscription_id}
    subscriptions = (
        {s.id: s for s in db.query(Subscription).filter(Subscription.id.in_(subscription_ids)).all()}
        if subscription_ids else {}
    )
    address_ids = {s.install_address_id for s in subscriptions.values() if s.install_address_id}
    addresses = (
        {a.id: a for a in db.query(CustomerInstallAddress).filter(CustomerInstallAddress.id.in_(address_ids)).all()}
        if address_ids else {}
    )

    rows = []
    for t in tickets:
        subscription = subscriptions.get(t.subscription_id)
        addr = addresses.get(subscription.install_address_id) if subscription and subscription.install_address_id else None
        customer = customers.get(t.customer_id)
        rows.append({
            "ticket_code": t.ticket_code,
            "type": t.ticket_type,
            "status": t.status,
            "installation_label": _installation_label(t.status),
            "subscription_code": subscription.subscription_code if subscription else "",
            "customer_name": customer.full_name if customer else "",
            "city_code": addr.city_code if addr else "",
            "technician_employee_id": t.assigned_technician_id,
            "materials_status": t.materials_status or "NOT_REQUESTED",
        })
    return rows


@app.get("/api/v1/tickets/{ticket_code}")
async def get_ticket(
    ticket_code: str,
    user: dict = Depends(require_roles("CUSTOMER", "CS_AGENT", "CRM_MANAGER", "TECHNICIAN", "DIRECTOR")),
    db: Session = Depends(get_db),
):
    ticket = db.query(Ticket).filter_by(ticket_code=ticket_code).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Tiket tidak ditemukan")
    if user.get("role") == "CUSTOMER":
        own = db.query(Customer).filter_by(customer_code=user.get("sub")).first()
        if not own or own.id != ticket.customer_id:
            raise HTTPException(status_code=403, detail="Tiket bukan milik akun ini")
    return await _ticket_detail_payload(db, ticket)


@app.post("/api/v1/tickets/{ticket_code}/assign")
async def assign_ticket(
    ticket_code: str,
    body: TicketAssignRequest,
    user: dict = Depends(require_roles("CRM_MANAGER", "DIRECTOR")),
    db: Session = Depends(get_db),
):
    ticket = db.query(Ticket).filter_by(ticket_code=ticket_code).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Tiket tidak ditemukan")
    MACHINES["TICKET"].assert_transition(ticket.status, "ASSIGNED")

    subscription = _subscription_of(db, ticket)
    addr = _address_for(db, subscription, ticket.customer_id)
    ticket.assigned_technician_id = body.technician_employee_id
    ticket.status = "ASSIGNED"
    ticket.assigned_at = _now_wib()
    ticket.assigned_by = str(user.get("sub") or "crm")[:40]

    payload = {
        "ticket_code": ticket.ticket_code,
        "subscription_code": subscription.subscription_code if subscription else "",
        "technician_employee_id": ticket.assigned_technician_id,
        "assigned_by": ticket.assigned_by,
        "city_code": addr.city_code if addr else "",
        "assigned_at": now_wib_iso(),
    }
    _enqueue_event(db, "ticket.assigned", ticket.ticket_code, payload)
    db.commit()

    await publish_event("ticket.assigned", "crm", ticket.ticket_code, payload)
    return {
        "ticket_code": ticket.ticket_code,
        "status": ticket.status,
        "technician_employee_id": ticket.assigned_technician_id,
    }


@app.post("/api/v1/tickets/{ticket_code}/start")
def start_ticket(
    ticket_code: str,
    user: dict = Depends(require_roles("TECHNICIAN")),
    db: Session = Depends(get_db),
):
    ticket = db.query(Ticket).filter_by(ticket_code=ticket_code).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Tiket tidak ditemukan")
    _assert_assigned_technician(ticket, user)
    MACHINES["TICKET"].assert_transition(ticket.status, "IN_PROGRESS")
    ticket.status = "IN_PROGRESS"
    db.commit()
    return {"ticket_code": ticket.ticket_code, "status": ticket.status}


@app.post("/api/v1/tickets/{ticket_code}/photos", status_code=201)
async def upload_ticket_photo(
    ticket_code: str,
    request: Request,
    user: dict = Depends(require_roles("TECHNICIAN")),
    db: Session = Depends(get_db),
):
    ticket = db.query(Ticket).filter_by(ticket_code=ticket_code).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Tiket tidak ditemukan")
    _assert_assigned_technician(ticket, user)

    photo_path = None
    if "multipart/form-data" in request.headers.get("content-type", ""):
        try:
            form = await request.form()
        except Exception:
            form = None
        upload = form.get("file") if form is not None else None
        filename = getattr(upload, "filename", None) if upload is not None else None
        if filename:
            photo_path = f"uploads/{ticket.ticket_code}/{filename}"
    else:
        try:
            body = await request.json()
        except ValueError:
            body = {}
        if isinstance(body, dict) and body.get("photo_path"):
            photo_path = str(body["photo_path"])

    ticket.photo_count = (ticket.photo_count or 0) + 1
    if not photo_path:
        photo_path = f"uploads/{ticket.ticket_code}/{ticket.photo_count}.jpg"
    db.commit()
    return {"photo_path": photo_path, "photo_count": ticket.photo_count}


@app.post("/api/v1/tickets/{ticket_code}/items-report")
async def report_ticket_items(
    ticket_code: str,
    body: TicketItemsReportRequest,
    user: dict = Depends(require_roles("TECHNICIAN")),
    db: Session = Depends(get_db),
):
    ticket = db.query(Ticket).filter_by(ticket_code=ticket_code).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Tiket tidak ditemukan")
    _assert_assigned_technician(ticket, user)
    if not ticket.stock_request_no:
        raise HTTPException(
            status_code=409,
            detail="Permintaan barang (stock_request_no) belum diterima dari SCM",
        )

    payload = {
        "ticket_code": ticket.ticket_code,
        "stock_request_no": ticket.stock_request_no,
        "reported_by": str(user.get("sub") or ""),
        "lines": [line.model_dump(exclude_none=True) for line in body.lines],
        "reported_at": now_wib_iso(),
    }
    _enqueue_event(db, "ticket.items_reported", ticket.ticket_code, payload)
    db.commit()

    await publish_event("ticket.items_reported", "crm", ticket.ticket_code, payload)
    return {"ticket_code": ticket.ticket_code, "reported": True}


@app.post("/api/v1/tickets/{ticket_code}/resolve")
async def resolve_ticket(
    ticket_code: str,
    body: TicketResolveRequest,
    user: dict = Depends(require_roles("TECHNICIAN")),
    db: Session = Depends(get_db),
):
    ticket = db.query(Ticket).filter_by(ticket_code=ticket_code).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Tiket tidak ditemukan")
    _assert_assigned_technician(ticket, user)
    if (ticket.photo_count or 0) < 1:
        raise HTTPException(status_code=409, detail="Tiket belum memiliki foto bukti pengerjaan")
    MACHINES["TICKET"].assert_transition(ticket.status, "RESOLVED")

    subscription = _subscription_of(db, ticket)
    order = _order_of(db, subscription)
    customer = db.query(Customer).filter_by(id=ticket.customer_id).first()
    resolved_at = _now_wib()

    ticket.status = "RESOLVED"
    ticket.resolved_at = resolved_at
    ticket.site_profile = _site_profile_json(body.site_profile)
    ticket.resolution_notes = (body.resolution_notes or "").strip() or None

    addr = _address_for(db, subscription, ticket.customer_id)
    if addr:
        addr.latitude = body.site_profile.latitude
        addr.longitude = body.site_profile.longitude
        addr.site_condition_notes = body.site_profile.site_condition_notes

    if order and MACHINES["ORDER"].can(order.status, "COMPLETED"):
        order.status = "COMPLETED"

    activation_payload = None
    if subscription and MACHINES["SUBSCRIPTION"].can(subscription.status, "ACTIVE"):
        subscription.status = "ACTIVE"
        subscription.activated_at = resolved_at
        if order:
            activation_payload = {
                "subscription_code": subscription.subscription_code,
                "customer_code": customer.customer_code if customer else "",
                "order_no": order.order_no,
                "sku": subscription.sku,
                "business_line": order.business_line,
                "monthly_price": int(subscription.monthly_price),
                "activated_at": now_wib_iso(),
            }
            if order.referral_code:
                activation_payload["referral_code"] = order.referral_code

    resolved_payload = {
        "ticket_code": ticket.ticket_code,
        "type": ticket.ticket_type,
        "subscription_code": subscription.subscription_code if subscription else "",
        "technician_employee_id": ticket.assigned_technician_id or str(user.get("sub") or ""),
        "resolved_at": now_wib_iso(),
        "photo_count": ticket.photo_count or 0,
    }
    reconciled_payload = None
    if ticket.stock_request_no:
        reconciled_payload = {
            "ticket_code": ticket.ticket_code,
            "stock_request_no": ticket.stock_request_no,
            "ont_serial_number": body.site_profile.ont_serial_number,
            "cable_used_meters": None,
        }
        _enqueue_event(db, "kit.reconciled", ticket.ticket_code, reconciled_payload)
    _enqueue_event(db, "ticket.resolved", ticket.ticket_code, resolved_payload)
    if activation_payload:
        _enqueue_event(db, "subscription.activated", subscription.subscription_code, activation_payload)
    db.commit()

    await publish_event("ticket.resolved", "crm", ticket.ticket_code, resolved_payload)
    if activation_payload:
        await publish_event("subscription.activated", "crm", subscription.subscription_code, activation_payload)
    if reconciled_payload:
        await publish_event("kit.reconciled", "crm", ticket.ticket_code, reconciled_payload)
    return {
        "ticket_code": ticket.ticket_code,
        "status": ticket.status,
        "subscription_status": subscription.status if subscription else None,
    }


@app.post("/api/v1/tickets/{ticket_code}/rating", status_code=201)
async def rate_technician(
    ticket_code: str,
    body: TicketRatingRequest,
    user: dict = Depends(require_roles("CUSTOMER")),
    db: Session = Depends(get_db),
):
    ticket = db.query(Ticket).filter_by(ticket_code=ticket_code).first()
    if not ticket:
        raise HTTPException(status_code=404, detail="Tiket tidak ditemukan")
    customer = db.query(Customer).filter_by(customer_code=user.get("sub")).first()
    if not customer or customer.id != ticket.customer_id:
        raise HTTPException(status_code=403, detail="Tiket bukan milik akun ini")
    if ticket.status not in ("RESOLVED", "CLOSED"):
        raise HTTPException(status_code=409, detail="Rating hanya untuk tiket yang sudah selesai")
    if not ticket.assigned_technician_id:
        raise HTTPException(status_code=409, detail="Tiket belum memiliki teknisi")

    rating = db.query(TechnicianRating).filter_by(ticket_id=ticket.id).first()
    if rating:
        rating.rating_score = body.rating_score
        rating.rating_comment = body.rating_comment
    else:
        rating = TechnicianRating(
            ticket_id=ticket.id,
            work_order_id=None,
            customer_id=ticket.customer_id,
            technician_employee_id=ticket.assigned_technician_id,
            rating_score=body.rating_score,
            rating_comment=body.rating_comment,
        )
        db.add(rating)

    payload = {
        "ticket_code": ticket.ticket_code,
        "technician_employee_id": rating.technician_employee_id,
        "rating_score": body.rating_score,
        "rated_at": now_wib_iso(),
    }
    if body.rating_comment:
        payload["rating_comment"] = body.rating_comment
    _enqueue_event(db, "technician.rated", ticket.ticket_code, payload)
    db.commit()

    await publish_event("technician.rated", "crm", ticket.ticket_code, payload)
    return {"ticket_code": ticket.ticket_code, "rating_score": body.rating_score}


@app.get("/api/v1/technician/tickets")
async def list_my_tickets(
    user: dict = Depends(require_roles("TECHNICIAN")),
    db: Session = Depends(get_db),
):
    tickets = (
        db.query(Ticket)
        .filter(Ticket.assigned_technician_id == user.get("sub"))
        .order_by(Ticket.created_at.desc())
        .all()
    )
    customer_ids = {t.customer_id for t in tickets}
    customers = (
        {c.id: c for c in db.query(Customer).filter(Customer.id.in_(customer_ids)).all()}
        if customer_ids else {}
    )
    subscription_ids = {t.subscription_id for t in tickets if t.subscription_id}
    subscriptions = (
        {s.id: s for s in db.query(Subscription).filter(Subscription.id.in_(subscription_ids)).all()}
        if subscription_ids else {}
    )
    address_ids = {s.install_address_id for s in subscriptions.values() if s.install_address_id}
    addresses = (
        {a.id: a for a in db.query(CustomerInstallAddress).filter(CustomerInstallAddress.id.in_(address_ids)).all()}
        if address_ids else {}
    )

    kits: dict[str, list] = {}
    rows = []
    for t in tickets:
        subscription = subscriptions.get(t.subscription_id)
        addr = addresses.get(subscription.install_address_id) if subscription and subscription.install_address_id else None
        customer = customers.get(t.customer_id)
        if subscription:
            if subscription.sku not in kits:
                kits[subscription.sku] = await _fetch_required_items(subscription.sku)
            required_items = kits[subscription.sku]
        else:
            required_items = []
        rows.append({
            "ticket_code": t.ticket_code,
            "type": t.ticket_type,
            "status": t.status,
            "recipient_name": customer.full_name if customer else "",
            "install_address": _address_payload(addr),
            "materials_status": t.materials_status or "NOT_REQUESTED",
            "required_items": required_items,
            "issued_items": [],
        })
    return rows


@app.get("/api/v1/technicians/available")
async def list_available_technicians(
    ticket_code: Optional[str] = None,
    city_code: Optional[str] = None,
    user: dict = Depends(require_roles("CRM_MANAGER", "DIRECTOR")),
    db: Session = Depends(get_db),
):
    city = city_code
    if not city and ticket_code:
        ticket = db.query(Ticket).filter_by(ticket_code=ticket_code).first()
        if not ticket:
            raise HTTPException(status_code=404, detail="Tiket tidak ditemukan")
        addr = _address_for(db, _subscription_of(db, ticket), ticket.customer_id)
        city = addr.city_code if addr else None

    params = {"role": "TECHNICIAN"}
    if city:
        params["city_code"] = city
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(
                f"{settings.HRM_API_URL}/api/v1/employees/available",
                params=params,
                headers=service_headers("crm", ["employees:read", "employees:available"], correlation_id=ticket_code),
            )
    except Exception as exc:
        logger.warning("Gagal mengambil teknisi tersedia dari HRM: %s", exc)
        return []
    if response.status_code != 200:
        logger.warning("HRM menolak daftar teknisi tersedia dengan HTTP %s", response.status_code)
        return []
    data = response.json()
    return data if isinstance(data, list) else []


@app.post("/api/v1/work-orders/{work_order_id}/assign")
async def assign_work_order(
    work_order_id: str,
    body: WorkOrderAssignRequest,
    user: dict = Depends(require_roles("CRM_MANAGER", "CS_AGENT", "DIRECTOR")),
    db: Session = Depends(get_db),
):
    wo = db.query(WorkOrder).filter_by(id=work_order_id).first()
    if not wo:
        raise HTTPException(status_code=404, detail="Work order tidak ditemukan")
    if wo.installation_status == "COMPLETED":
        raise HTTPException(status_code=409, detail="Work order sudah selesai; teknisi tidak bisa diubah")
    wo.technician_employee_id = body.technician_employee_id
    wo.installation_status = "IN_PROGRESS"

    # Penugasan lewat work order lama tetap harus sampai ke tiket kontrak dan SCM/HRM,
    # kalau tidak SCM menampilkan "teknisi belum ditugaskan".
    ticket = _ticket_for_order(db, wo.order_id)
    subscription = _subscription_of(db, ticket) if ticket else None
    assigned_at = now_wib_iso()
    if ticket and ticket.status in ("OPEN", "ASSIGNED"):
        ticket.assigned_technician_id = body.technician_employee_id
        ticket.assigned_by = str(user.get("sub") or "")
        ticket.assigned_at = _now_wib()
        ticket.status = "ASSIGNED"
    db.commit()

    await publish_event("workorder.assigned", "crm", wo.work_order_code, {
        "work_order_code": wo.work_order_code,
        "technician_employee_id": body.technician_employee_id,
        **({"ticket_code": ticket.ticket_code} if ticket else {}),
    })
    if ticket and subscription:
        addr = _address_for(db, subscription, subscription.customer_id)
        await publish_event("ticket.assigned", "crm", ticket.ticket_code, {
            "ticket_code": ticket.ticket_code,
            "subscription_code": subscription.subscription_code,
            "technician_employee_id": body.technician_employee_id,
            "assigned_by": str(user.get("sub") or ""),
            "city_code": addr.city_code if addr else "",
            "assigned_at": assigned_at,
        })
    return {
        "work_order_code": wo.work_order_code,
        "ticket_code": ticket.ticket_code if ticket else None,
        "technician_employee_id": wo.technician_employee_id,
        "installation_status": wo.installation_status,
    }


@app.post("/api/v1/work-orders/{work_order_id}/complete")
async def update_work_order(
    work_order_id: str,
    body: WorkOrderUpdateRequest,
    user: dict = Depends(require_roles("TECHNICIAN", "CRM_MANAGER", "DIRECTOR")),
    db: Session = Depends(get_db),
):
    wo = db.query(WorkOrder).filter_by(id=work_order_id).first()
    if not wo:
        raise HTTPException(status_code=404, detail="Work order tidak ditemukan")
    wo.installation_status = body.installation_status
    wo.ont_serial_number = body.ont_serial_number or wo.ont_serial_number
    wo.cable_used_meters = body.cable_used_meters if body.cable_used_meters is not None else wo.cable_used_meters
    wo.signal_dbm = body.signal_dbm if body.signal_dbm is not None else wo.signal_dbm
    wo.speedtest_mbps = body.speedtest_mbps if body.speedtest_mbps is not None else wo.speedtest_mbps
    wo.site_condition_notes = body.site_condition_notes or wo.site_condition_notes
    if wo.install_address_id and body.site_condition_notes:
        addr = db.query(CustomerInstallAddress).filter_by(id=wo.install_address_id).first()
        if addr:
            addr.site_condition_notes = body.site_condition_notes
    ticket = _ticket_for_order(db, wo.order_id)
    subscription = _subscription_of(db, ticket) if ticket else None
    activated = False
    if body.installation_status == "COMPLETED":
        order = db.query(Order).filter_by(id=wo.order_id).first()
        if order:
            order.status = "COMPLETED"
        if ticket:
            ticket.assigned_technician_id = ticket.assigned_technician_id or wo.technician_employee_id
            if ticket.status not in ("RESOLVED", "CLOSED", "CANCELLED"):
                # Tiket bisa masih OPEN kalau work order diselesaikan tanpa penugasan tiket.
                for target in ("ASSIGNED", "IN_PROGRESS", "RESOLVED"):
                    if ticket.status == target:
                        continue
                    MACHINES["TICKET"].assert_transition(ticket.status, target)
                    ticket.status = target
            if ticket.status == "RESOLVED" and ticket.resolved_at is None:
                ticket.resolved_at = _now_wib()
                ticket.site_profile = json.dumps({
                    "ont_serial_number": wo.ont_serial_number,
                    "signal_dbm": float(wo.signal_dbm) if wo.signal_dbm is not None else None,
                    "speedtest_mbps": float(wo.speedtest_mbps) if wo.speedtest_mbps is not None else None,
                    "site_condition_notes": wo.site_condition_notes,
                })
        if subscription and subscription.status == "PENDING":
            subscription.status = "ACTIVE"
            subscription.activated_at = _now_wib()
            activated = True
    db.commit()

    resolved_at = now_wib_iso()
    if body.installation_status == "COMPLETED":
        await publish_event("kit.reconciled", "crm", wo.work_order_code, {
            "work_order_code": wo.work_order_code,
            "ont_serial_number": wo.ont_serial_number,
            "cable_used_meters": wo.cable_used_meters or 25,
            **({"ticket_code": ticket.ticket_code, "stock_request_no": ticket.stock_request_no}
               if ticket else {}),
        })
        if ticket:
            await publish_event("ticket.resolved", "crm", ticket.ticket_code, {
                "ticket_code": ticket.ticket_code,
                "type": ticket.ticket_type,
                "subscription_code": subscription.subscription_code if subscription else "",
                "technician_employee_id": ticket.assigned_technician_id or wo.technician_employee_id or "",
                "resolved_at": resolved_at,
                "photo_count": ticket.photo_count or 0,
            })
        if activated and subscription:
            order = db.query(Order).filter_by(id=subscription.order_id).first()
            await publish_event("subscription.activated", "crm", subscription.subscription_code, {
                "subscription_code": subscription.subscription_code,
                "customer_code": customer.customer_code if (customer := db.query(Customer).filter_by(id=subscription.customer_id).first()) else "",
                "order_no": order.order_no if order else "",
                "sku": subscription.sku,
                "business_line": order.business_line if order else "",
                "monthly_price": subscription.monthly_price,
                "activated_at": resolved_at,
            })
    return {"work_order_code": wo.work_order_code, "installation_status": wo.installation_status}


@app.post("/api/v1/ratings", status_code=201)
async def submit_technician_rating(
    body: TechnicianRatingRequest,
    user: dict = Depends(require_roles("CUSTOMER", *CRM_STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    wo = db.query(WorkOrder).filter_by(id=body.work_order_id).first()
    if not wo:
        raise HTTPException(status_code=404, detail="Work order tidak ditemukan")
    if not wo.technician_employee_id:
        raise HTTPException(status_code=409, detail="Work order belum memiliki teknisi")
    existing = db.query(TechnicianRating).filter_by(work_order_id=wo.id).first()
    if existing:
        existing.rating_score = body.rating_score
        existing.rating_comment = body.rating_comment
        db.commit()
        rating = existing
    else:
        order = db.query(Order).filter_by(id=wo.order_id).first()
        rating = TechnicianRating(
            work_order_id=wo.id,
            customer_id=order.customer_id,
            technician_employee_id=wo.technician_employee_id,
            rating_score=body.rating_score,
            rating_comment=body.rating_comment,
        )
        db.add(rating)
        db.commit()

    # Kontrak technician.rated memakai ticket_code dan rated_at; work_order_code ikut sebagai rujukan lama.
    ticket = _ticket_for_order(db, wo.order_id)
    payload = {
        "work_order_code": wo.work_order_code,
        "technician_employee_id": rating.technician_employee_id,
        "rating_score": body.rating_score,
        "rated_at": now_wib_iso(),
    }
    if ticket:
        payload["ticket_code"] = ticket.ticket_code
    if body.rating_comment:
        payload["rating_comment"] = body.rating_comment
    await publish_event("technician.rated", "crm", payload.get("ticket_code", wo.work_order_code), payload)
    return {"status": "recorded", "rating_score": body.rating_score}


@app.get("/api/v1/dashboard/summary")
def crm_dashboard_summary(
    user: dict = Depends(require_roles(*CRM_STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    is_technician = user.get("role") == "TECHNICIAN"
    if is_technician:
        # Dashboard teknisi hanya menampilkan pekerjaan yang ditugaskan kepadanya.
        orders = []
        wos = (
            db.query(WorkOrder)
            .filter(WorkOrder.technician_employee_id == user.get("sub"))
            .order_by(WorkOrder.created_at.desc())
            .limit(25)
            .all()
        )
        tickets = (
            db.query(Ticket)
            .filter(Ticket.assigned_technician_id == user.get("sub"))
            .order_by(Ticket.created_at.desc())
            .limit(25)
            .all()
        )
        campaigns = []
    else:
        orders = db.query(Order).order_by(Order.created_at.desc()).limit(25).all()
        wos = db.query(WorkOrder).order_by(WorkOrder.created_at.desc()).limit(25).all()
        tickets = db.query(Ticket).order_by(Ticket.created_at.desc()).limit(25).all()
        campaigns = db.query(Campaign).all()
    ratings = db.query(TechnicianRating).all()
    customers = {c.id: c for c in db.query(Customer).all()}
    addresses = {a.id: a for a in db.query(CustomerInstallAddress).all()}
    orders_map = {o.id: o for o in orders}
    ratings_by_wo = {r.work_order_id: r for r in ratings}

    return {
        "kpis": {
            "total_customers": db.query(Customer).count(),
            "active_subscriptions": db.query(Subscription).filter_by(status="ACTIVE").count(),
            "pending_work_orders": db.query(WorkOrder).filter(WorkOrder.installation_status != "COMPLETED").count(),
            "open_tickets": db.query(Ticket).filter(Ticket.status != "CLOSED").count(),
            "avg_technician_rating": round(sum(r.rating_score for r in ratings) / len(ratings), 2) if ratings else 0,
        },
        "campaigns": [
            {"campaign_code": c.campaign_code, "name": c.name, "channel": c.channel, "is_active": c.is_active}
            for c in campaigns
        ],
        "orders": [
            {
                "id": o.id,
                "order_no": o.order_no,
                "customer_code": customers[o.customer_id].customer_code if o.customer_id in customers else "-",
                "customer_name": customers[o.customer_id].full_name if o.customer_id in customers else "-",
                "city_code": addresses[o.install_address_id].city_code if o.install_address_id in addresses else "BDG",
                "install_address": addresses[o.install_address_id].install_address if o.install_address_id in addresses else "-",
                "sku": o.sku,
                "business_line": o.business_line,
                "referral_code": o.referral_code,
                "subtotal": o.subtotal,
                "status": o.status,
            }
            for o in orders
        ],
        "work_orders": [
            {
                "id": w.id,
                "work_order_code": w.work_order_code,
                "order_no": orders_map[w.order_id].order_no if w.order_id in orders_map else "-",
                "sku": orders_map[w.order_id].sku if w.order_id in orders_map else "HOME-50",
                "customer_name": customers[orders_map[w.order_id].customer_id].full_name if w.order_id in orders_map and orders_map[w.order_id].customer_id in customers else "-",
                "technician_employee_id": w.technician_employee_id,
                "installation_status": w.installation_status,
                "city_code": addresses[w.install_address_id].city_code if w.install_address_id in addresses else "BDG",
                "install_address": addresses[w.install_address_id].install_address if w.install_address_id in addresses else "-",
                "ont_serial_number": w.ont_serial_number,
                "cable_used_meters": w.cable_used_meters,
                "signal_dbm": float(w.signal_dbm) if w.signal_dbm else None,
                "speedtest_mbps": float(w.speedtest_mbps) if w.speedtest_mbps else None,
                "site_condition_notes": w.site_condition_notes,
                "rating_score": ratings_by_wo[w.id].rating_score if w.id in ratings_by_wo else None,
            }
            for w in wos
        ],
        "tickets": [
            {
                "ticket_code": t.ticket_code,
                "type": t.ticket_type,
                "customer_code": customers[t.customer_id].customer_code if t.customer_id in customers else "-",
                "customer_name": customers[t.customer_id].full_name if t.customer_id in customers else "-",
                "customer_email": customers[t.customer_id].email if t.customer_id in customers else "-",
                "priority": t.priority,
                "subject": t.subject,
                "description": t.description,
                "status": t.status,
                "assigned_technician_id": t.assigned_technician_id,
            }
            for t in tickets
        ],
    }


@app.post("/internal/events")
async def receive_event(
    request: Request,
    x_telconusa_signature: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    raw_body = await request.body()
    if not verify_signature(raw_body, x_telconusa_signature):
        raise HTTPException(status_code=401, detail="Invalid event HMAC signature")
    event = json.loads(raw_body.decode("utf-8"))
    event_id = event.get("event_id", str(uuid.uuid4()))
    if db.query(ProcessedEvent).filter_by(event_id=event_id).first():
        return {"status": "duplicate_ignored"}

    event_type = event.get("event_type")
    data = event.get("data", {})
    outbound: list[tuple[str, str, dict]] = []

    if event_type in ("invoice.issued", "invoice.paid"):
        order = db.query(Order).filter_by(order_no=data.get("order_no")).first()
        if order:
            _move_order(order, "PAID" if event_type == "invoice.paid" else "AWAITING_PAYMENT")
            if event_type == "invoice.paid":
                subscription = db.query(Subscription).filter_by(order_id=order.id).first()
                customer = db.query(Customer).filter_by(id=order.customer_id).first()
                if subscription and customer:
                    payload = await _create_installation_ticket(db, order, subscription, customer)
                    if payload:
                        outbound.append(("ticket.created", payload["ticket_code"], payload))
                else:
                    logger.warning("invoice.paid %s: langganan atau pelanggan tidak ditemukan", order.order_no)
    elif event_type in ("stockrequest.ready", "stockrequest.pending"):
        status = "PENDING_STOCK" if event_type == "stockrequest.pending" else "READY_TO_ISSUE"
        _apply_materials_status(db, data, status)
    elif event_type == "stock.issued":
        _apply_materials_status(db, data, "ISSUED")
    elif event_type == "stock.returned":
        _apply_materials_status(db, data, "RETURNED")
    elif event_type == "stockrequest.cancelled":
        _apply_materials_status(db, data, "CANCELLED")

    db.add(ProcessedEvent(event_id=event_id, event_type=event_type or "unknown"))
    db.commit()
    for event_name, correlation_id, payload in outbound:
        await publish_event(event_name, "crm", correlation_id, payload)
    return {"status": "processed", "event_id": event_id}
