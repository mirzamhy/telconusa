# Sumber kode HRM

Kode di folder ini berasal dari <https://github.com/raphaeladikara/hrm-iak>, commit
`062e1d4b5017a0535ca0d04be886c1482be66c21` (2026-12-11). Repo itu ditulis terhadap
`contracts/openapi/hrm.yaml` di monorepo ini.

| Dari upstream | Di sini |
|---|---|
| `api/` | `services/hrm-api/` (tanpa `.env.example`, `jalankan.ps1`, `.gitignore`) |
| `supabase/01..08_*.sql`, `supabase/README.md` | `services/hrm-api/db/` |

## Sinkronisasi

```bash
git clone --depth 1 https://github.com/raphaeladikara/hrm-iak.git /tmp/hrm-up
rsync -a --delete --exclude '__pycache__' --exclude '.env' --exclude '.env.example' \
  --exclude '.gitignore' --exclude '.python-version' --exclude 'jalankan.ps1' \
  /tmp/hrm-up/api/ services/hrm-api/
```

## Patch lokal (wajib dipertahankan saat menarik upstream)

| Berkas | Perubahan |
|---|---|
| `integrasi_api/event.py` | jembatan event lama CRM: `workorder.assigned` → `ticket.assigned`, `kit.reconciled` → `ticket.resolved`, `technician.rated` tanpa `ticket_code` |
| `integrasi_api/event.py` | handler `payroll.approved` tidak ada di upstream; ringkasan payroll ditambah di trigger SQL (berkas `db/03_view_dan_fungsi.sql`) |
| `tests/conftest.py` | `REQUIRE_HRM_DB=1` menggagalkan tes, bukan skip, saat `TEST_DATABASE_URL` kosong |
| `tests/test_jembatan_legacy.py` + `tests/test_telconusa.py` | tes jembatan; assertion `employee_code` pada respons referral |
| `integrasi_api/telconusa.py` | `employee_code` pada `GET /referrals/{code}` agar CRM mengisi `sales_employee_id` |
| `web/__init__.py` | `/login` dialihkan ke `/masuk` (tautan lama aplikasi divisi) |
| `db/03_view_dan_fungsi.sql` | `payroll.approved` membawa ringkasan `payroll_period/total_*` yang dibaca Finance monorepo, di samping `cost_centers[]` |

Spesifikasi integrasi lengkap: `tracks/hrm/integration-spec.md`.
