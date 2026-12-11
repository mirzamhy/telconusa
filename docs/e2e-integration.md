# Alur ERP penuh: CRM → Finance → SCM → HRM

Dokumen ini mencatat integrasi lintas track yang sudah terpasang 2026-12-11 dan cara
memverifikasinya. Kontrak tetap sumber kebenaran: `contracts/openapi/*.yaml` dan
`contracts/events/*.schema.json`.

## Urutan kanonik

```mermaid
sequenceDiagram
  autonumber
  actor C as Pelanggan
  participant CRM
  participant FIN as Finance
  participant SCM
  participant HRM

  C->>CRM: POST /api/v1/orders
  CRM-->>FIN: invoice.requested (DRAFT)
  CRM-->>HRM: referral.used
  FIN->>FIN: AR send → ISSUED
  FIN-->>CRM: invoice.issued (order AWAITING_PAYMENT)
  FIN->>FIN: confirm-payment → PAID
  FIN-->>CRM: invoice.paid
  CRM->>CRM: buat tiket INSTALLATION + Subscription
  CRM-->>SCM: ticket.created
  SCM-->>CRM: stockrequest.ready / pending
  CRM->>HRM: GET /employees/available
  CRM-->>HRM: ticket.assigned (teknisi sibuk)
  CRM-->>SCM: ticket.assigned
  C->>CRM: teknisi start / photos / items-report / resolve
  CRM-->>SCM: ticket.items_reported
  SCM-->>CRM: stock.issued, stock.returned
  CRM-->>HRM: ticket.resolved (teknisi bebas), technician.rated
  CRM-->>FIN: subscription.activated
```

## Kepemilikan per langkah

| Langkah | Pemilik | Pintu masuk | Event keluar |
|---|---|---|---|
| 1 Pesan paket | CRM | `POST /api/v1/orders`, `POST /api/v1/public/orders` | `invoice.requested`, `referral.used` |
| 2 Invoice dibuat & dikirim | Finance | `invoice.requested` → `DRAFT`; `POST /invoices/{no}/send` | `invoice.issued` |
| 3 Pembayaran dikonfirmasi | Finance | `POST /invoices/{no}/confirm-payment` | `invoice.paid` |
| 4 Tiket instalasi | CRM | `invoice.paid` → tiket `INSTALLATION` `OPEN` | `ticket.created` |
| 5 Permintaan barang | SCM | `ticket.created` | `stockrequest.ready` / `stockrequest.pending` |
| 6 Penugasan teknisi | CRM | `GET /technicians/available` (proksi HRM), `POST /tickets/{code}/assign` | `ticket.assigned` |
| 7 Pengeluaran barang | SCM | `POST /stock-requests/{sr}/issue` | `stock.issued` |
| 8 Pekerjaan lapangan | CRM | `start`, `photos`, `items-report`, `resolve` | `ticket.items_reported`, `ticket.resolved`, `subscription.activated` |
| 9 Rekonsiliasi | SCM | `ticket.items_reported` | `stock.returned` |
| 10 Rating | CRM | `POST /tickets/{code}/rating` | `technician.rated` |

Status material tiket di CRM (`materials_status`) bergerak
`NOT_REQUESTED → READY_TO_ISSUE | PENDING_STOCK → ISSUED → RETURNED`, dengan `CANCELLED`
bila SCM membatalkan permintaan. Enum ini sekarang ada di `contracts/openapi/crm.yaml` dan
`contracts/variable_standards.md` bagian 4.

## Event lintas track

| Event | Pengirim | Penerima | Bentuk |
|---|---|---|---|
| `invoice.requested` | CRM | Finance | kontrak penuh (`items`, `payer`, `recipient`, `install_address`) |
| `invoice.issued`, `invoice.paid` | Finance | CRM | `{invoice_no, order_no, total, ...}` |
| `referral.used` | CRM | HRM | `{referral_code, order_no, subscription_code, customer_code, sku, sales_employee_id}` |
| `ticket.created` | CRM | SCM | `required_items` dari `GET /package-kits/{sku}` |
| `ticket.assigned` | CRM | HRM, SCM | teknisi, kota, penugasan |
| `ticket.items_reported` | CRM | SCM | baris terpakai/kembali |
| `ticket.resolved` | CRM | HRM | teknisi bebas |
| `subscription.activated` | CRM | Finance | aktivasi langganan |
| `technician.rated` | CRM | HRM | rating per tiket |
| `stockrequest.ready/pending/cancelled`, `stock.issued`, `stock.returned` | SCM | CRM | perubahan `materials_status` |
| `payroll.approved` | HRM | Finance | ringkasan pusat biaya + total |
| `po.approved`, `goods.received` | SCM | – | terkirim, konsumen Finance belum ada |

## Cara menjalankan

```bash
tools/setup-env.sh                 # JWT_SECRET, HMAC_WEBHOOK_SECRET, HRM_DEMO_PASSWORD
docker compose up -d --build       # mysql, postgres, 4 API, 5 UI
curl -s localhost:8001/health; curl -s localhost:8002/api/v1/health
curl -s localhost:8003/health; curl -s localhost:8004/health
```

Akun: password HRM = `HRM_DEMO_PASSWORD` di `.env`; akun divisi memakai email kantor
(`sari`, `dewi`, `wulan`, `maya`, `agus`). Dashboard HRM: `http://localhost:8002/` atau
`http://localhost:3002/login`.

## Bukti drill 2026-12-11

Satu order dijalankan lewat keempat layanan:

| Objek | Hasil |
|---|---|
| Order `ORD-2026-000128` | `SUBMITTED → AWAITING_PAYMENT → PAID → COMPLETED` |
| Invoice `INV-2026-000006` | `DRAFT → ISSUED → PAID`, `paid_amount = total = 832.500` |
| Tiket `TKT-000002` | `OPEN → ASSIGNED → IN_PROGRESS → RESOLVED`, `photo_count = 1` |
| `materials_status` | `READY_TO_ISSUE → ISSUED → RETURNED` |
| Stock request `SR-2026-000001` | `READY_TO_ISSUE → ISSUED → RETURNED`, selisih 0 |
| Langganan `SUB-000005` | `PENDING → ACTIVE` |
| HRM `tugas_tiket` | `DITUGASKAN → SELESAI` |
| HRM `rating_teknisi` | `TKT-000002` skor 5 |
| Finance | jurnal `AR-PAY` untuk pembayaran; jurnal `PAYROLL PAY-2026-11` balance |

Tes otomatis: `services/scm-api/tests` 351 lulus, `services/hrm-api/tests` 108 lulus,
`tests/` + `services/shared` 158 lulus, `python tools/check_contracts.py` OK.

## Sisa yang belum tersambung

1. **Finance belum mengonsumsi `goods.received`/`po.approved`** — event sudah dikirim SCM dengan payload kontrak; Finance belum membuat tagihan vendor/jurnal. Di luar baseline P2P.
2. **`payroll.paid` belum punya pengirim** — HRM bisa menerima, Finance belum punya alur pembayaran gaji; slip gaji tidak terbit dari event nyata.
3. **CRM masih menyediakan `work-orders/*` lama** untuk kompatibilitas; aplikasi baru memakai `/tickets/*`.
4. **`shipment.delivered` dan `stock.low` dikonsumsi CRM** belum diimplementasikan (kontrak menandai PLANNED).
5. Event SCM dikirim lewat outbox relay (~10 detik), jadi status material di CRM berubah *eventually*, bukan seketika setelah respons HTTP.
