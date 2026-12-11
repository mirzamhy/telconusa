"""Penerjemah data HRM ke istilah kontrak monorepo TelcoNusa (contracts/variable_standards.md).

Jabatan HRM -> role JWT, departemen -> DEP-xxx, kota area kerja -> city_code, status -> enum kontrak.
"""
ROLE_JABATAN = {
    "Direktur Utama": "DIRECTOR",
    "Manajer HR": "HR_MANAGER",
    "Staf HR": "HR_STAFF",
    "Staf Payroll": "PAYROLL_STAFF",
    "Manajer Keuangan": "FINANCE_MANAGER",
    "Staf AR": "AR_STAFF",
    "Staf AP": "AP_STAFF",
    "Akuntan": "ACCOUNTANT",
    "Sales Manager": "SALES_MANAGER",
    "Staf Marketing": "MARKETING",
    "Sales Executive": "SALES_EXEC",
    "Agen Support": "CS_AGENT",
    # Supervisor operasional yang memilih teknisi untuk tiket = Manajer CRM di monorepo.
    "Supervisor Operasional": "CRM_MANAGER",
    "Teknisi Lapangan": "TECHNICIAN",
    "Manajer SCM": "SCM_MANAGER",
    "Staf Pengadaan": "PROCUREMENT_STAFF",
    "Staf Gudang": "WAREHOUSE_STAFF",
}

# Departemen HRM (nama) -> (kode departemen, kode pusat biaya) versi monorepo.
DEPARTEMEN = {
    "Direksi": ("DEP-DIR", "CC-DIR"),
    "SDM": ("DEP-HR", "CC-HR"),
    "Keuangan": ("DEP-FIN", "CC-FIN"),
    "Penjualan": ("DEP-SALES", "CC-SALES"),
    "Layanan": ("DEP-OPS", "CC-OPS"),
    "Operasional": ("DEP-OPS", "CC-OPS"),
    "Rantai Pasok": ("DEP-SCM", "CC-SCM"),
}

KOTA = {"Jakarta": "JKT", "Bandung": "BDG", "Surabaya": "SBY"}

STATUS = {"ONBOARDING": "ONBOARDING", "PROBATION": "PROBATION", "AKTIF": "ACTIVE", "SUSPENDED": "SUSPENDED",
          "RESIGNED": "RESIGNED", "TERMINATED": "TERMINATED"}

SHIFT = {"SFT-PAGI": "MORNING", "SFT-SIANG": "AFTERNOON", "SFT-SUP-1": "MORNING", "SFT-SUP-2": "AFTERNOON",
         "SFT-SUP-3": "NIGHT", "SFT-KANTOR": "OFFICE", "SFT-GUDANG": "OFFICE"}

# Role yang boleh punya kode referral (staf marketing/sales).
ROLE_REFERRAL = {"MARKETING", "SALES_EXEC", "SALES_MANAGER"}
ROLE_HR = ("DIRECTOR", "HR_MANAGER", "HR_STAFF")


def role(nama_jabatan):
    return ROLE_JABATAN.get(nama_jabatan, "STAFF")


def departemen(nama_departemen):
    return DEPARTEMEN.get(nama_departemen, ("DEP-" + (nama_departemen or "LAIN")[:5].upper(), "CC-LAIN"))


def kota(nama_kota):
    return KOTA.get(nama_kota, (nama_kota or "")[:3].upper() or "JKT")


def jabatan_untuk_role(r):
    return [j for j, x in ROLE_JABATAN.items() if x == r]
