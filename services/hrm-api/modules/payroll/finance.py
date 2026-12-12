"""Langkah 2 alur payroll: ambil komisi final dan cicilan pinjaman dari Finance."""
from core import db
from core.errors import ApiError
from modules.integrasi.klien import ambil_komisi, ambil_pinjaman


def _atau_kosong(ambil, cfg, kode_periode, belum_ada, nama):
    """Finance monorepo belum menyediakan semua endpoint. 404 berarti belum ada data, bukan gagal."""
    try:
        return ambil(cfg, kode_periode)
    except ApiError as e:
        if (e.details or {}).get("partner_status") == 404:
            belum_ada.append(nama)
            return []
        raise


def tarik_komponen_finance(cfg, kode_periode):
    belum_ada = []
    komisi = _atau_kosong(ambil_komisi, cfg, kode_periode, belum_ada, "komisi")
    pinjaman = _atau_kosong(ambil_pinjaman, cfg, kode_periode, belum_ada, "pinjaman")

    with db.transaksi() as conn:
        periode = conn.execute("select * from hrm.periode_payroll where kode_periode = %s",
                               (kode_periode,)).fetchone()
        if not periode or periode["status_periode"] != "DRAFT":
            raise ApiError(409, "PAYROLL_NOT_DRAFT", "Komponen Finance hanya bisa ditarik saat periode DRAFT")

        # Hapus hasil tarikan sebelumnya supaya perintah ini aman dijalankan ulang.
        conn.execute("""
            delete from hrm.detail_payroll dp
             using hrm.payroll_karyawan pk, hrm.komponen_gaji kg
             where dp.payroll_karyawan_id = pk.payroll_karyawan_id
               and dp.komponen_id = kg.komponen_id
               and pk.periode_payroll_id = %s
               and kg.kode_komponen in ('KOMISI','POT_PINJAMAN')""", (periode["periode_payroll_id"],))

        baris = [("KOMISI", k["employee_id"], k["amount"], k["commission_id"]) for k in komisi]
        baris += [("POT_PINJAMAN", p["employee_id"], p["installment"], p["loan_id"]) for p in pinjaman]
        tidak_dikenal = []
        for kode_komponen, karyawan_id, nominal, ref in baris:
            hasil = conn.execute("""
                insert into hrm.detail_payroll (payroll_karyawan_id, komponen_id, nominal, ref_sumber_external)
                select pk.payroll_karyawan_id, kg.komponen_id, %s, %s
                  from hrm.payroll_karyawan pk, hrm.komponen_gaji kg
                 where pk.periode_payroll_id = %s and pk.karyawan_id = %s and kg.kode_komponen = %s
                returning detail_payroll_id""",
                                 (nominal, ref, periode["periode_payroll_id"], karyawan_id, kode_komponen)).fetchone()
            if not hasil:
                tidak_dikenal.append(karyawan_id)

    return {"komisi": len(komisi), "pinjaman": len(pinjaman), "karyawan_tidak_ada_di_periode": tidak_dikenal,
            "belum_disediakan": belum_ada}
