# TelcoNusa ERP

Domain model shared by the four tracks (CRM, HRM, SCM, Finance). One ERP, four owners; terms
below are the words all four use in contracts, code, and the demo.

## Language

**Employee**:
A person employed by TelcoNusa, identified by `EMP-0001`. Owned by HRM.
_Avoid_: staff, user, staff member

**Staff Account**:
The HRM login credential (`hrm.pengguna`) attached one-to-one to an Employee, used to sign in to every internal app.
_Avoid_: employee login, user account, agent

**Role**:
The JWT claim (`TECHNICIAN`, `SCM_MANAGER`, `HR_STAFF`, …) that maps a Staff Account to the features it may use. Derived from HRM job title.
_Avoid_: permission, group, level

**Ticket**:
One unit of field work — installation, maintenance, or complaint — identified by `TKT-000001`. Owned by CRM; every field job is a ticket.
_Avoid_: work order, WO, job, task

**Work Order**:
The legacy CRM entity (`work_order_code`) that predates Ticket. Still emitted in old events; being retired.
_Avoid_: ticket (they are not synonyms in current code)

**Referral Code**:
A code owned by one marketing/sales Employee, identified by `REF-EMP0017` or a custom code, entered by a customer at signup. Owned by HRM.
_Avoid_: voucher, promo code, discount code

**Referral Roster**:
The customers recorded under the Employee who owns a Referral Code, built only from `referral.used`. Owned by HRM.
_Avoid_: referral list, commission list

**Technician Availability**:
Whether an Employee with role `TECHNICIAN` can take a ticket now — `is_busy`, `open_tickets`, and `kpi_score` derived from assigned tickets, not a manual toggle. Owned by HRM.
_Avoid_: availability flag, free/busy status

**Payroll Run**:
One payroll period, identified by `PAY-2026-11`, approved by HR then Finance and paid per employee. Owned by HRM.
_Avoid_: payroll, salary batch, period

**Service Token**:
A short-lived JWT with `role: SERVICE` and `scopes`, minted by the calling service, used for every cross-module API call.
_Avoid_: API key, client secret, service key

**Outbox**:
The per-service table holding events in the same transaction as the data change, relayed as signed webhooks.
_Avoid_: event queue, message bus
