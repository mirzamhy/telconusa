import hashlib
import json

from fastapi import APIRouter, Depends, Header, Request
from psycopg.types.json import Jsonb

from core import db
from core.errors import ApiError
from core.keamanan import butuh_scope
from integrasi_api.schemas import (
    Galat,
    HasilKeputusan,
    KeputusanFinance,
    RingkasanPayroll,
)

router = APIRouter(tags=["Payroll"])

GALAT = {401: {"model": Galat}, 403: {"model": Galat}, 404: {"model": Galat}, 409: {"model": Galat},
         422: {"model": Galat}}
STATUS_SIAP_UNTUK_FINANCE = {"HR_APPROVED", "FINANCE_APPROVED", "PAID", "LOCKED"}


def ambil_periode(conn, kode, kunci=False):
    sql = "select * from hrm.periode_payroll where kode_periode = %s" + (" for update" if kunci else "")
    periode = conn.execute(sql, (kode,)).fetchone()
    if not periode:
        raise ApiError(404, "PAYROLL_RUN_NOT_FOUND", f"Periode payroll {kode} tidak ditemukan")
    return periode


@router.get("/payroll-runs/{kode}/summary", response_model=RingkasanPayroll, responses=GALAT)
def ringkasan_payroll(kode: str, modul: str = Depends(butuh_scope("payroll:read"))):
    """Ringkasan payroll per pusat biaya, tanpa gaji per orang. Baru tersedia setelah disetujui Manajer HR."""
    with db.transaksi() as conn:
        periode = ambil_periode(conn, kode)
        if periode["status_periode"] not in STATUS_SIAP_UNTUK_FINANCE:
            raise ApiError(409, "PAYROLL_NOT_READY",
                           f"Payroll {kode} masih {periode['status_periode']}, belum disetujui Manajer HR")
        rows = conn.execute("select * from hrm.v_ringkasan_payroll where kode_periode = %s "
                            "order by kode_pusat_biaya", (kode,)).fetchall()

    pusat_biaya = [{"cost_center": r["kode_pusat_biaya"], "headcount": r["jumlah_karyawan"],
                    "gross": r["total_bruto"], "employer_bpjs": r["total_beban_bpjs_perusahaan"],
                    "employee_bpjs": r["total_potongan_bpjs_karyawan"], "pph21": r["total_pph21"],
                    "other_deductions": r["total_potongan_lain"], "net_pay": r["total_gaji_bersih"],
                    "total_cost": r["total_biaya_perusahaan"]} for r in rows]
    total = {k: sum(p[k] for p in pusat_biaya)
             for k in ("headcount", "gross", "employer_bpjs", "employee_bpjs", "pph21", "net_pay", "total_cost")}
    return {"payroll_run_id": kode, "period_start": periode["periode_mulai"],
            "period_end": periode["periode_akhir"], "pay_date": periode["tgl_bayar_rencana"],
            "status": periode["status_periode"], "cost_centers": pusat_biaya, "totals": total}


@router.post("/payroll-runs/{kode}/approval", response_model=HasilKeputusan, responses=GALAT)
def keputusan_finance(kode: str, body: KeputusanFinance, request: Request,
                      idempotency_key: str = Header(..., alias="Idempotency-Key"),
                      modul: str = Depends(butuh_scope("payroll:approve"))):
    """Keputusan Manajer Keuangan atas payroll. Kirim ulang dengan Idempotency-Key yang sama
    akan mendapat jawaban yang sama tanpa mencatat persetujuan dua kali."""
    hash_body = hashlib.sha256(json.dumps(body.model_dump(), sort_keys=True).encode()).hexdigest()
    if body.decision == "REJECTED" and not body.note:
        raise ApiError(422, "VALIDATION_FAILED", "Penolakan wajib menyertakan note")

    with db.transaksi() as conn:
        lama = conn.execute("select * from hrm.idempotensi_api where idempotency_key = %s",
                            (idempotency_key,)).fetchone()
        if lama:
            if lama["hash_body"] != hash_body:
                raise ApiError(422, "IDEMPOTENCY_KEY_REUSED", "Idempotency-Key sudah dipakai untuk isi berbeda")
            return lama["body_respons"]

        periode = ambil_periode(conn, kode, kunci=True)

        # Penyetuju harus orang di tahap 2 matriks approval PAYROLL (atau delegasinya).
        tahap2 = conn.execute("select penyetuju_id from hrm.fn_rantai_penyetuju(%s, 'PAYROLL') where urutan = 2",
                              (periode["dibuat_oleh_id"],)).fetchone()
        if not tahap2 or tahap2["penyetuju_id"] != body.approver_id:
            raise ApiError(403, "NOT_AN_APPROVER", f"{body.approver_id} bukan penyetuju payroll tahap Finance")

        keputusan = "DISETUJUI" if body.decision == "APPROVED" else "DITOLAK"
        conn.execute("""insert into hrm.persetujuan_payroll (periode_payroll_id, tahap, penyetuju_id, keputusan, catatan)
                        values (%s, 'FINANCE', %s, %s, %s)""",
                     (periode["periode_payroll_id"], body.approver_id, keputusan, body.note))
        if body.journal_ref:
            conn.execute("update hrm.periode_payroll set ref_jurnal_finance = %s where periode_payroll_id = %s",
                         (body.journal_ref, periode["periode_payroll_id"]))
        status_baru = conn.execute("select status_periode from hrm.periode_payroll where periode_payroll_id = %s",
                                   (periode["periode_payroll_id"],)).fetchone()["status_periode"]

        hasil = {"payroll_run_id": kode, "decision": body.decision, "status": status_baru,
                 "correlation_id": request.state.correlation_id}
        conn.execute("""insert into hrm.idempotensi_api
                        (idempotency_key, modul_pemanggil, endpoint, hash_body, kode_respons, body_respons)
                        values (%s, %s, %s, %s, 200, %s)""",
                     (idempotency_key, modul, request.url.path, hash_body, Jsonb(hasil)))
    return hasil
