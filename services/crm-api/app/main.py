import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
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
from shared.event_receiver import create_events_router
from shared.ids import next_code
from shared.outbox import enqueue_event, run_relay
from shared.schemas import HealthResponse, now_wib_iso
from shared.service_auth import require_service, service_headers
from shared.transitions import MACHINES

from app.database import SessionLocal, get_db
from app.models import (
    CatalogProduct,
    CoverageArea,
    Customer,
    CustomerInstallAddress,
    DeadLetterEvent,
    IdCounter,
    Order,
    OutboxEvent,
    ProcessedEvent,
    SiteProfile,
    Subscription,
    TechnicianRating,
    Ticket,
)

UPLOAD_ROOT = Path(os.getenv("CRM_UPLOAD_DIR", "uploads"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    relay_task = asyncio.create_task(run_relay(SessionLocal, OutboxEvent, DeadLetterEvent))
    try:
        yield
    finally:
        relay_task.cancel()
        try:
            await relay_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="TelcoNusa CRM API",
    version="3.0.0",
    description="Divisi CRM — Storefront Personal, Langganan, Order + Referral, Tiket Lapangan, Profil Lokasi, Rating Teknisi.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _now_wib_dt() -> datetime:
    return datetime.now(timezone(timedelta(hours=7))).replace(tzinfo=None)


def _installation_label(ticket_status: str | None) -> str:
    if ticket_status in ("RESOLVED", "CLOSED"):
        return "Selesai"
    if ticket_status in ("ASSIGNED", "IN_PROGRESS", "REOPENED"):
        return "Sedang diproses"
    return "Menunggu penugasan"


def _load_json_list(raw: str | None) -> list[Any]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else []
    except ValueError:
        return []


def _next_customer_code(db: Session) -> str:
    return next_code(db, IdCounter, "CUS", "CUS-{n:06d}")


def _next_address_code(db: Session) -> str:
    return next_code(db, IdCounter, "ADR", "ADR-{n:06d}")


def _next_order_no(db: Session) -> str:
    return next_code(db, IdCounter, "ORD-2026", "ORD-2026-{n:06d}")


def _next_subscription_code(db: Session) -> str:
    return next_code(db, IdCounter, "SUB", "SUB-{n:06d}")


def _next_ticket_code(db: Session) -> str:
    return next_code(db, IdCounter, "TKT", "TKT-{n:06d}")


async def _fetch_package_kit(sku: str, correlation_id: str) -> list[dict[str, Any]]:
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            r = await client.get(
                f"{settings.SCM_API_URL}/api/v1/package-kits/{sku}",
                headers=service_headers("crm", ["packagekits:read"], correlation_id=correlation_id),
            )
            if r.status_code == 200:
                data = r.json()
                items = data.get("items") or data.get("required_items") or []
                return items if isinstance(items, list) else []
    except httpx.HTTPError:
        pass
    return []


async def _validate_referral(referral_code: str, correlation_id: str) -> str | None:
    async with httpx.AsyncClient(timeout=3.0) as client:
        r = await client.get(
            f"{settings.HRM_API_URL}/api/v1/referrals/{referral_code}",
            headers=service_headers("crm", ["referrals:read"], correlation_id=correlation_id),
        )
    if r.status_code == 404:
        raise HTTPException(status_code=404, detail=f"Kode referral {referral_code} tidak ditemukan")
    if r.status_code != 200:
        raise HTTPException(status_code=502, detail="Gagal memvalidasi kode referral ke HRM")
    data = r.json()
    if data.get("is_active") is False:
        raise HTTPException(status_code=409, detail=f"Kode referral {referral_code} tidak aktif")
    return data.get("employee_code")


class CustomerRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=120)
    whatsapp_number: str = Field(..., min_length=8, max_length=20)
    password: str = Field(..., min_length=6, max_length=128)
    nik_or_npwp: Optional[str] = None


class CustomerLoginRequest(BaseModel):
    email: str
    password: str


class RecipientInput(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    whatsapp: str = Field(..., min_length=8, max_length=20)
    email: Optional[str] = None


class InstallAddressInput(BaseModel):
    address: str = Field(..., min_length=5)
    city_code: str = Field(..., pattern="^(JKT|BDG|SBY)$")
    postal_code: str = Field(..., min_length=3, max_length=10)


class OrderCreateRequest(BaseModel):
    recipient: RecipientInput
    install_address: InstallAddressInput
    sku: str
    referral_code: Optional[str] = None


class TicketCreateRequest(BaseModel):
    subscription_code: Optional[str] = None
    type: str = Field(default="COMPLAINT", pattern="^(MAINTENANCE|COMPLAINT)$")
    priority: Optional[str] = Field(default="P2", pattern="^P[1-4]$")
    subject: str = Field(..., min_length=3, max_length=160)
    description: str = Field(..., min_length=3)


class TicketAssignRequest(BaseModel):
    technician_employee_id: str


class ItemReportLine(BaseModel):
    item_sku: str
    used: int = Field(..., ge=0)
    returned: int = Field(..., ge=0)
    serial_numbers_installed: Optional[list[str]] = None


class TicketItemsReportRequest(BaseModel):
    lines: list[ItemReportLine] = Field(..., min_length=1)


class SiteProfileInput(BaseModel):
    latitude: float
    longitude: float
    ont_serial_number: str = Field(..., min_length=1, max_length=40)
    signal_dbm: float
    speedtest_mbps: float
    site_condition_notes: str = Field(..., min_length=1)


class TicketResolveRequest(BaseModel):
    site_profile: SiteProfileInput
    resolution_notes: Optional[str] = None


class TicketRatingRequest(BaseModel):
    rating_score: int = Field(..., ge=1, le=5)
    rating_comment: Optional[str] = None


class PublicSupportRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=120)
    whatsapp_number: Optional[str] = None
    priority: str = Field(default="P3", pattern="^P[1-4]$")
    subject: str = Field(..., min_length=3, max_length=160)
    description: str = Field(..., min_length=5)


@app.get("/health", response_model=HealthResponse)
def health():
    return HealthResponse(service="crm-api", transport=settings.EVENT_TRANSPORT, timestamp=now_wib_iso())


@app.get("/api/v1/catalog")
def list_catalog(business_line: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(CatalogProduct).filter(CatalogProduct.is_active == True)
    if business_line:
        q = q.filter(CatalogProduct.business_line == business_line.upper())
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
        for p in q.all()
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
async def create_order(
    body: OrderCreateRequest,
    user: dict = Depends(require_roles("CUSTOMER")),
    db: Session = Depends(get_db),
):
    cust = db.query(Customer).filter_by(customer_code=user.get("sub")).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Profil pelanggan tidak ditemukan")

    product = db.query(CatalogProduct).filter_by(sku=body.sku, is_active=True).first()
    if not product:
        raise HTTPException(status_code=404, detail=f"SKU {body.sku} tidak ditemukan")

    postal = body.install_address.postal_code.strip()
    if product.business_line in ("HOME", "B2B"):
        area = db.query(CoverageArea).filter_by(postal_code=postal, is_covered=True).first()
        if not area:
            raise HTTPException(status_code=409, detail=f"Kode pos {postal} belum tercakup layanan fiber")

    order_no = _next_order_no(db)
    cleaned_ref = body.referral_code.strip() if body.referral_code and body.referral_code.strip() else None
    sales_emp_id = await _validate_referral(cleaned_ref, order_no) if cleaned_ref else None

    addr_code = _next_address_code(db)
    addr = CustomerInstallAddress(
        address_code=addr_code,
        customer_id=cust.id,
        label=f"Alamat {body.install_address.city_code} #{addr_code[-3:]}",
        install_address=body.install_address.address.strip(),
        city_code=body.install_address.city_code,
        postal_code=postal,
    )
    db.add(addr)
    db.flush()

    install_fee = 150000 if product.business_line == "HOME" else 0
    subtotal = int(product.unit_price) + install_fee

    order = Order(
        order_no=order_no,
        customer_id=cust.id,
        install_address_id=addr.id,
        sku=product.sku,
        business_line=product.business_line,
        sales_employee_id=sales_emp_id,
        referral_code=cleaned_ref,
        subtotal=subtotal,
        status="SUBMITTED",
    )
    db.add(order)
    db.flush()

    sub_code = _next_subscription_code(db)
    sub = Subscription(
        subscription_code=sub_code,
        order_id=order.id,
        customer_id=cust.id,
        install_address_id=addr.id,
        sku=product.sku,
        monthly_price=int(product.unit_price),
        recipient_name=body.recipient.name.strip(),
        recipient_whatsapp=body.recipient.whatsapp.strip(),
        recipient_email=body.recipient.email.strip() if body.recipient.email else None,
        status="PENDING",
    )
    db.add(sub)

    items = [{"sku": product.sku, "qty": 1, "unit_price": int(product.unit_price), "discount": 0}]
    if install_fee > 0:
        items.append({"sku": "SVC-INST-H", "qty": 1, "unit_price": install_fee, "discount": 0})

    enqueue_event(
        db,
        OutboxEvent,
        "invoice.requested",
        order_no,
        {
            "order_no": order_no,
            "subscription_code": sub_code,
            "customer_code": cust.customer_code,
            "business_line": product.business_line,
            "payer": {
                "name": cust.full_name,
                "whatsapp": cust.whatsapp_number,
                "email": cust.email,
            },
            "recipient": {
                "name": sub.recipient_name,
                "whatsapp": sub.recipient_whatsapp,
                "email": sub.recipient_email,
            },
            "install_address": {
                "address_code": addr.address_code,
                "address": addr.install_address,
                "city_code": addr.city_code,
                "postal_code": addr.postal_code,
            },
            "items": items,
            "subtotal": subtotal,
            "monthly_price": int(product.unit_price),
            "currency": "IDR",
            "referral_code": cleaned_ref,
            "sales_employee_id": sales_emp_id,
        },
        source="crm",
    )

    if cleaned_ref and sales_emp_id:
        enqueue_event(
            db,
            OutboxEvent,
            "referral.used",
            order_no,
            {
                "referral_code": cleaned_ref,
                "order_no": order_no,
                "subscription_code": sub_code,
                "customer_code": cust.customer_code,
                "sku": product.sku,
                "sales_employee_id": sales_emp_id,
            },
            source="crm",
        )

    db.commit()
    return {
        "order_no": order_no,
        "subscription_code": sub_code,
        "status": "SUBMITTED",
        "subtotal": subtotal,
        "tax_amount": round(subtotal * settings.PPN_RATE),
        "estimated_total_with_ppn": round(subtotal * (1 + settings.PPN_RATE)),
    }


@app.get("/api/v1/orders/{order_no}")
def get_order_for_service(
    order_no: str,
    _svc: dict = Depends(require_service("orders:read")),
    db: Session = Depends(get_db),
):
    order = db.query(Order).filter_by(order_no=order_no).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    cust = db.query(Customer).filter_by(id=order.customer_id).first()
    sub = db.query(Subscription).filter_by(order_id=order.id).first()
    return {
        "order_no": order.order_no,
        "customer_code": cust.customer_code if cust else "",
        "subscription_code": sub.subscription_code if sub else "",
        "status": order.status,
        "sku": order.sku,
        "business_line": order.business_line,
        "subtotal": order.subtotal,
    }


@app.get("/api/v1/portal/me")
async def get_customer_portal(
    user: dict = Depends(require_roles("CUSTOMER")),
    db: Session = Depends(get_db),
):
    cust = db.query(Customer).filter_by(customer_code=user.get("sub")).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Profil pelanggan tidak ditemukan")

    addresses = {a.id: a for a in db.query(CustomerInstallAddress).filter_by(customer_id=cust.id).all()}
    orders = db.query(Order).filter_by(customer_id=cust.id).order_by(Order.created_at.desc()).all()
    subs = db.query(Subscription).filter_by(customer_id=cust.id).all()
    tickets = db.query(Ticket).filter_by(customer_id=cust.id).order_by(Ticket.created_at.desc()).all()
    ratings = {r.ticket_id: r for r in db.query(TechnicianRating).filter_by(customer_id=cust.id).all()}

    ticket_by_sub: dict[str, Ticket] = {}
    for t in tickets:
        if t.subscription_id and t.subscription_id not in ticket_by_sub:
            ticket_by_sub[t.subscription_id] = t

    invoices: list[dict] = []
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            r = await client.get(
                f"{settings.FINANCE_API_URL}/api/v1/customers/{cust.customer_code}/invoices",
                headers=service_headers("crm", ["invoices:read"], correlation_id=cust.customer_code),
            )
            if r.status_code == 200:
                invoices = r.json()
    except httpx.HTTPError:
        pass

    return {
        "customer": {
            "customer_code": cust.customer_code,
            "full_name": cust.full_name,
            "email": cust.email,
            "whatsapp_number": cust.whatsapp_number,
        },
        "subscriptions": [
            {
                "subscription_code": s.subscription_code,
                "sku": s.sku,
                "status": s.status,
                "monthly_price": s.monthly_price,
                "installation_label": "Selesai"
                if s.status == "ACTIVE"
                else _installation_label(ticket_by_sub[s.id].status if s.id in ticket_by_sub else None),
                "recipient_name": s.recipient_name or cust.full_name,
                "install_address": addresses[s.install_address_id].install_address if s.install_address_id in addresses else "-",
            }
            for s in subs
        ],
        "orders": [
            {
                "order_no": o.order_no,
                "sku": o.sku,
                "status": o.status,
                "subtotal": o.subtotal,
            }
            for o in orders
        ],
        "tickets": [
            {
                "ticket_code": t.ticket_code,
                "type": t.type,
                "status": t.status,
                "installation_label": _installation_label(t.status),
                "materials_status": t.materials_status,
                "technician_employee_id": t.technician_employee_id,
                "technician_name": t.technician_employee_id or "",
                "rating_score": ratings[t.id].rating_score if t.id in ratings else None,
            }
            for t in tickets
        ],
        "invoices": invoices,
    }


@app.post("/api/v1/tickets", status_code=201)
async def create_ticket(
    body: TicketCreateRequest,
    user: dict = Depends(require_roles("CUSTOMER", "CS_AGENT", "CRM_MANAGER")),
    db: Session = Depends(get_db),
):
    sub = None
    if body.subscription_code:
        sub = db.query(Subscription).filter_by(subscription_code=body.subscription_code).first()
        if not sub:
            raise HTTPException(status_code=404, detail="Langganan tidak ditemukan")
        cust = db.query(Customer).filter_by(id=sub.customer_id).first()
        if not cust:
            raise HTTPException(status_code=404, detail="Pelanggan tidak ditemukan")
        if user.get("role") == "CUSTOMER" and cust.customer_code != user.get("sub"):
            raise HTTPException(status_code=403, detail="Anda tidak berhak membuat tiket untuk langganan ini")
    else:
        if user.get("role") != "CUSTOMER":
            raise HTTPException(status_code=422, detail="subscription_code wajib diisi oleh staf")
        cust = db.query(Customer).filter_by(customer_code=user.get("sub")).first()
        if not cust:
            raise HTTPException(status_code=404, detail="Pelanggan tidak ditemukan")
        sub = db.query(Subscription).filter_by(customer_id=cust.id).first()

    t_code = _next_ticket_code(db)
    required_items = await _fetch_package_kit(sub.sku, t_code) if (body.type == "MAINTENANCE" and sub) else []
    addr = db.query(CustomerInstallAddress).filter_by(id=sub.install_address_id).first() if (sub and sub.install_address_id) else None

    t = Ticket(
        ticket_code=t_code,
        customer_id=cust.id,
        subscription_id=sub.id if sub else None,
        install_address_id=sub.install_address_id if sub else None,
        type=body.type,
        priority=body.priority or "P2",
        subject=body.subject.strip()[:160],
        description=body.description.strip(),
        status="OPEN",
        materials_status="REQUESTED" if required_items else "NOT_REQUESTED",
        required_items_json=json.dumps(required_items),
    )
    db.add(t)

    enqueue_event(
        db,
        OutboxEvent,
        "ticket.created",
        t_code,
        {
            "ticket_code": t_code,
            "type": body.type,
            "subscription_code": sub.subscription_code if sub else "",
            "customer_code": cust.customer_code,
            "install_address": {
                "address_code": addr.address_code if addr else "",
                "address": addr.install_address if addr else "",
                "city_code": addr.city_code if addr else "BDG",
                "postal_code": addr.postal_code if addr else "",
            },
            "recipient": {
                "name": (sub.recipient_name if sub and sub.recipient_name else cust.full_name),
                "whatsapp": (sub.recipient_whatsapp if sub and sub.recipient_whatsapp else cust.whatsapp_number),
                "email": (sub.recipient_email if sub else cust.email),
            },
            "required_items": required_items,
        },
        source="crm",
    )
    db.commit()
    return {"ticket_code": t.ticket_code, "status": t.status, "type": t.type}


@app.get("/api/v1/tickets")
def list_tickets(
    status: Optional[str] = None,
    _user: dict = Depends(require_roles("DIRECTOR", "CRM_MANAGER", "CS_AGENT")),
    db: Session = Depends(get_db),
):
    q = db.query(Ticket).order_by(Ticket.created_at.desc())
    if status:
        q = q.filter(Ticket.status == status)
    tickets = q.all()
    customers = {c.id: c for c in db.query(Customer).all()}
    subs = {s.id: s for s in db.query(Subscription).all()}
    addrs = {a.id: a for a in db.query(CustomerInstallAddress).all()}

    return [
        {
            "ticket_code": t.ticket_code,
            "type": t.type,
            "status": t.status,
            "installation_label": _installation_label(t.status),
            "subscription_code": subs[t.subscription_id].subscription_code if t.subscription_id in subs else "-",
            "customer_name": customers[t.customer_id].full_name if t.customer_id in customers else "-",
            "city_code": addrs[t.install_address_id].city_code if t.install_address_id in addrs else "BDG",
            "technician_employee_id": t.technician_employee_id,
            "materials_status": t.materials_status,
        }
        for t in tickets
    ]


@app.get("/api/v1/tickets/{ticket_code}")
def get_ticket_detail(
    ticket_code: str,
    user: dict = Depends(require_roles("CUSTOMER", "CS_AGENT", "CRM_MANAGER", "TECHNICIAN", "DIRECTOR")),
    db: Session = Depends(get_db),
):
    t = db.query(Ticket).filter_by(ticket_code=ticket_code).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tiket tidak ditemukan")
    cust = db.query(Customer).filter_by(id=t.customer_id).first()
    if user.get("role") == "CUSTOMER" and (not cust or cust.customer_code != user.get("sub")):
        raise HTTPException(status_code=403, detail="Anda tidak berhak mengakses tiket ini")
    if user.get("role") == "TECHNICIAN" and t.technician_employee_id != user.get("sub"):
        raise HTTPException(status_code=403, detail="Tiket ini bukan tugas Anda")

    sub = db.query(Subscription).filter_by(id=t.subscription_id).first() if t.subscription_id else None
    addr = db.query(CustomerInstallAddress).filter_by(id=t.install_address_id).first() if t.install_address_id else None
    sp = db.query(SiteProfile).filter_by(subscription_id=sub.id).first() if sub else None

    res: dict[str, Any] = {
        "ticket_code": t.ticket_code,
        "type": t.type,
        "status": t.status,
        "installation_label": _installation_label(t.status),
        "subscription_code": sub.subscription_code if sub else "-",
        "customer_name": cust.full_name if cust else "-",
        "city_code": addr.city_code if addr else "BDG",
        "technician_employee_id": t.technician_employee_id,
        "materials_status": t.materials_status,
        "recipient": {
            "name": (sub.recipient_name if sub and sub.recipient_name else (cust.full_name if cust else "-")),
            "whatsapp": (sub.recipient_whatsapp if sub and sub.recipient_whatsapp else (cust.whatsapp_number if cust else "-")),
            "email": (sub.recipient_email if sub else (cust.email if cust else None)),
        },
        "install_address": {
            "address_code": addr.address_code if addr else "",
            "address": addr.install_address if addr else "",
            "city_code": addr.city_code if addr else "BDG",
            "postal_code": addr.postal_code if addr else "",
        },
        "required_items": _load_json_list(t.required_items_json),
        "issued_items": _load_json_list(t.issued_items_json),
        "photos": _load_json_list(t.photos_json),
    }
    if sp:
        res["site_profile"] = {
            "latitude": float(sp.latitude),
            "longitude": float(sp.longitude),
            "ont_serial_number": sp.ont_serial_number,
            "signal_dbm": float(sp.signal_dbm),
            "speedtest_mbps": float(sp.speedtest_mbps),
            "site_condition_notes": sp.site_condition_notes,
        }
    return res


@app.get("/api/v1/technicians/available")
async def list_available_technicians(
    ticket_code: Optional[str] = None,
    _user: dict = Depends(require_roles("CRM_MANAGER", "DIRECTOR")),
    db: Session = Depends(get_db),
):
    city_filter = None
    if ticket_code:
        t = db.query(Ticket).filter_by(ticket_code=ticket_code).first()
        if t and t.install_address_id:
            addr = db.query(CustomerInstallAddress).filter_by(id=t.install_address_id).first()
            if addr:
                city_filter = addr.city_code

    params: dict[str, str] = {"role": "TECHNICIAN"}
    if city_filter:
        params["city_code"] = city_filter

    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            r = await client.get(
                f"{settings.HRM_API_URL}/api/v1/employees/available",
                params=params,
                headers=service_headers("crm", ["employees:read"], correlation_id=ticket_code or "tech-list"),
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Gagal menghubungi HRM: {exc}") from exc
    if r.status_code != 200:
        raise HTTPException(status_code=502, detail="Gagal mengambil daftar teknisi dari HRM")

    open_counts: dict[str, int] = {}
    for row in db.query(Ticket).filter(Ticket.status.in_(("ASSIGNED", "IN_PROGRESS", "REOPENED"))).all():
        if row.technician_employee_id:
            open_counts[row.technician_employee_id] = open_counts.get(row.technician_employee_id, 0) + 1

    techs = r.json()
    return [
        {
            "employee_code": emp["employee_code"],
            "full_name": emp["full_name"],
            "city_code": emp.get("city_code", "BDG"),
            "shift_name": emp.get("shift_name", "MORNING"),
            "open_tickets": open_counts.get(emp["employee_code"], 0),
            "kpi_score": float(emp.get("kpi_score", 0.0)),
        }
        for emp in techs
    ]


@app.post("/api/v1/tickets/{ticket_code}/assign")
def assign_ticket(
    ticket_code: str,
    body: TicketAssignRequest,
    user: dict = Depends(require_roles("CRM_MANAGER", "DIRECTOR")),
    db: Session = Depends(get_db),
):
    t = db.query(Ticket).filter_by(ticket_code=ticket_code).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tiket tidak ditemukan")

    MACHINES["TICKET"].assert_transition(t.status, "ASSIGNED")
    t.status = "ASSIGNED"
    t.technician_employee_id = body.technician_employee_id
    t.assigned_by = user.get("sub")
    t.assigned_at = _now_wib_dt()

    sub = db.query(Subscription).filter_by(id=t.subscription_id).first() if t.subscription_id else None
    addr = db.query(CustomerInstallAddress).filter_by(id=t.install_address_id).first() if t.install_address_id else None

    enqueue_event(
        db,
        OutboxEvent,
        "ticket.assigned",
        t.ticket_code,
        {
            "ticket_code": t.ticket_code,
            "subscription_code": sub.subscription_code if sub else "",
            "technician_employee_id": body.technician_employee_id,
            "assigned_by": user.get("sub"),
            "city_code": addr.city_code if addr else "BDG",
            "assigned_at": now_wib_iso(),
        },
        source="crm",
    )
    db.commit()
    return {
        "ticket_code": t.ticket_code,
        "status": t.status,
        "technician_employee_id": t.technician_employee_id,
    }


@app.get("/api/v1/technician/tickets")
def list_technician_tickets(
    user: dict = Depends(require_roles("TECHNICIAN")),
    db: Session = Depends(get_db),
):
    emp_code = user.get("sub")
    tickets = db.query(Ticket).filter_by(technician_employee_id=emp_code).order_by(Ticket.created_at.desc()).all()
    subs = {s.id: s for s in db.query(Subscription).all()}
    addrs = {a.id: a for a in db.query(CustomerInstallAddress).all()}
    custs = {c.id: c for c in db.query(Customer).all()}

    result = []
    for t in tickets:
        sub = subs.get(t.subscription_id) if t.subscription_id else None
        addr = addrs.get(t.install_address_id) if t.install_address_id else None
        cust = custs.get(t.customer_id)
        result.append({
            "ticket_code": t.ticket_code,
            "type": t.type,
            "status": t.status,
            "recipient_name": (sub.recipient_name if sub and sub.recipient_name else (cust.full_name if cust else "-")),
            "install_address": {
                "address_code": addr.address_code if addr else "",
                "address": addr.install_address if addr else "",
                "city_code": addr.city_code if addr else "BDG",
                "postal_code": addr.postal_code if addr else "",
            },
            "materials_status": t.materials_status,
            "required_items": _load_json_list(t.required_items_json),
            "issued_items": _load_json_list(t.issued_items_json),
            "photos": _load_json_list(t.photos_json),
            "items_reported": t.items_reported,
        })
    return result


@app.post("/api/v1/tickets/{ticket_code}/start")
def start_ticket(
    ticket_code: str,
    user: dict = Depends(require_roles("TECHNICIAN")),
    db: Session = Depends(get_db),
):
    t = db.query(Ticket).filter_by(ticket_code=ticket_code).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tiket tidak ditemukan")
    if t.technician_employee_id != user.get("sub"):
        raise HTTPException(status_code=403, detail="Tiket ini bukan tugas Anda")

    MACHINES["TICKET"].assert_transition(t.status, "IN_PROGRESS")
    t.status = "IN_PROGRESS"
    db.commit()
    return {"ticket_code": t.ticket_code, "status": t.status}


@app.post("/api/v1/tickets/{ticket_code}/photos", status_code=201)
async def upload_ticket_photo(
    ticket_code: str,
    file: UploadFile = File(...),
    user: dict = Depends(require_roles("TECHNICIAN")),
    db: Session = Depends(get_db),
):
    t = db.query(Ticket).filter_by(ticket_code=ticket_code).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tiket tidak ditemukan")
    if t.technician_employee_id != user.get("sub"):
        raise HTTPException(status_code=403, detail="Tiket ini bukan tugas Anda")

    photos = _load_json_list(t.photos_json)
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(file.filename or "photo.jpg").name)
    ticket_dir = UPLOAD_ROOT / t.ticket_code
    ticket_dir.mkdir(parents=True, exist_ok=True)
    idx = len(photos) + 1
    dest = ticket_dir / f"{idx}_{safe_name}"
    dest.write_bytes(await file.read())

    rel_path = f"uploads/{t.ticket_code}/{idx}_{safe_name}"
    photos.append(rel_path)
    t.photos_json = json.dumps(photos)
    db.commit()
    return {"photo_path": rel_path, "photo_count": len(photos)}


@app.post("/api/v1/tickets/{ticket_code}/items-report")
def report_ticket_items(
    ticket_code: str,
    body: TicketItemsReportRequest,
    user: dict = Depends(require_roles("TECHNICIAN")),
    db: Session = Depends(get_db),
):
    t = db.query(Ticket).filter_by(ticket_code=ticket_code).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tiket tidak ditemukan")
    if t.technician_employee_id != user.get("sub"):
        raise HTTPException(status_code=403, detail="Tiket ini bukan tugas Anda")

    t.items_reported = True
    lines_payload = []
    for line in body.lines:
        entry: dict[str, Any] = {
            "item_sku": line.item_sku,
            "used": line.used,
            "returned": line.returned,
        }
        if line.serial_numbers_installed:
            entry["serial_numbers_installed"] = line.serial_numbers_installed
        lines_payload.append(entry)

    enqueue_event(
        db,
        OutboxEvent,
        "ticket.items_reported",
        t.ticket_code,
        {
            "ticket_code": t.ticket_code,
            "stock_request_no": t.stock_request_no or "",
            "reported_by": user.get("sub"),
            "lines": lines_payload,
            "reported_at": now_wib_iso(),
        },
        source="crm",
    )
    db.commit()
    return {"ticket_code": t.ticket_code, "reported": True}


@app.post("/api/v1/tickets/{ticket_code}/resolve")
def resolve_ticket(
    ticket_code: str,
    body: TicketResolveRequest,
    user: dict = Depends(require_roles("TECHNICIAN")),
    db: Session = Depends(get_db),
):
    t = db.query(Ticket).filter_by(ticket_code=ticket_code).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tiket tidak ditemukan")
    if t.technician_employee_id != user.get("sub"):
        raise HTTPException(status_code=403, detail="Tiket ini bukan tugas Anda")

    photos = _load_json_list(t.photos_json)
    if len(photos) < 1:
        raise HTTPException(status_code=409, detail="Minimal 1 foto bukti pengerjaan wajib diunggah sebelum resolve")

    if t.order_id:
        order = db.query(Order).filter_by(id=t.order_id).first()
        if not order or order.status != "PAID":
            raise HTTPException(status_code=409, detail="Order belum berstatus PAID")

    MACHINES["TICKET"].assert_transition(t.status, "RESOLVED")
    t.status = "RESOLVED"
    t.resolution_notes = body.resolution_notes
    t.resolved_at = _now_wib_dt()
    resolved_iso = now_wib_iso()

    sp_in = body.site_profile
    sub = db.query(Subscription).filter_by(id=t.subscription_id).first() if t.subscription_id else None
    if t.install_address_id:
        addr = db.query(CustomerInstallAddress).filter_by(id=t.install_address_id).first()
        if addr:
            addr.latitude = sp_in.latitude
            addr.longitude = sp_in.longitude
            addr.site_condition_notes = sp_in.site_condition_notes

    if sub:
        existing_sp = db.query(SiteProfile).filter_by(subscription_id=sub.id).first()
        if existing_sp:
            existing_sp.latitude = sp_in.latitude
            existing_sp.longitude = sp_in.longitude
            existing_sp.ont_serial_number = sp_in.ont_serial_number
            existing_sp.signal_dbm = sp_in.signal_dbm
            existing_sp.speedtest_mbps = sp_in.speedtest_mbps
            existing_sp.site_condition_notes = sp_in.site_condition_notes
            existing_sp.recorded_by = user.get("sub")
            existing_sp.recorded_at = resolved_iso
        else:
            db.add(SiteProfile(
                subscription_id=sub.id,
                install_address_id=t.install_address_id,
                latitude=sp_in.latitude,
                longitude=sp_in.longitude,
                ont_serial_number=sp_in.ont_serial_number,
                signal_dbm=sp_in.signal_dbm,
                speedtest_mbps=sp_in.speedtest_mbps,
                site_condition_notes=sp_in.site_condition_notes,
                recorded_by=user.get("sub"),
                recorded_at=resolved_iso,
            ))

    sub_status = sub.status if sub else None
    if t.type == "INSTALLATION" and sub:
        MACHINES["SUBSCRIPTION"].assert_transition(sub.status, "ACTIVE")
        sub.status = "ACTIVE"
        sub.activated_at = _now_wib_dt()
        sub_status = "ACTIVE"

        order = db.query(Order).filter_by(id=t.order_id).first() if t.order_id else None
        cust = db.query(Customer).filter_by(id=t.customer_id).first()
        if order:
            MACHINES["ORDER"].assert_transition(order.status, "COMPLETED")
            order.status = "COMPLETED"
            enqueue_event(
                db,
                OutboxEvent,
                "subscription.activated",
                order.order_no,
                {
                    "subscription_code": sub.subscription_code,
                    "customer_code": cust.customer_code if cust else "",
                    "order_no": order.order_no,
                    "sku": sub.sku,
                    "business_line": order.business_line,
                    "monthly_price": sub.monthly_price,
                    "activated_at": resolved_iso,
                    "referral_code": order.referral_code,
                },
                source="crm",
            )

    enqueue_event(
        db,
        OutboxEvent,
        "ticket.resolved",
        t.ticket_code,
        {
            "ticket_code": t.ticket_code,
            "type": t.type,
            "subscription_code": sub.subscription_code if sub else "",
            "technician_employee_id": t.technician_employee_id,
            "resolved_at": resolved_iso,
            "photo_count": len(photos),
        },
        source="crm",
    )
    db.commit()

    res: dict[str, Any] = {"ticket_code": t.ticket_code, "status": t.status}
    if sub_status:
        res["subscription_status"] = sub_status
    return res


@app.post("/api/v1/tickets/{ticket_code}/rating", status_code=201)
def rate_technician(
    ticket_code: str,
    body: TicketRatingRequest,
    user: dict = Depends(require_roles("CUSTOMER")),
    db: Session = Depends(get_db),
):
    t = db.query(Ticket).filter_by(ticket_code=ticket_code).first()
    if not t:
        raise HTTPException(status_code=404, detail="Tiket tidak ditemukan")
    cust = db.query(Customer).filter_by(customer_code=user.get("sub")).first()
    if not cust or t.customer_id != cust.id:
        raise HTTPException(status_code=403, detail="Anda tidak berhak memberi rating untuk tiket ini")
    if t.status not in ("RESOLVED", "CLOSED"):
        raise HTTPException(status_code=409, detail="Rating hanya dapat diberikan setelah tiket selesai")
    if not t.technician_employee_id:
        raise HTTPException(status_code=409, detail="Teknisi belum ditugaskan pada tiket ini")
    if db.query(TechnicianRating).filter_by(ticket_id=t.id).first():
        raise HTTPException(status_code=409, detail="Rating untuk tiket ini sudah diberikan")

    db.add(TechnicianRating(
        ticket_id=t.id,
        customer_id=cust.id,
        technician_employee_id=t.technician_employee_id,
        rating_score=body.rating_score,
        rating_comment=body.rating_comment,
    ))
    enqueue_event(
        db,
        OutboxEvent,
        "technician.rated",
        t.ticket_code,
        {
            "ticket_code": t.ticket_code,
            "technician_employee_id": t.technician_employee_id,
            "rating_score": body.rating_score,
            "rating_comment": body.rating_comment,
            "rated_at": now_wib_iso(),
        },
        source="crm",
    )
    db.commit()
    return {"ticket_code": t.ticket_code, "rating_score": body.rating_score}


@app.get("/api/v1/subscriptions/{subscription_code}/site-profile")
def get_site_profile(
    subscription_code: str,
    _user: dict = Depends(require_roles("CRM_MANAGER", "CS_AGENT", "TECHNICIAN", "DIRECTOR")),
    db: Session = Depends(get_db),
):
    sub = db.query(Subscription).filter_by(subscription_code=subscription_code).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Langganan tidak ditemukan")
    sp = db.query(SiteProfile).filter_by(subscription_id=sub.id).first()
    if not sp:
        raise HTTPException(status_code=404, detail="Profil lokasi belum tersedia")
    addr = db.query(CustomerInstallAddress).filter_by(id=sub.install_address_id).first()
    return {
        "subscription_code": sub.subscription_code,
        "install_address": {
            "address_code": addr.address_code if addr else "",
            "address": addr.install_address if addr else "",
            "city_code": addr.city_code if addr else "BDG",
            "postal_code": addr.postal_code if addr else "",
        },
        "latitude": float(sp.latitude),
        "longitude": float(sp.longitude),
        "ont_serial_number": sp.ont_serial_number,
        "signal_dbm": float(sp.signal_dbm),
        "speedtest_mbps": float(sp.speedtest_mbps),
        "site_condition_notes": sp.site_condition_notes,
        "recorded_by": sp.recorded_by,
        "recorded_at": sp.recorded_at,
    }


@app.get("/api/v1/dashboard/summary")
def crm_dashboard_summary(
    _user: dict = Depends(require_roles(*CRM_STAFF_ROLES)),
    db: Session = Depends(get_db),
):
    tickets = db.query(Ticket).order_by(Ticket.created_at.desc()).limit(25).all()
    orders = db.query(Order).order_by(Order.created_at.desc()).limit(25).all()
    ratings = db.query(TechnicianRating).all()
    customers = {c.id: c for c in db.query(Customer).all()}
    subs = {s.id: s for s in db.query(Subscription).all()}
    addrs = {a.id: a for a in db.query(CustomerInstallAddress).all()}

    return {
        "kpis": {
            "total_customers": db.query(Customer).count(),
            "active_subscriptions": db.query(Subscription).filter_by(status="ACTIVE").count(),
            "open_tickets": db.query(Ticket).filter(Ticket.status.notin_(("CLOSED", "CANCELLED"))).count(),
            "avg_technician_rating": round(sum(r.rating_score for r in ratings) / len(ratings), 2) if ratings else 0.0,
        },
        "tickets": [
            {
                "ticket_code": t.ticket_code,
                "type": t.type,
                "status": t.status,
                "installation_label": _installation_label(t.status),
                "subscription_code": subs[t.subscription_id].subscription_code if t.subscription_id in subs else "-",
                "customer_name": customers[t.customer_id].full_name if t.customer_id in customers else "-",
                "city_code": addrs[t.install_address_id].city_code if t.install_address_id in addrs else "BDG",
                "technician_employee_id": t.technician_employee_id,
                "materials_status": t.materials_status,
            }
            for t in tickets
        ],
        "orders": [
            {
                "order_no": o.order_no,
                "customer_name": customers[o.customer_id].full_name if o.customer_id in customers else "-",
                "sku": o.sku,
                "subtotal": o.subtotal,
                "status": o.status,
            }
            for o in orders
        ],
    }


@app.post("/api/v1/public/support", status_code=201)
def create_public_support_ticket(body: PublicSupportRequest, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    cust = db.query(Customer).filter_by(email=email).first()
    if not cust:
        raise HTTPException(status_code=404, detail="Email tidak terdaftar sebagai pelanggan TelcoNusa")

    t_code = _next_ticket_code(db)
    t = Ticket(
        ticket_code=t_code,
        customer_id=cust.id,
        type="COMPLAINT",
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


def _handle_invoice_issued(db: Session, event: dict) -> None:
    data = event.get("data", {})
    order = db.query(Order).filter_by(order_no=data.get("order_no")).first()
    if order and MACHINES["ORDER"].can(order.status, "AWAITING_PAYMENT"):
        order.status = "AWAITING_PAYMENT"


async def _handle_invoice_paid(db: Session, event: dict) -> None:
    data = event.get("data", {})
    order = db.query(Order).filter_by(order_no=data.get("order_no")).first()
    if not order or not MACHINES["ORDER"].can(order.status, "PAID"):
        return

    order.status = "PAID"
    if order.business_line == "PREPAID":
        return

    existing_tkt = db.query(Ticket).filter_by(order_id=order.id, type="INSTALLATION").first()
    if existing_tkt:
        return

    sub = db.query(Subscription).filter_by(order_id=order.id).first()
    cust = db.query(Customer).filter_by(id=order.customer_id).first()
    addr = db.query(CustomerInstallAddress).filter_by(id=order.install_address_id).first() if order.install_address_id else None

    t_code = _next_ticket_code(db)
    required_items = await _fetch_package_kit(order.sku, t_code)

    t = Ticket(
        ticket_code=t_code,
        customer_id=order.customer_id,
        subscription_id=sub.id if sub else None,
        order_id=order.id,
        install_address_id=order.install_address_id,
        type="INSTALLATION",
        priority="P3",
        subject=f"Instalasi {order.sku}",
        description=f"Tiket instalasi otomatis untuk order {order.order_no}",
        status="OPEN",
        materials_status="REQUESTED" if required_items else "NOT_REQUESTED",
        required_items_json=json.dumps(required_items),
    )
    db.add(t)

    enqueue_event(
        db,
        OutboxEvent,
        "ticket.created",
        t_code,
        {
            "ticket_code": t_code,
            "type": "INSTALLATION",
            "order_no": order.order_no,
            "subscription_code": sub.subscription_code if sub else "",
            "customer_code": cust.customer_code if cust else "",
            "install_address": {
                "address_code": addr.address_code if addr else "",
                "address": addr.install_address if addr else "",
                "city_code": addr.city_code if addr else "BDG",
                "postal_code": addr.postal_code if addr else "",
            },
            "recipient": {
                "name": (sub.recipient_name if sub and sub.recipient_name else (cust.full_name if cust else "")),
                "whatsapp": (sub.recipient_whatsapp if sub and sub.recipient_whatsapp else (cust.whatsapp_number if cust else "")),
                "email": (sub.recipient_email if sub else (cust.email if cust else None)),
            },
            "required_items": required_items,
        },
        source="crm",
    )


def _handle_stockrequest_pending(db: Session, event: dict) -> None:
    data = event.get("data", {})
    t = db.query(Ticket).filter_by(ticket_code=data.get("ticket_code")).first()
    if t:
        t.materials_status = "PENDING_STOCK"
        t.stock_request_no = data.get("stock_request_no") or t.stock_request_no


def _handle_stockrequest_ready(db: Session, event: dict) -> None:
    data = event.get("data", {})
    t = db.query(Ticket).filter_by(ticket_code=data.get("ticket_code")).first()
    if t:
        t.materials_status = "READY_TO_ISSUE"
        t.stock_request_no = data.get("stock_request_no") or t.stock_request_no


def _handle_stock_issued(db: Session, event: dict) -> None:
    data = event.get("data", {})
    t = db.query(Ticket).filter_by(ticket_code=data.get("ticket_code")).first()
    if t:
        t.materials_status = "ISSUED"
        t.stock_request_no = data.get("stock_request_no") or t.stock_request_no
        if isinstance(data.get("lines"), list):
            t.issued_items_json = json.dumps(data["lines"])


def _handle_stock_returned(db: Session, event: dict) -> None:
    data = event.get("data", {})
    t = db.query(Ticket).filter_by(ticket_code=data.get("ticket_code")).first()
    if t:
        t.materials_status = "RETURNED"
        t.stock_request_no = data.get("stock_request_no") or t.stock_request_no


app.include_router(
    create_events_router(
        get_db,
        ProcessedEvent,
        {
            "invoice.issued": _handle_invoice_issued,
            "invoice.paid": _handle_invoice_paid,
            "stockrequest.pending": _handle_stockrequest_pending,
            "stockrequest.ready": _handle_stockrequest_ready,
            "stock.issued": _handle_stock_issued,
            "stock.returned": _handle_stock_returned,
        },
    )
)
