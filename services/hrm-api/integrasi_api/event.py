"""Webhook masuk: semua event dari CRM, SCM, Finance dikirim ke POST /api/v1/events."""
from datetime import datetime

from fastapi import APIRouter, Header, Request
from fastapi.concurrency import run_in_threadpool
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from core import db, jejak
from core.errors import ApiError
from core.keamanan import cek_tanda_tangan
from integrasi_api.schemas import BalasanEvent, EventMasuk, Galat

router = APIRouter(tags=["Event"])


def proses_payroll_paid(conn, data, event_id):
    """Finance selesai mentransfer gaji. HRM mencatat hasil per karyawan.

    Tanpa `payments`, seluruh karyawan di periode dicatat dibayar dengan `payment_ref` dan `paid_at` yang sama.
    """
    kode = data.get("payroll_run_id")
    periode = conn.execute("select * from hrm.periode_payroll where kode_periode = %s for update",
                           (kode,)).fetchone()
    if not periode:
        raise ApiError(422, "PAYROLL_RUN_NOT_FOUND", f"Periode {kode} tidak ada")
    # Event bisa datang tidak berurutan, jadi cek status sekarang dulu.
    if periode["status_periode"] not in ("FINANCE_APPROVED", "PAID"):
        raise ApiError(409, "PAYROLL_NOT_APPROVED",
                       f"Payroll {kode} masih {periode['status_periode']}, belum bisa dibayar")

    payments = data.get("payments")
    if payments is None:
        # Finance membayar satu periode sekaligus: semua karyawan di periode dianggap dibayar dengan referensi yang sama.
        payments = [{"employee_id": r["karyawan_id"], "status": "PAID", "payment_ref": data.get("payment_ref"),
                     "paid_at": data.get("paid_at")}
                    for r in conn.execute("select karyawan_id from hrm.payroll_karyawan where periode_payroll_id = %s",
                                          (periode["periode_payroll_id"],)).fetchall()]
    for bayar in payments:
        status = {"PAID": "BERHASIL", "FAILED": "GAGAL"}.get(bayar.get("status"))
        if not status:
            raise ApiError(422, "VALIDATION_FAILED", "status pembayaran harus PAID atau FAILED")
        pk = conn.execute("select payroll_karyawan_id from hrm.payroll_karyawan "
                          "where periode_payroll_id = %s and karyawan_id = %s",
                          (periode["periode_payroll_id"], bayar.get("employee_id"))).fetchone()
        if not pk:
            raise ApiError(422, "EMPLOYEE_NOT_IN_PAYROLL", f"{bayar.get('employee_id')} tidak ada di {kode}")
        conn.execute("""
            insert into hrm.hasil_transfer_gaji
              (payroll_karyawan_id, status_transfer, ref_pembayaran_finance, event_id, tgl_transfer, alasan_gagal)
            values (%(pk)s, %(st)s, %(ref)s, %(ev)s, %(tgl)s, %(alasan)s)
            on conflict (payroll_karyawan_id) do update set
              status_transfer = case when hrm.hasil_transfer_gaji.status_transfer = 'GAGAL'
                                      and excluded.status_transfer = 'BERHASIL'
                                     then 'DIBAYAR_ULANG' else excluded.status_transfer end,
              ref_pembayaran_finance = excluded.ref_pembayaran_finance,
              event_id = excluded.event_id,
              tgl_transfer = excluded.tgl_transfer,
              alasan_gagal = excluded.alasan_gagal""",
            {"pk": pk["payroll_karyawan_id"], "st": status, "ref": bayar.get("payment_ref"),
             "ev": event_id, "tgl": bayar.get("paid_at"), "alasan": bayar.get("reason")})

    # Slip terbit untuk setiap karyawan yang gajinya sudah masuk rekening (rancangan: "payroll.paid -> slip terbit").
    conn.execute("""
        insert into hrm.slip_gaji (payroll_karyawan_id, nomor_slip, tgl_terbit, status_terbit)
        select pk.payroll_karyawan_id, 'SLIP-' || substr(%(kode)s, 5) || '-' || substr(pk.karyawan_id, 5), now(), 'TERBIT'
          from hrm.payroll_karyawan pk join hrm.hasil_transfer_gaji t using (payroll_karyawan_id)
         where pk.periode_payroll_id = %(pid)s and t.status_transfer in ('BERHASIL', 'DIBAYAR_ULANG')
        on conflict (payroll_karyawan_id) do update set status_terbit = 'TERBIT',
               tgl_terbit = coalesce(hrm.slip_gaji.tgl_terbit, excluded.tgl_terbit)""",
                 {"kode": kode, "pid": periode["periode_payroll_id"]})

    # Periode jadi PAID kalau semua karyawan sudah berhasil dibayar.
    belum = conn.execute("""
        select count(*) as n from hrm.payroll_karyawan pk
          left join hrm.hasil_transfer_gaji t using (payroll_karyawan_id)
         where pk.periode_payroll_id = %s
           and coalesce(t.status_transfer, 'MENUNGGU') not in ('BERHASIL','DIBAYAR_ULANG')""",
                         (periode["periode_payroll_id"],)).fetchone()["n"]
    if belum == 0 and periode["status_periode"] == "FINANCE_APPROVED":
        conn.execute("update hrm.periode_payroll set status_periode = 'PAID' where periode_payroll_id = %s",
                     (periode["periode_payroll_id"],))
    return "DIPROSES"


def cukup_dicatat(conn, data, event_id):
    # Event yang tidak mengubah data HRM saat itu juga. Isinya dipakai nanti,
    # misalnya komisi diambil lewat GET /commissions saat payroll dikunci tanggal 21,
    # dan workorder/ticket dipakai sebagai bahan KPI.
    return "DIPROSES"


def _karyawan_ada(conn, karyawan_id):
    if not karyawan_id or not conn.execute("select 1 from hrm.karyawan where karyawan_id = %s", (karyawan_id,)).fetchone():
        raise ApiError(422, "EMPLOYEE_NOT_FOUND", f"Karyawan {karyawan_id} tidak ada di HRM")


def kode_tiket(conn, data):
    """Kode tiket HRM untuk sebuah event: ticket_code kalau ada, kalau tidak dicari dari work_order_code.

    Work order yang belum pernah dipasangkan ke tiket tetap dipakai apa adanya (CRM versi lama).
    """
    if data.get("ticket_code"):
        return data["ticket_code"]
    wo = data.get("work_order_code")
    if not wo:
        return None
    row = conn.execute("select ticket_code from hrm.tugas_tiket where work_order_code = %s", (wo,)).fetchone()
    return row["ticket_code"] if row else wo


def sambung_work_order(conn, tiket, wo):
    """Pasangkan work order ke tiket. Baris dan rating yang sempat tercatat atas kode WO dipindah ke tiket."""
    if not tiket or not wo or tiket == wo:
        return
    conn.execute("update hrm.tugas_tiket set work_order_code = null where work_order_code = %s and ticket_code <> %s",
                 (wo, tiket))
    conn.execute("delete from hrm.tugas_tiket where ticket_code = %s", (wo,))
    conn.execute("""update hrm.rating_teknisi set ticket_code = %(t)s where ticket_code = %(wo)s
                      and not exists (select 1 from hrm.rating_teknisi where ticket_code = %(t)s)""",
                 {"t": tiket, "wo": wo})
    conn.execute("delete from hrm.rating_teknisi where ticket_code = %s", (wo,))
    conn.execute("update hrm.tugas_tiket set work_order_code = %s where ticket_code = %s", (wo, tiket))


def proses_tiket_ditugaskan(conn, data, event_id):
    """ticket.assigned / workorder.assigned (CRM): teknisi ditandai sibuk sampai ticket.resolved.

    workorder.assigned membawa pasangan ticket_code dan work_order_code; pasangan itu disimpan supaya
    rating yang hanya membawa work_order_code masuk ke tiket yang benar.
    """
    teknisi = data.get("technician_employee_id")
    _karyawan_ada(conn, teknisi)
    tiket = kode_tiket(conn, data)
    if not tiket:
        raise ApiError(422, "VALIDATION_FAILED", "ticket.assigned harus memuat ticket_code")
    wo = data.get("work_order_code")
    sambung_work_order(conn, tiket, wo)
    conn.execute("""
        insert into hrm.tugas_tiket (ticket_code, work_order_code, karyawan_id, status, subscription_code, city_code,
                                     ditugaskan_oleh, ditugaskan_pada)
        values (%(t)s, %(wo)s, %(k)s, 'DITUGASKAN', %(sub)s, %(kota)s, %(oleh)s, coalesce(%(pada)s::timestamptz, now()))
        on conflict (ticket_code) do update set karyawan_id = excluded.karyawan_id, status = 'DITUGASKAN',
               work_order_code = coalesce(excluded.work_order_code, hrm.tugas_tiket.work_order_code),
               subscription_code = coalesce(excluded.subscription_code, hrm.tugas_tiket.subscription_code),
               city_code = coalesce(excluded.city_code, hrm.tugas_tiket.city_code),
               ditugaskan_oleh = coalesce(excluded.ditugaskan_oleh, hrm.tugas_tiket.ditugaskan_oleh),
               ditugaskan_pada = excluded.ditugaskan_pada, selesai_pada = null""",
                 {"t": tiket, "wo": wo, "k": teknisi, "sub": data.get("subscription_code"),
                  "kota": data.get("city_code"), "oleh": data.get("assigned_by"), "pada": data.get("assigned_at")})
    return "DIPROSES"


def proses_tiket_selesai(conn, data, event_id):
    """ticket.resolved (CRM): teknisi bebas lagi. Kalau ticket.assigned belum datang, tetap dicatat selesai."""
    teknisi = data.get("technician_employee_id")
    _karyawan_ada(conn, teknisi)
    tiket = kode_tiket(conn, data)
    if not tiket:
        raise ApiError(422, "VALIDATION_FAILED", "ticket.resolved harus memuat ticket_code")
    conn.execute("""
        insert into hrm.tugas_tiket (ticket_code, karyawan_id, status, jenis_tiket, subscription_code, selesai_pada)
        values (%(t)s, %(k)s, 'SELESAI', %(jenis)s, %(sub)s, coalesce(%(pada)s::timestamptz, now()))
        on conflict (ticket_code) do update set status = 'SELESAI', jenis_tiket = excluded.jenis_tiket,
               selesai_pada = excluded.selesai_pada""",
                 {"t": tiket, "k": teknisi, "jenis": data.get("type"),
                  "sub": data.get("subscription_code"), "pada": data.get("resolved_at")})
    return "DIPROSES"


def proses_referral(conn, data, event_id):
    """referral.used (CRM): pelanggan dicatat di bawah staf pemilik kode."""
    kode = (data.get("referral_code") or "").upper()
    r = conn.execute("select karyawan_id from hrm.kode_referral where kode = %s", (kode,)).fetchone()
    if not r:
        raise ApiError(422, "REFERRAL_NOT_FOUND", f"Kode referral {kode} tidak ada di HRM")
    conn.execute("""
        insert into hrm.pemakaian_referral (event_id, kode, karyawan_id, order_no, subscription_code, customer_code, sku)
        values (%s, %s, %s, %s, %s, %s, %s) on conflict (event_id) do nothing""",
                 (event_id, kode, r["karyawan_id"], data.get("order_no"), data.get("subscription_code"),
                  data.get("customer_code"), data.get("sku")))
    return "DIPROSES"


def proses_rating(conn, data, event_id):
    """technician.rated (CRM): satu rating per tiket, dipakai sebagai indikator kinerja.

    CRM versi lama mengirim `work_order_code` tanpa `rated_at`; keduanya diterima.
    """
    teknisi = data.get("technician_employee_id")
    _karyawan_ada(conn, teknisi)
    skor = data.get("rating_score")
    if not isinstance(skor, int) or not 1 <= skor <= 5:
        raise ApiError(422, "VALIDATION_FAILED", "rating_score harus 1 sampai 5")
    conn.execute("""
        insert into hrm.rating_teknisi (ticket_code, karyawan_id, skor, komentar, dinilai_pada)
        values (%(t)s, %(k)s, %(s)s, %(c)s, coalesce(%(pada)s::timestamptz, now()))
        on conflict (ticket_code) do update set skor = excluded.skor, komentar = excluded.komentar,
               dinilai_pada = excluded.dinilai_pada""",
                 {"t": kode_tiket(conn, data), "k": teknisi, "s": skor,
                  "c": data.get("rating_comment"), "pada": data.get("rated_at")})
    return "DIPROSES"


def proses_kit_reconciled(conn, data, event_id):
    """kit.reconciled / workorder.completed (CRM lama): tiket selesai tanpa daftar teknisi.

    Payload lama hanya membawa `work_order_code`, jadi baris tugas yang sudah ada yang ditutup.
    Event tanpa penugasan sebelumnya diabaikan (tidak mengarang karyawan).
    """
    tiket = kode_tiket(conn, data)
    if not tiket:
        return "DIABAIKAN"
    row = conn.execute("""update hrm.tugas_tiket
                             set status = 'SELESAI', selesai_pada = now()
                           where ticket_code = %s and status = 'DITUGASKAN'
                           returning ticket_code""", (tiket,)).fetchone()
    return "DIPROSES" if row else "DIABAIKAN"


PENANGAN = {
    ("FINANCE", "payroll.paid"): proses_payroll_paid,
    ("FINANCE", "commission.finalized"): cukup_dicatat,
    ("CRM", "subscription.terminated"): cukup_dicatat,
    ("CRM", "ticket.created"): cukup_dicatat,
    ("CRM", "ticket.resolved"): proses_tiket_selesai,
    # Kontrak monorepo TelcoNusa
    ("CRM", "ticket.assigned"): proses_tiket_ditugaskan,
    ("CRM", "referral.used"): proses_referral,
    ("CRM", "technician.rated"): proses_rating,
    # CRM versi lama (work order), sampai track CRM pindah ke nama kontrak.
    ("CRM", "workorder.assigned"): proses_tiket_ditugaskan,
    ("CRM", "workorder.completed"): proses_kit_reconciled,
    ("CRM", "kit.reconciled"): proses_kit_reconciled,
}


def simpan_dan_proses(event: EventMasuk, sumber: str):
    with db.transaksi() as conn:
        baru = conn.execute("""
            insert into hrm.catatan_event (event_id, arah, jenis_event, versi, modul_mitra, correlation_id, payload)
            values (%s, 'MASUK', %s, %s, %s, %s, %s)
            on conflict (event_id) do nothing
            returning event_id""",
                            (event.event_id, event.event_type, event.version, sumber, event.correlation_id,
                             Jsonb(event.model_dump(mode="json")))).fetchone()
        if not baru:
            # Event yang sama sudah pernah diterima, jangan diproses dua kali.
            return {"event_id": event.event_id, "status": "DUPLICATE"}

        penangan = PENANGAN.get((sumber, event.event_type))
        status = penangan(conn, event.data, event.event_id) if penangan else "DIABAIKAN"
        conn.execute("update hrm.catatan_event set status_proses = %s, diproses_pada = %s where event_id = %s",
                     (status, datetime.now().astimezone(), event.event_id))
    return {"event_id": event.event_id, "status": status}


@router.post("/events", response_model=BalasanEvent,
             responses={401: {"model": Galat}, 409: {"model": Galat}, 422: {"model": Galat}},
             openapi_extra={"requestBody": {"required": True, "content": {
                 "application/json": {"schema": EventMasuk.model_json_schema()}}}})
async def terima_event(request: Request,
                       x_event_source: str = Header("", description="CRM, SCM, atau FINANCE"),
                       x_signature: str | None = Header(None, description="sha256=<HMAC SHA-256 dari body>")):
    """Webhook untuk event dari kelompok lain. Body ditandatangani HMAC dengan secret webhook masing-masing.
    event_id yang sama hanya diproses sekali."""
    # Body mentah dibutuhkan untuk mencocokkan HMAC, jadi tidak di-parse otomatis oleh FastAPI.
    raw = await request.body()
    sumber = x_event_source.upper()
    secret = request.app.state.cfg["WEBHOOK_SECRET"].get(sumber)
    if not cek_tanda_tangan(secret, raw, x_signature):
        if sumber in request.app.state.cfg["WEBHOOK_SECRET"]:
            jejak.catat(request.app, sumber, "event",
                        "WEBHOOK_SECRET belum diisi di .env" if not secret else "tanda tangan HMAC tidak cocok", False)
        raise ApiError(401, "INVALID_SIGNATURE", "Tanda tangan HMAC tidak cocok")
    try:
        event = EventMasuk.model_validate_json(raw)
    except ValidationError as e:
        raise ApiError(422, "VALIDATION_FAILED", "Format event salah",
                       {"errors": [{"field": ".".join(map(str, err["loc"])), "message": err["msg"]}
                                   for err in e.errors()]})
    if event.source.upper() != sumber:
        raise ApiError(422, "VALIDATION_FAILED", "source di body berbeda dengan header X-Event-Source")
    hasil = await run_in_threadpool(simpan_dan_proses, event, sumber)
    jejak.catat(request.app, sumber, "event", f"{event.event_type} ({hasil['status']})")
    return hasil
