"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import {
  IconAlert,
  IconBook,
  IconCheck,
  IconChevronDown,
  IconCopy,
  IconDownload,
  IconEye,
  IconLink,
  IconLock,
  IconMenu,
  IconOverview,
  IconPanelLeft,
  IconPie,
  IconReceipt,
  IconRefresh,
  IconScale,
  IconSearch,
  IconShield,
  IconSwitch,
  IconTrendingDown,
  IconTrendingUp,
  IconUnlock,
  IconUser,
  IconWallet,
  IconX,
} from "@/components/Icons";
import { ConfirmPaymentModal } from "@/components/ConfirmPaymentModal";
import { FinancialStatements } from "@/components/FinancialStatements";
import { InvoiceDetailModal } from "@/components/InvoiceDetailModal";
import { ExpenseCompositionCard, MonthlyPerformanceCard } from "@/components/MonthlyCharts";
import { RejectModal } from "@/components/RejectModal";
import { StatusPill } from "@/components/StatusPill";
import { ToastStack, type ToastItem } from "@/components/Toast";
import { FINANCE_API, FINANCE_ROLES, buildEmployeeSsoUrl, clearAuth, formatIDR, getAuth } from "@/lib/auth";

type FinModule = "overview" | "ar" | "ap" | "gl" | "budget" | "koneksi";

const ROLE_LABELS: Record<string, string> = {
  FINANCE_MANAGER: "Manajer Keuangan",
  AP_STAFF: "Staf AP",
  AR_STAFF: "Staf AR",
  ACCOUNTANT: "Akuntan",
  DIRECTOR: "Direktur Utama",
  SCM_MANAGER: "Manajer SCM",
};

const TAB_META: Record<FinModule, { title: string; subtitle: string }> = {
  overview: {
    title: "Dashboard Keuangan",
    subtitle: "Ringkasan kas, laba rugi, dan Trial Balance terkini",
  },
  ar: {
    title: "Invoice & Piutang (AR)",
    subtitle: "Kelola invoice pelanggan, Virtual Account, dan konfirmasi pembayaran",
  },
  ap: {
    title: "Payroll, PO & Vendor (AP)",
    subtitle: "Approval payroll HRM, PO dari SCM, dan pembayaran vendor",
  },
  gl: {
    title: "General Ledger & Fiscal Period",
    subtitle: "Jurnal otomatis double-entry dan kontrol tutup buku periode",
  },
  budget: {
    title: "Budget & Cost Center",
    subtitle: "Pantau pemakaian budget 2026 dan cek sisa anggaran",
  },
  koneksi: {
    title: "Service Endpoints",
    subtitle: "Atur alamat API modul CRM, HRM, dan SCM",
  },
};

const MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];

function formatPeriodLabel(code: string) {
  const [yr, mo] = String(code || "").split("-");
  const idx = Number(mo) - 1;
  if (!yr || Number.isNaN(idx) || idx < 0 || idx > 11) return code;
  return `${MONTH_NAMES[idx]} ${yr}`;
}

function initialsOf(name?: string) {
  if (!name) return "FN";
  return name
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join("");
}

export default function FinanceAccountingSuitePage() {
  const router = useRouter();
  const [user, setUser] = useState<any>(null);
  const [token, setToken] = useState<string | null>(null);
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const [pendingPos, setPendingPos] = useState<any[]>([]);
  const [pendingPayroll, setPendingPayroll] = useState<any[]>([]);
  const [endpoints, setEndpoints] = useState<Record<string, string>>({});
  const [endpointTests, setEndpointTests] = useState<Record<string, { ok: boolean; detail: string; latency_ms?: number }>>({});

  const [tab, setTab] = useState<FinModule>("overview");
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [expandedMap, setExpandedMap] = useState<Record<string, boolean>>({});
  const [rejectingRunId, setRejectingRunId] = useState<string | null>(null);
  const [confirmingInvoice, setConfirmingInvoice] = useState<any | null>(null);
  const [detailInvoice, setDetailInvoice] = useState<any | null>(null);

  // Filters & search
  const [tbFilter, setTbFilter] = useState<string>("ALL");
  const [tbSearch, setTbSearch] = useState("");
  const [arFilter, setArFilter] = useState<string>("ALL");
  const [arPeriod, setArPeriod] = useState<string>("ALL");
  const [arSearch, setArSearch] = useState("");
  const [apFilter, setApFilter] = useState<string>("ALL");
  const [apSearch, setApSearch] = useState("");
  const [glPeriod, setGlPeriod] = useState<string>("ALL");
  const [glSource, setGlSource] = useState<string>("ALL");
  const [glSearch, setGlSearch] = useState("");

  // Budget simulator
  const [simCC, setSimCC] = useState("CC-SCM");
  const [simAmount, setSimAmount] = useState(15000000);
  const [simResult, setSimResult] = useState<any>(null);

  // Toasts
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  function pushToast(text: string, tone: ToastItem["tone"] = "success") {
    const id = Date.now() + Math.floor(Math.random() * 1000);
    setToasts((prev) => [...prev.slice(-3), { id, tone, text }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((item) => item.id !== id));
    }, 5200);
  }

  async function loadSummary(t: string, silent = false) {
    if (!silent) setLoading(true);
    else setRefreshing(true);
    try {
      const res = await fetch(`${FINANCE_API}/api/v1/dashboard/summary`, {
        headers: { Authorization: `Bearer ${t}` },
        cache: "no-store",
      });
      if (res.status === 401 || res.status === 403) {
        clearAuth();
        router.replace("/login");
        return;
      }
      if (res.ok) {
        const json = await res.json();
        setData(json);
        if (json?.journals?.length) {
          setExpandedMap((prev) =>
            Object.keys(prev).length > 0 ? prev : { [json.journals[0].journal_no]: true }
          );
        }
      }

      await Promise.all([
        fetch(`${FINANCE_API}/api/v1/settings/endpoints`, {
          headers: { Authorization: `Bearer ${t}` },
          cache: "no-store",
        })
          .then((r) => (r.ok ? r.json() : null))
          .then((d) => d && setEndpoints(d.endpoints || {}))
          .catch(() => {}),
        fetch(`${FINANCE_API}/api/v1/purchase-orders/pending`, {
          headers: { Authorization: `Bearer ${t}` },
          cache: "no-store",
        })
          .then((r) => (r.ok ? r.json() : []))
          .then(setPendingPos)
          .catch(() => setPendingPos([])),
        fetch(`${FINANCE_API}/api/v1/payroll-runs/pending`, {
          headers: { Authorization: `Bearer ${t}` },
          cache: "no-store",
        })
          .then((r) => (r.ok ? r.json() : []))
          .then(setPendingPayroll)
          .catch(() => setPendingPayroll([])),
      ]);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }

  useEffect(() => {
    const { token: t, user: u } = getAuth();
    if (!t || !u || !FINANCE_ROLES.includes(u.role)) {
      router.replace("/login");
      return;
    }
    setToken(t);
    setUser(u);
    loadSummary(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function decidePayroll(runId: string, action: "approve" | "reject", note?: string | null) {
    if (!token) return;
    setBusyKey(`pay-${runId}`);
    try {
      const res = await fetch(`${FINANCE_API}/api/v1/payroll-runs/${runId}/decision`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify({ action, note: note ?? null }),
      });
      const body = await res.json().catch(() => null);
      if (res.ok) {
        pushToast(
          action === "approve"
            ? `Payroll ${runId} disetujui & dibayar ${formatIDR(body.net_pay)} (${body.journal_no}). Slip gaji terbit di HRM.`
            : `Payroll ${runId} di-reject dan dikembalikan ke HRM (${body.journal_no}).`,
          action === "approve" ? "success" : "info"
        );
        setRejectingRunId(null);
        await loadSummary(token, true);
      } else {
        const d = body?.detail;
        pushToast(d?.message || (typeof d === "string" ? d : null) || "Gagal memproses payroll.", "error");
      }
    } finally {
      setBusyKey(null);
    }
  }

  async function saveEndpoints() {
    if (!token) return;
    setBusyKey("save-endpoints");
    try {
      const res = await fetch(`${FINANCE_API}/api/v1/settings/endpoints`, {
        method: "PUT",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify(endpoints),
      });
      const body = await res.json().catch(() => null);
      if (res.ok) {
        setEndpoints(body.endpoints || endpoints);
        pushToast("Service URL tersimpan dan langsung aktif.", "success");
      } else {
        pushToast(body?.detail || "Gagal menyimpan service URL.", "error");
      }
    } finally {
      setBusyKey(null);
    }
  }

  async function testEndpoint(name: string) {
    if (!token) return;
    setBusyKey(`test-${name}`);
    try {
      const res = await fetch(`${FINANCE_API}/api/v1/settings/endpoints/test`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify({ name, base_url: endpoints[name] || "" }),
      });
      const body = await res.json().catch(() => null);
      if (res.ok && body) {
        setEndpointTests((prev) => ({
          ...prev,
          [name]: { ok: Boolean(body.ok), detail: body.detail, latency_ms: body.latency_ms },
        }));
        pushToast(
          `${name.toUpperCase()}: ${body.ok ? "Terhubung" : "Gagal"} (${body.detail}, ${body.latency_ms} ms)`,
          body.ok ? "success" : "error"
        );
      } else {
        pushToast(body?.detail || "Gagal menguji koneksi.", "error");
      }
    } finally {
      setBusyKey(null);
    }
  }

  async function decidePo(poNo: string, action: "approve" | "reject") {
    if (!token) return;
    setBusyKey(`po-${poNo}`);
    try {
      const res = await fetch(`${FINANCE_API}/api/v1/purchase-orders/${poNo}/decision`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify({
          action,
          comment: action === "approve" ? "Disetujui Finance." : "Ditolak Finance.",
        }),
      });
      if (res.ok) {
        const json = await res.json();
        pushToast(
          `PO ${poNo} ${
            json.status === "APPROVED"
              ? "disetujui penuh"
              : action === "approve"
                ? "disetujui, menunggu penyetuju berikutnya"
                : "ditolak"
          }.`,
          action === "approve" ? "success" : "info"
        );
        await loadSummary(token, true);
      } else {
        const err = await res.json().catch(() => null);
        pushToast(err?.detail?.message || err?.detail || "Gagal memproses PO.", "error");
      }
    } finally {
      setBusyKey(null);
    }
  }

  const role = user?.role || "";
  const canManageAr = ["AR_STAFF", "FINANCE_MANAGER"].includes(role);
  const canManageAp = ["AP_STAFF", "FINANCE_MANAGER"].includes(role);
  const canApprovePoAndPayroll = ["FINANCE_MANAGER", "DIRECTOR"].includes(role);
  const canManagePeriods = ["ACCOUNTANT", "FINANCE_MANAGER", "DIRECTOR"].includes(role);

  async function sendInvoice(invoiceNo: string) {
    if (!token) return;
    setBusyKey(`send-${invoiceNo}`);
    try {
      const res = await fetch(`${FINANCE_API}/api/v1/invoices/${invoiceNo}/send`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      const body = await res.json().catch(() => null);
      if (res.ok) {
        pushToast(`Invoice ${invoiceNo} berhasil dikirim (Issued) dan masuk jurnal AR-INV.`, "success");
        await loadSummary(token, true);
      } else {
        pushToast(body?.detail?.message || body?.detail || "Gagal mengirim invoice.", "error");
      }
    } finally {
      setBusyKey(null);
    }
  }

  async function confirmPayment(invoiceNo: string, amount: number, bankReference: string) {
    if (!token) return;
    setBusyKey(`inv-${invoiceNo}`);
    try {
      const res = await fetch(`${FINANCE_API}/api/v1/invoices/${invoiceNo}/confirm-payment`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify({ amount, bank_reference: bankReference }),
      });
      const body = await res.json().catch(() => null);
      if (res.ok) {
        setConfirmingInvoice(null);
        pushToast(
          body?.status === "PAID"
            ? `Pembayaran ${invoiceNo} lunas (${formatIDR(amount)}, ref: ${bankReference}).`
            : `Pembayaran sebagian ${invoiceNo} (${formatIDR(amount)}) tercatat (Partially Paid).`,
          "success"
        );
        await loadSummary(token, true);
      } else {
        pushToast(body?.detail?.message || body?.detail || "Gagal mengonfirmasi pembayaran.", "error");
      }
    } finally {
      setBusyKey(null);
    }
  }

  function downloadCsv(filename: string, header: string[], rows: (string | number)[][]) {
    const csvCell = (val: string | number) => `"${String(val ?? "").replace(/"/g, '""')}"`;
    const lines = [header.join(","), ...rows.map((r) => r.map(csvCell).join(","))];
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  }

  function exportTrialBalanceCsv() {
    const rows = data?.trial_balance?.accounts || [];
    if (!rows.length) return;
    downloadCsv(
      `neraca-saldo-telconusa-${new Date().toISOString().slice(0, 10)}.csv`,
      ["Kode Akun", "Nama Akun", "Tipe", "Debit", "Kredit"],
      rows.map((a: any) => [a.account_code, a.account_name, a.account_type, a.debit || 0, a.credit || 0])
    );
    pushToast("Trial Balance berhasil di-export ke CSV.", "info");
  }

  function exportInvoicesCsv() {
    if (!filteredInvoices.length) return;
    downloadCsv(
      `invoices-ar-telconusa-${new Date().toISOString().slice(0, 10)}.csv`,
      ["Invoice No", "Periode", "Order No", "Customer", "VA", "Subtotal", "PPN", "Total", "Paid", "Status"],
      filteredInvoices.map((inv: any) => [
        inv.invoice_no,
        inv.billing_period,
        inv.order_no,
        inv.customer_name,
        inv.virtual_account,
        inv.subtotal || 0,
        inv.tax_amount || 0,
        inv.total || 0,
        inv.paid_amount || 0,
        inv.status,
      ])
    );
    pushToast(`${filteredInvoices.length} invoice berhasil di-export ke CSV.`, "info");
  }

  function exportJournalsCsv() {
    if (!filteredJournals.length) return;
    const flatRows: (string | number)[][] = [];
    for (const j of filteredJournals) {
      for (const ln of j.lines || []) {
        flatRows.push([
          j.journal_no,
          j.entry_date,
          j.period_code,
          j.rule_code,
          j.source_type,
          j.source_id,
          j.description,
          ln.account_code,
          ln.account_name,
          ln.debit || 0,
          ln.credit || 0,
        ]);
      }
    }
    downloadCsv(
      `general-ledger-telconusa-${new Date().toISOString().slice(0, 10)}.csv`,
      ["Journal No", "Tanggal", "Periode", "Rule", "Source Type", "Source ID", "Keterangan", "Akun", "Nama Akun", "Debit", "Kredit"],
      flatRows
    );
    pushToast(`${filteredJournals.length} jurnal berhasil di-export ke CSV.`, "info");
  }

  async function copyVa(va: string) {
    try {
      await navigator.clipboard?.writeText(va);
      pushToast(`Nomor VA ${va} disalin ke clipboard.`, "info");
    } catch {
      pushToast(`Nomor VA: ${va}`, "info");
    }
  }

  async function payVendorBill(billNo: string) {
    if (!token) return;
    setBusyKey(`bill-${billNo}`);
    try {
      const res = await fetch(`${FINANCE_API}/api/v1/vendor-bills/${billNo}/pay`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        pushToast(`Vendor bill ${billNo} berhasil dibayar (AP-PAY).`, "success");
        await loadSummary(token, true);
      } else {
        pushToast("Gagal memproses pembayaran vendor.", "error");
      }
    } finally {
      setBusyKey(null);
    }
  }

  async function togglePeriod(periodCode: string) {
    if (!token) return;
    setBusyKey(`fp-${periodCode}`);
    try {
      const res = await fetch(`${FINANCE_API}/api/v1/periods/${periodCode}/toggle`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const json = await res.json();
        pushToast(`Fiscal period ${json.period_code} diubah ke ${json.status}.`, "info");
        await loadSummary(token, true);
      } else {
        const err = await res.json().catch(() => null);
        pushToast(err?.detail || "Gagal mengubah status fiscal period.", "error");
      }
    } finally {
      setBusyKey(null);
    }
  }

  async function checkBudgetSim(e: React.FormEvent) {
    e.preventDefault();
    setBusyKey("sim-budget");
    try {
      const res = await fetch(`${FINANCE_API}/api/v1/budgets/check`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ cost_center_code: simCC, amount: simAmount }),
      });
      if (res.ok) setSimResult(await res.json());
    } finally {
      setBusyKey(null);
    }
  }

  // Derived metrics & filters
  const unpaidInvoicesCount = useMemo(
    () => (data?.invoices || []).filter((i: any) => i.status !== "PAID").length,
    [data]
  );
  const openVendorBillsCount = useMemo(
    () => (data?.vendor_bills || []).filter((b: any) => b.status !== "PAID").length,
    [data]
  );
  const apActionCount = pendingPayroll.length + pendingPos.length + openVendorBillsCount;

  const periodOptions = useMemo(() => {
    const set = new Set<string>();
    for (const fp of data?.fiscal_periods || []) {
      if (fp.period_code) set.add(fp.period_code);
    }
    for (const inv of data?.invoices || []) {
      if (inv.billing_period) set.add(inv.billing_period);
    }
    for (const j of data?.journals || []) {
      if (j.period_code) set.add(j.period_code);
    }
    return Array.from(set).sort().reverse();
  }, [data]);

  const filteredInvoices = useMemo(() => {
    const q = arSearch.trim().toLowerCase();
    return (data?.invoices || []).filter((inv: any) => {
      if (arPeriod !== "ALL" && inv.billing_period !== arPeriod) return false;
      if (arFilter === "PAID" && inv.status !== "PAID") return false;
      if (arFilter === "UNPAID" && inv.status === "PAID") return false;
      if (!q) return true;
      return (
        String(inv.invoice_no).toLowerCase().includes(q) ||
        String(inv.order_no).toLowerCase().includes(q) ||
        String(inv.customer_name).toLowerCase().includes(q) ||
        String(inv.virtual_account).toLowerCase().includes(q)
      );
    });
  }, [data, arFilter, arPeriod, arSearch]);

  const filteredVendorBills = useMemo(() => {
    const q = apSearch.trim().toLowerCase();
    return (data?.vendor_bills || []).filter((b: any) => {
      if (apFilter === "OPEN" && b.status === "PAID") return false;
      if (apFilter === "PAID" && b.status !== "PAID") return false;
      if (!q) return true;
      return (
        String(b.bill_no).toLowerCase().includes(q) ||
        String(b.po_no).toLowerCase().includes(q) ||
        String(b.vendor_code).toLowerCase().includes(q)
      );
    });
  }, [data, apFilter, apSearch]);

  const filteredJournals = useMemo(() => {
    const q = glSearch.trim().toLowerCase();
    return (data?.journals || []).filter((j: any) => {
      if (glPeriod !== "ALL" && j.period_code !== glPeriod) return false;
      if (glSource === "AR" && !["INVOICE", "PAYMENT"].includes(j.source_type)) return false;
      if (glSource === "REVENUE" && j.source_type !== "REVENUE") return false;
      if (glSource === "AP" && !["VENDOR_BILL", "VENDOR_PAYMENT"].includes(j.source_type)) return false;
      if (glSource === "PAYROLL" && j.source_type !== "PAYROLL") return false;
      if (glSource === "COMMISSION" && j.source_type !== "COMMISSION") return false;
      if (
        glSource === "OTHER" &&
        ["INVOICE", "PAYMENT", "REVENUE", "VENDOR_BILL", "VENDOR_PAYMENT", "PAYROLL", "COMMISSION"].includes(
          j.source_type
        )
      ) {
        return false;
      }
      if (!q) return true;
      return (
        String(j.journal_no).toLowerCase().includes(q) ||
        String(j.rule_code).toLowerCase().includes(q) ||
        String(j.source_id).toLowerCase().includes(q) ||
        String(j.description).toLowerCase().includes(q)
      );
    });
  }, [data, glPeriod, glSearch, glSource]);

  const allVisibleExpanded = useMemo(
    () => filteredJournals.length > 0 && filteredJournals.every((j: any) => Boolean(expandedMap[j.journal_no])),
    [expandedMap, filteredJournals]
  );

  function toggleExpandAll() {
    if (!filteredJournals.length) return;
    const nextVal = !allVisibleExpanded;
    setExpandedMap((prev) => {
      const next = { ...prev };
      for (const j of filteredJournals) {
        next[j.journal_no] = nextVal;
      }
      return next;
    });
  }

  const rolePermissions = useMemo(() => {
    const perms: string[] = [];
    if (canManageAr) perms.push("AR");
    if (canManageAp) perms.push("AP");
    if (canApprovePoAndPayroll) perms.push("Approval");
    if (canManagePeriods) perms.push("Tutup Buku");
    if (["FINANCE_MANAGER", "DIRECTOR"].includes(role)) perms.push("Endpoints");
    return perms.length > 0 ? perms : ["Read-only"];
  }, [canApprovePoAndPayroll, canManageAp, canManageAr, canManagePeriods, role]);

  const monthlySummary = useMemo(() => data?.monthly_summary || [], [data]);

  const navGroups = [
    {
      label: "Utama",
      items: [
        { id: "overview" as FinModule, label: "Dashboard", icon: IconOverview, badge: 0 },
      ],
    },
    {
      label: "Operasional",
      items: [
        { id: "ar" as FinModule, label: "Invoice & Piutang (AR)", icon: IconReceipt, badge: unpaidInvoicesCount },
        { id: "ap" as FinModule, label: "Payroll, PO & Vendor (AP)", icon: IconWallet, badge: apActionCount },
        { id: "gl" as FinModule, label: "General Ledger & Period", icon: IconBook, badge: 0 },
        { id: "budget" as FinModule, label: "Budget & Cost Center", icon: IconPie, badge: 0 },
      ],
    },
    ...(["FINANCE_MANAGER", "DIRECTOR"].includes(user?.role)
      ? [
          {
            label: "Sistem",
            items: [{ id: "koneksi" as FinModule, label: "Service Endpoints", icon: IconLink, badge: 0 }],
          },
        ]
      : []),
  ];

  const revenue = data?.kpis?.total_revenue_idr ?? 0;
  const expense = data?.kpis?.total_expense_idr ?? 0;
  const netProfit = data?.kpis?.net_profit_idr ?? 0;
  const profitMargin = revenue > 0 ? Math.round((netProfit / revenue) * 100) : 0;
  const expenseRatio = revenue > 0 ? Math.min(100, Math.round((expense / revenue) * 100)) : 0;

  const agingTotal = (data?.aging_buckets || []).reduce((acc: number, item: any) => acc + (item.amount || 0), 0);

  function selectTab(next: FinModule) {
    setTab(next);
    setMobileOpen(false);
  }

  return (
    <div className="min-h-screen bg-[#F3F5F9] text-[#0F172A]">
      <div className="app-shell min-h-screen flex">
      {/* Mobile Sidebar Backdrop */}
      {mobileOpen && (
        <div
          className="no-print fixed inset-0 z-30 bg-slate-950/40 backdrop-blur-[1px] lg:hidden"
          onClick={() => setMobileOpen(false)}
        />
      )}

      {/* Clean White Enterprise Sidebar (HRM-grade precision with TelcoNusa crimson accent) */}
      <aside
        className={`no-print fixed inset-y-0 left-0 z-40 flex flex-col border-r border-[#E6E9F0] bg-white transition-all duration-200 lg:sticky lg:top-0 lg:h-screen ${
          collapsed ? "w-[76px]" : "w-[264px]"
        } ${mobileOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"}`}
      >
        <div className={`flex items-center gap-3 px-4 py-5 ${collapsed ? "justify-center" : "justify-between"}`}>
          <div className="flex items-center gap-2.5 min-w-0">
            <img
              src={collapsed ? "/brand/logos/telconusa-orbit-icon.svg" : "/brand/logos/telconusa-orbit-light.svg"}
              alt="TelcoNusa"
              className={collapsed ? "h-8 w-8 shrink-0" : "h-7 w-auto shrink-0"}
            />
            {!collapsed && (
              <div className="min-w-0 border-l border-[#E6E9F0] pl-2.5">
                <div className="font-display text-xs font-extrabold tracking-tight text-slate-900">Finance</div>
                <div className="text-[11px] font-medium text-[#8790A2]">Accounting &amp; Treasury</div>
              </div>
            )}
          </div>
          {!collapsed && (
            <button
              type="button"
              onClick={() => setCollapsed(true)}
              className="hidden h-8 w-8 place-items-center rounded-lg text-slate-400 hover:bg-[#F7F8FB] hover:text-slate-700 lg:grid cursor-pointer"
              title="Collapse sidebar"
            >
              <IconPanelLeft />
            </button>
          )}
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="grid h-8 w-8 place-items-center rounded-lg text-slate-400 hover:bg-[#F7F8FB] hover:text-slate-700 lg:hidden cursor-pointer"
          >
            <IconX />
          </button>
        </div>

        {collapsed && (
          <div className="mb-2 flex justify-center">
            <button
              type="button"
              onClick={() => setCollapsed(false)}
              className="hidden h-8 w-8 place-items-center rounded-lg text-slate-400 hover:bg-[#F7F8FB] hover:text-slate-700 lg:grid cursor-pointer"
              title="Expand sidebar"
            >
              <IconPanelLeft />
            </button>
          </div>
        )}

        <nav className="flex-1 overflow-y-auto px-3 pb-4 space-y-4">
          {navGroups.map((grp) => (
            <div key={grp.label}>
              {!collapsed && (
                <div className="mb-1.5 px-3 text-[11px] font-semibold tracking-wide text-[#8790A2]">
                  {grp.label}
                </div>
              )}
              <div className="space-y-1">
                {grp.items.map((item) => {
                  const Icon = item.icon;
                  const active = tab === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => selectTab(item.id)}
                      title={collapsed ? item.label : undefined}
                      className={`group relative flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-[13px] font-semibold transition cursor-pointer ${
                        collapsed ? "justify-center px-0" : ""
                      } ${
                        active
                          ? "bg-[#FFF1F2] text-[#E11D2E]"
                          : "text-[#5B6476] hover:bg-[#F7F8FB] hover:text-[#0F172A]"
                      }`}
                    >
                      <Icon className={`h-[18px] w-[18px] shrink-0 ${active ? "text-[#E11D2E]" : "text-[#8790A2] group-hover:text-slate-700"}`} />
                      {!collapsed && <span className="truncate">{item.label}</span>}
                      {!collapsed && item.badge > 0 && (
                        <span
                          className={`ml-auto inline-flex h-5 min-w-5 items-center justify-center rounded-full px-1.5 font-mono-num text-[11px] font-bold ${
                            active ? "bg-[#E11D2E] text-white" : "bg-slate-100 text-slate-700"
                          }`}
                        >
                          {item.badge}
                        </span>
                      )}
                      {collapsed && item.badge > 0 && (
                        <span className="absolute right-2.5 top-2 h-2 w-2 rounded-full bg-[#E11D2E]" />
                      )}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        {/* Sidebar Footer Profile */}
        <div className="border-t border-[#E6E9F0] p-3 space-y-2">
          {!collapsed && (
            <div className="rounded-xl bg-[#F7F8FB] p-2.5 space-y-2">
              <div className="flex items-center gap-2.5">
                <div className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-[#0F172A] font-display text-xs font-bold text-white">
                  {initialsOf(user?.name)}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-xs font-bold text-slate-900">{user?.name || "Memuat..."}</div>
                  <div className="truncate text-[11px] text-[#8790A2]">
                    {ROLE_LABELS[user?.role] || user?.role || "-"}
                  </div>
                </div>
              </div>
              <div className="flex flex-wrap gap-1 pt-0.5">
                {rolePermissions.map((perm) => (
                  <span
                    key={perm}
                    className="inline-flex items-center rounded-md bg-white px-1.5 py-0.5 text-[10px] font-semibold text-slate-600 ring-1 ring-slate-200/80"
                  >
                    {perm}
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className={`flex gap-1.5 ${collapsed ? "flex-col items-center" : ""}`}>
            <a
              href={buildEmployeeSsoUrl(token)}
              title="Portal Karyawan (ESS)"
              className={`inline-flex items-center justify-center gap-1.5 rounded-xl border border-[#E6E9F0] bg-white text-xs font-semibold text-slate-700 transition hover:bg-[#F7F8FB] hover:text-slate-900 ${
                collapsed ? "h-9 w-9" : "flex-1 py-2"
              }`}
            >
              <IconUser className="h-3.5 w-3.5" />
              {!collapsed && <span>Portal Karyawan</span>}
            </a>
            <button
              type="button"
              onClick={() => {
                clearAuth();
                router.push("/login");
              }}
              title="Ganti Role / Logout"
              className={`inline-flex items-center justify-center gap-1.5 rounded-xl border border-[#E6E9F0] bg-white text-xs font-semibold text-slate-600 transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-700 cursor-pointer ${
                collapsed ? "h-9 w-9" : "px-3 py-2"
              }`}
            >
              <IconSwitch className="h-3.5 w-3.5" />
              {!collapsed && <span>Ganti Role</span>}
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Sticky Top Header */}
        <header className="no-print sticky top-0 z-20 flex h-[72px] items-center justify-between gap-4 border-b border-[#E6E9F0] bg-white/95 px-4 backdrop-blur sm:px-7">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="grid h-9 w-9 place-items-center rounded-xl border border-[#E6E9F0] text-slate-600 hover:bg-[#F7F8FB] lg:hidden cursor-pointer"
              aria-label="Buka menu"
            >
              <IconMenu />
            </button>
            <div className="min-w-0">
              <h1 className="truncate font-display text-lg font-extrabold tracking-tight text-slate-900">
                {TAB_META[tab].title}
              </h1>
              <p className="hidden truncate text-xs text-[#8790A2] sm:block">{TAB_META[tab].subtitle}</p>
            </div>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            <span
              className={`hidden items-center gap-2 rounded-full px-3 py-1.5 text-xs font-semibold ring-1 ring-inset md:inline-flex ${
                data?.kpis?.trial_balance_balanced
                  ? "bg-emerald-50 text-emerald-700 ring-emerald-200/80"
                  : "bg-slate-100 text-slate-600 ring-slate-200"
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  data?.kpis?.trial_balance_balanced ? "bg-emerald-500" : "bg-slate-400"
                }`}
              />
              {data?.kpis?.trial_balance_balanced ? "Neraca Seimbang · Selisih Rp0" : "Memuat Neraca..."}
            </span>

            <button
              type="button"
              onClick={() => token && loadSummary(token, true)}
              disabled={refreshing}
              className="inline-flex h-9 items-center gap-2 rounded-xl border border-[#E6E9F0] bg-white px-3 text-xs font-semibold text-slate-700 transition hover:bg-[#F7F8FB] disabled:opacity-60 cursor-pointer"
            >
              <IconRefresh className={`h-3.5 w-3.5 ${refreshing ? "animate-spin text-[#E11D2E]" : ""}`} />
              <span className="hidden sm:inline">Refresh</span>
            </button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1520px] flex-1 space-y-6 p-4 sm:p-7">
          {/* Action-Required Alert Banner */}
          {(pendingPayroll.length > 0 || pendingPos.length > 0) && tab !== "ap" && (
            <div className="no-print animate-fade-in flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-200/90 bg-amber-50/70 px-5 py-3.5">
              <div className="flex items-center gap-3 text-xs text-amber-900">
                <span className="grid h-8 w-8 shrink-0 place-items-center rounded-xl bg-amber-100 text-amber-700">
                  <IconAlert />
                </span>
                <div>
                  <span className="font-bold">Perlu Approval: </span>
                  {pendingPayroll.length > 0 && <span>{pendingPayroll.length} Payroll HRM</span>}
                  {pendingPayroll.length > 0 && pendingPos.length > 0 && <span> · </span>}
                  {pendingPos.length > 0 && <span>{pendingPos.length} PO SCM</span>}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setTab("ap")}
                className="rounded-xl bg-amber-600 px-3.5 py-1.5 text-xs font-bold text-white transition hover:bg-amber-700 cursor-pointer"
              >
                Review Sekarang →
              </button>
            </div>
          )}

          {/* Primary KPI Cards */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {[
              {
                label: "Kas & Bank (1100)",
                val: data ? formatIDR(data.kpis.cash_balance_idr) : "—",
                sub: "Saldo kas saat ini",
                icon: IconWallet,
                tile: "bg-sky-50 text-sky-600",
                pill: "Cash",
              },
              {
                label: "Pendapatan",
                val: data ? formatIDR(data.kpis.total_revenue_idr) : "—",
                sub: `PPN 11% · ${(data?.invoices || []).length} invoice`,
                icon: IconTrendingUp,
                tile: "bg-emerald-50 text-emerald-600",
                pill: "Revenue",
              },
              {
                label: "Total Beban & HPP",
                val: data ? formatIDR(data.kpis.total_expense_idr) : "—",
                sub: revenue > 0 ? `${expenseRatio}% dari pendapatan` : "Belum ada pendapatan",
                icon: IconTrendingDown,
                tile: "bg-rose-50 text-rose-600",
                pill: `${expenseRatio}%`,
              },
              {
                label: "Laba Bersih",
                val: data ? formatIDR(data.kpis.net_profit_idr) : "—",
                sub: `Net margin ${profitMargin}%`,
                icon: IconScale,
                tile: "bg-indigo-50 text-indigo-600",
                pill: `${profitMargin >= 0 ? "+" : ""}${profitMargin}%`,
              },
            ].map((k) => {
              const Icon = k.icon;
              return (
                <div
                  key={k.label}
                  className="rounded-2xl border border-[#E6E9F0] bg-white p-5 shadow-[0_1px_2px_rgba(16,24,40,0.04)] transition hover:border-[#D5DBE6]"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <div className={`grid h-7 w-7 shrink-0 place-items-center rounded-lg ${k.tile}`}>
                        <Icon className="h-4 w-4" />
                      </div>
                      <span className="truncate text-xs font-semibold text-[#5B6476]">{k.label}</span>
                    </div>
                    <span className="shrink-0 rounded-full bg-[#F7F8FB] px-2 py-0.5 font-mono-num text-[11px] font-semibold text-[#5B6476]">
                      {k.pill}
                    </span>
                  </div>
                  <div
                    title={k.val}
                    className="mt-3 font-mono-num text-[17px] xl:text-[18px] 2xl:text-xl font-extrabold tracking-tight text-slate-900 whitespace-nowrap"
                  >
                    {loading && !data ? (
                      <span className="inline-block h-6 w-28 animate-pulse rounded-lg bg-slate-100" />
                    ) : (
                      k.val
                    )}
                  </div>
                  <div className="mt-2.5 text-[11.5px] text-[#8790A2]">{k.sub}</div>
                </div>
              );
            })}
          </div>

          {/* Secondary AR / AP Quick Strip */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <button
              type="button"
              onClick={() => setTab("ar")}
              className="flex items-center justify-between rounded-2xl border border-[#E6E9F0] bg-white px-5 py-4 text-left shadow-[0_1px_2px_rgba(16,24,40,0.04)] transition hover:border-slate-300 cursor-pointer"
            >
              <div>
                <div className="text-xs font-semibold text-[#5B6476]">Outstanding Receivable (AR)</div>
                <div className="mt-1 font-mono-num text-lg font-extrabold text-slate-900">
                  {data ? formatIDR(data.kpis.outstanding_ar_idr) : "—"}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <StatusPill
                  status={unpaidInvoicesCount > 0 ? "UNPAID" : "PAID"}
                  customLabel={unpaidInvoicesCount > 0 ? `${unpaidInvoicesCount} Unpaid` : "All Paid"}
                />
              </div>
            </button>

            <button
              type="button"
              onClick={() => setTab("ap")}
              className="flex items-center justify-between rounded-2xl border border-[#E6E9F0] bg-white px-5 py-4 text-left shadow-[0_1px_2px_rgba(16,24,40,0.04)] transition hover:border-slate-300 cursor-pointer"
            >
              <div>
                <div className="text-xs font-semibold text-[#5B6476]">Outstanding Payable (AP)</div>
                <div className="mt-1 font-mono-num text-lg font-extrabold text-slate-900">
                  {data ? formatIDR(data.kpis.outstanding_ap_idr) : "—"}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <StatusPill
                  status={apActionCount > 0 ? "PENDING" : "PAID"}
                  customLabel={apActionCount > 0 ? `${apActionCount} Pending` : "All Clear"}
                />
              </div>
            </button>
          </div>

          {/* TAB: OVERVIEW */}
          {tab === "overview" && (
            <div className="animate-fade-in grid grid-cols-1 gap-6 xl:grid-cols-12">
              <MonthlyPerformanceCard
                items={monthlySummary}
                formatPeriodLabel={formatPeriodLabel}
                onSelectPeriod={(p) => {
                  setGlPeriod(p);
                  setTab("gl");
                }}
              />

              {/* Left Stack: Income Statement + Expense Donut */}
              <div className="space-y-6 xl:col-span-4 h-fit">
                <div className="rounded-2xl border border-[#E6E9F0] bg-white p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-5">
                  <div className="flex items-center justify-between">
                    <div>
                      <h2 className="font-display text-sm font-bold text-slate-900">Laba Rugi (Income Statement)</h2>
                      <p className="text-xs text-[#8790A2]">Tahun berjalan 2026</p>
                    </div>
                    <StatusPill status="POSTED" customLabel="Auto" />
                  </div>

                  {/* Visual Ratio Bar */}
                  <div className="space-y-2 rounded-xl bg-[#F7F8FB] p-4">
                    <div className="flex items-center justify-between text-xs font-semibold">
                      <span className="text-[#5B6476]">Revenue vs Expense</span>
                      <span className="font-mono-num text-slate-900">Margin {profitMargin}%</span>
                    </div>
                    <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-slate-200/80">
                      <div
                        className="bg-emerald-500 transition-all"
                        style={{ width: `${Math.max(0, Math.min(100, 100 - expenseRatio))}%` }}
                      />
                      <div
                        className="bg-[#E11D2E] transition-all"
                        style={{ width: `${expenseRatio}%` }}
                      />
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-[#8790A2]">
                      <span className="inline-flex items-center gap-1.5">
                        <span className="h-2 w-2 rounded-full bg-emerald-500" />
                        Laba ({Math.max(0, 100 - expenseRatio)}%)
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <span className="h-2 w-2 rounded-full bg-[#E11D2E]" />
                        Beban ({expenseRatio}%)
                      </span>
                    </div>
                  </div>

                  <div className="space-y-3 text-xs">
                    <div className="flex items-center justify-between py-1">
                      <span className="text-[#5B6476]">Total Pendapatan</span>
                      <span className="font-mono-num font-bold text-emerald-700">{data ? formatIDR(revenue) : "—"}</span>
                    </div>
                    <div className="flex items-center justify-between border-t border-[#E6E9F0] pt-3">
                      <span className="text-[#5B6476]">Total Beban &amp; HPP</span>
                      <span className="font-mono-num font-bold text-rose-600">-{data ? formatIDR(expense) : "—"}</span>
                    </div>
                    <div className="flex items-center justify-between border-t border-slate-200 pt-3.5 text-sm font-extrabold">
                      <span className="text-slate-900">Laba Bersih</span>
                      <span className="font-mono-num text-[#E11D2E]">{data ? formatIDR(netProfit) : "—"}</span>
                    </div>
                  </div>
                </div>

                <ExpenseCompositionCard accounts={data?.trial_balance?.accounts || []} />
              </div>

              {/* Right Column: SAK Financial Statements (TB, Balance Sheet, Detailed P&L) */}
              <div className="xl:col-span-8">
                <FinancialStatements
                  accounts={data?.trial_balance?.accounts || []}
                  totalDebit={data?.trial_balance?.total_debit ?? 0}
                  totalCredit={data?.trial_balance?.total_credit ?? 0}
                  revenue={revenue}
                  expense={expense}
                  netProfit={netProfit}
                  tbSearch={tbSearch}
                  setTbSearch={setTbSearch}
                  tbFilter={tbFilter}
                  setTbFilter={setTbFilter}
                  onExportCsv={exportTrialBalanceCsv}
                />
              </div>
            </div>
          )}

          {/* TAB: AR */}
          {tab === "ar" && (
            <div className="animate-fade-in space-y-6">
              {!canManageAr && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-5 py-3 text-xs text-[#5B6476]">
                  <span className="inline-flex items-center gap-2">
                    <IconShield className="text-slate-500" />
                    Mode <strong className="text-slate-800">Read-Only AR</strong> ({ROLE_LABELS[role] || role}). Aksi Kirim Invoice &amp; Konfirmasi Bayar khusus Staf AR / Manajer Keuangan.
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      clearAuth();
                      router.push("/login");
                    }}
                    className="rounded-xl border border-[#E6E9F0] bg-[#F7F8FB] px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-100 cursor-pointer"
                  >
                    Ganti Role
                  </button>
                </div>
              )}

              {/* Aging Buckets */}
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
                {(data?.aging_buckets || []).map((ag: any) => {
                  const share = agingTotal > 0 ? Math.round(((ag.amount || 0) / agingTotal) * 100) : 0;
                  return (
                    <div
                      key={ag.bucket}
                      className="rounded-2xl border border-[#E6E9F0] bg-white p-4 shadow-[0_1px_2px_rgba(16,24,40,0.04)]"
                    >
                      <div className="flex items-center justify-between text-[11px] font-semibold text-[#5B6476]">
                        <span>{ag.bucket}</span>
                        <span className="font-mono-num text-[#8790A2]">{share}%</span>
                      </div>
                      <div className="mt-2 font-mono-num text-base font-extrabold text-slate-900">
                        {formatIDR(ag.amount)}
                      </div>
                      <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                        <div className="h-full rounded-full bg-[#E11D2E]" style={{ width: `${share}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Invoices Ledger */}
              <div className="rounded-2xl border border-[#E6E9F0] bg-white shadow-[0_1px_2px_rgba(16,24,40,0.04)] overflow-hidden">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E6E9F0] px-5 py-4">
                  <div>
                    <h2 className="font-display text-sm font-bold text-slate-900">
                      Daftar Invoice (AR)
                    </h2>
                    <p className="text-xs text-[#8790A2]">
                      Pembayaran yang dikonfirmasi otomatis masuk ke jurnal AR-PAY &amp; komisi referral.
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      value={arPeriod}
                      onChange={(e) => setArPeriod(e.target.value)}
                      className="h-9 rounded-xl border border-[#E6E9F0] bg-white px-3 text-xs font-semibold text-slate-700 outline-none focus:border-[#E11D2E]"
                    >
                      <option value="ALL">Semua Periode</option>
                      {periodOptions.map((p) => (
                        <option key={p} value={p}>
                          {formatPeriodLabel(p)}
                        </option>
                      ))}
                    </select>
                    <div className="relative">
                      <IconSearch className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                      <input
                        value={arSearch}
                        onChange={(e) => setArSearch(e.target.value)}
                        placeholder="Cari invoice, order, atau VA..."
                        className="h-9 w-52 rounded-xl border border-[#E6E9F0] bg-[#F7F8FB] pl-8 pr-3 text-xs outline-none transition focus:border-[#E11D2E] focus:bg-white"
                      />
                    </div>
                    <div className="inline-flex rounded-xl border border-[#E6E9F0] bg-[#F7F8FB] p-0.5 text-xs font-semibold">
                      {[
                        { id: "ALL", label: "Semua" },
                        { id: "UNPAID", label: "Unpaid" },
                        { id: "PAID", label: "Paid" },
                      ].map((f) => (
                        <button
                          key={f.id}
                          type="button"
                          onClick={() => setArFilter(f.id)}
                          className={`rounded-lg px-3 py-1.5 transition cursor-pointer ${
                            arFilter === f.id ? "bg-white text-slate-900 shadow-xs" : "text-[#5B6476] hover:text-slate-900"
                          }`}
                        >
                          {f.label}
                        </button>
                      ))}
                    </div>
                    <button
                      type="button"
                      onClick={exportInvoicesCsv}
                      className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-[#E6E9F0] bg-white px-3 text-xs font-semibold text-slate-700 transition hover:bg-[#F7F8FB] cursor-pointer"
                    >
                      <IconDownload className="h-3.5 w-3.5" />
                      Export CSV
                    </button>
                  </div>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead className="bg-[#F7F8FB] text-[#5B6476]">
                      <tr className="border-b border-[#E6E9F0]">
                        <th className="px-4 py-3 text-left font-semibold">Invoice No.</th>
                        <th className="px-4 py-3 text-left font-semibold">Order No.</th>
                        <th className="px-4 py-3 text-left font-semibold">Pelanggan</th>
                        <th className="px-4 py-3 text-left font-semibold">Virtual Account</th>
                        <th className="px-4 py-3 text-right font-semibold">Total</th>
                        <th className="px-4 py-3 text-right font-semibold">Paid</th>
                        <th className="px-4 py-3 text-left font-semibold">Status</th>
                        <th className="px-4 py-3 text-right font-semibold">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E6E9F0]">
                      {filteredInvoices.map((inv: any) => {
                        const paid = Number(inv.paid_amount || 0);
                        const remaining = Math.max(0, Number(inv.total || 0) - paid);
                        return (
                          <tr key={inv.invoice_no} className="transition hover:bg-[#F7F8FB]">
                            <td className="px-4 py-3 font-mono-num font-bold text-slate-900">
                              <button
                                type="button"
                                onClick={() => setDetailInvoice(inv)}
                                className="text-left hover:text-[#E11D2E] hover:underline cursor-pointer"
                              >
                                {inv.invoice_no}
                              </button>
                              <div className="text-[10px] font-normal text-[#8790A2]">
                                {formatPeriodLabel(inv.billing_period)}
                              </div>
                            </td>
                            <td className="px-4 py-3 font-mono-num text-slate-600">{inv.order_no}</td>
                            <td className="px-4 py-3 font-medium text-slate-800">{inv.customer_name}</td>
                            <td className="px-4 py-3 font-mono-num text-slate-600">
                              <div className="inline-flex items-center gap-1.5">
                                <span>{inv.virtual_account}</span>
                                <button
                                  type="button"
                                  onClick={() => copyVa(inv.virtual_account)}
                                  title="Copy nomor VA"
                                  className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-800 cursor-pointer"
                                >
                                  <IconCopy />
                                </button>
                              </div>
                            </td>
                            <td className="px-4 py-3 text-right font-mono-num font-bold text-slate-900">
                              {formatIDR(inv.total)}
                              <div className="text-[10px] font-normal text-[#8790A2]">
                                DPP {formatIDR(inv.subtotal)} + PPN {formatIDR(inv.tax_amount)}
                              </div>
                            </td>
                            <td className="px-4 py-3 text-right font-mono-num">
                              <div className="font-semibold text-emerald-700">{formatIDR(paid)}</div>
                              {remaining > 0 && (
                                <div className="text-[10px] text-amber-700">Sisa {formatIDR(remaining)}</div>
                              )}
                            </td>
                            <td className="px-4 py-3">
                              <StatusPill status={inv.status} />
                            </td>
                            <td className="px-4 py-3 text-right">
                              <div className="inline-flex items-center justify-end gap-1.5">
                                <button
                                  type="button"
                                  onClick={() => setDetailInvoice(inv)}
                                  title="Lihat & Print Invoice"
                                  className="grid h-8 w-8 place-items-center rounded-xl border border-[#E6E9F0] bg-white text-slate-600 transition hover:bg-slate-50 hover:text-slate-900 cursor-pointer"
                                >
                                  <IconEye className="h-3.5 w-3.5" />
                                </button>
                                {inv.status === "PAID" ? (
                                  <span className="inline-flex items-center gap-1 px-1.5 text-emerald-700 font-semibold">
                                    <IconCheck className="h-3.5 w-3.5" /> Verified
                                  </span>
                                ) : !canManageAr ? (
                                  <span className="text-[11px] text-[#8790A2]">Read-only</span>
                                ) : inv.status === "DRAFT" ? (
                                  <button
                                    type="button"
                                    disabled={busyKey === `send-${inv.invoice_no}`}
                                    onClick={() => sendInvoice(inv.invoice_no)}
                                    className="rounded-xl bg-[#0F172A] px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-slate-800 disabled:opacity-50 cursor-pointer"
                                  >
                                    {busyKey === `send-${inv.invoice_no}` ? "Mengirim..." : "Kirim Invoice"}
                                  </button>
                                ) : (
                                  <button
                                    type="button"
                                    disabled={busyKey === `inv-${inv.invoice_no}`}
                                    onClick={() => setConfirmingInvoice(inv)}
                                    className="rounded-xl bg-[#E11D2E] px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-[#BE123C] disabled:opacity-50 cursor-pointer"
                                  >
                                    Konfirmasi Bayar
                                  </button>
                                )}
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                      {filteredInvoices.length === 0 && (
                        <tr>
                          <td colSpan={8} className="px-4 py-8 text-center text-[#8790A2]">
                            Belum ada invoice.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* TAB: AP, PAYROLL & PO */}
          {tab === "ap" && (
            <div className="animate-fade-in space-y-6">
              {(!canManageAp || !canApprovePoAndPayroll) && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-5 py-3 text-xs text-[#5B6476]">
                  <span className="inline-flex items-center gap-2">
                    <IconShield className="text-slate-500" />
                    {!canManageAp ? (
                      <>
                        Mode <strong className="text-slate-800">Read-Only AP</strong> ({ROLE_LABELS[role] || role}). Pembayaran Vendor Bill khusus Staf AP / Manajer, dan Approval PO &amp; Payroll khusus Manajer Keuangan.
                      </>
                    ) : (
                      <>
                        Akses <strong className="text-slate-800">Staf AP</strong> ({ROLE_LABELS[role] || role}). Anda dapat memproses pembayaran Vendor Bill; Approval Payroll &amp; PO khusus Manajer Keuangan.
                      </>
                    )}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      clearAuth();
                      router.push("/login");
                    }}
                    className="rounded-xl border border-[#E6E9F0] bg-[#F7F8FB] px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-100 cursor-pointer"
                  >
                    Ganti Role
                  </button>
                </div>
              )}

              {/* Payroll from HRM */}
              <div className="rounded-2xl border border-[#E6E9F0] bg-white shadow-[0_1px_2px_rgba(16,24,40,0.04)] overflow-hidden">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E6E9F0] px-5 py-4">
                  <div>
                    <h2 className="font-display text-sm font-bold text-slate-900">Approval Payroll (HRM)</h2>
                    <p className="text-xs text-[#8790A2]">Approve untuk bayar gaji &amp; terbitkan slip di HRM, atau Reject untuk revisi.</p>
                  </div>
                  <StatusPill
                    status={pendingPayroll.length > 0 ? "PENDING" : "APPROVED"}
                    customLabel={`${pendingPayroll.length} Pending`}
                  />
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead className="bg-[#F7F8FB] text-[#5B6476]">
                      <tr className="border-b border-[#E6E9F0]">
                        <th className="px-4 py-3 text-left font-semibold">Periode</th>
                        <th className="px-4 py-3 text-left font-semibold">Journal No.</th>
                        <th className="px-4 py-3 text-right font-semibold">Gross Pay</th>
                        <th className="px-4 py-3 text-right font-semibold">Net Pay</th>
                        <th className="px-4 py-3 text-right font-semibold">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E6E9F0]">
                      {pendingPayroll.map((p: any) => (
                        <tr key={p.payroll_run_id} className="transition hover:bg-[#F7F8FB]">
                          <td className="px-4 py-3 font-mono-num font-bold text-slate-900">{p.payroll_run_id}</td>
                          <td className="px-4 py-3 font-mono-num text-slate-600">{p.journal_no}</td>
                          <td className="px-4 py-3 text-right font-mono-num">{formatIDR(p.gross)}</td>
                          <td className="px-4 py-3 text-right font-mono-num font-bold text-slate-900">{formatIDR(p.net_pay)}</td>
                          <td className="px-4 py-3 text-right">
                            {canApprovePoAndPayroll ? (
                              <div className="inline-flex items-center gap-2">
                                <button
                                  type="button"
                                  disabled={busyKey === `pay-${p.payroll_run_id}`}
                                  onClick={() => decidePayroll(p.payroll_run_id, "approve")}
                                  className="rounded-xl bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-emerald-700 disabled:opacity-50 cursor-pointer"
                                >
                                  Approve &amp; Pay
                                </button>
                                <button
                                  type="button"
                                  disabled={busyKey === `pay-${p.payroll_run_id}`}
                                  onClick={() => setRejectingRunId(p.payroll_run_id)}
                                  className="rounded-xl border border-[#E6E9F0] bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-700 cursor-pointer"
                                >
                                  Reject
                                </button>
                              </div>
                            ) : (
                              <span className="text-[11px] text-[#8790A2]">Khusus Manajer / Direktur</span>
                            )}
                          </td>
                        </tr>
                      ))}
                      {pendingPayroll.length === 0 && (
                        <tr>
                          <td colSpan={5} className="px-4 py-8 text-center text-[#8790A2]">
                            Tidak ada payroll yang menunggu approval.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Pending PO from SCM */}
              <div className="rounded-2xl border border-[#E6E9F0] bg-white shadow-[0_1px_2px_rgba(16,24,40,0.04)] overflow-hidden">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E6E9F0] px-5 py-4">
                  <div>
                    <h2 className="font-display text-sm font-bold text-slate-900">Approval Purchase Order (SCM)</h2>
                    <p className="text-xs text-[#8790A2]">Setujui atau tolak pengajuan PO dari divisi SCM.</p>
                  </div>
                  <StatusPill
                    status={pendingPos.length > 0 ? "PENDING" : "APPROVED"}
                    customLabel={`${pendingPos.length} Pending`}
                  />
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead className="bg-[#F7F8FB] text-[#5B6476]">
                      <tr className="border-b border-[#E6E9F0]">
                        <th className="px-4 py-3 text-left font-semibold">PO No.</th>
                        <th className="px-4 py-3 text-left font-semibold">PR No.</th>
                        <th className="px-4 py-3 text-left font-semibold">Vendor</th>
                        <th className="px-4 py-3 text-right font-semibold">Total PO</th>
                        <th className="px-4 py-3 text-left font-semibold">Approver</th>
                        <th className="px-4 py-3 text-right font-semibold">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E6E9F0]">
                      {pendingPos.map((po: any) => (
                        <tr key={po.po_no} className="transition hover:bg-[#F7F8FB]">
                          <td className="px-4 py-3 font-mono-num font-bold text-slate-900">{po.po_no}</td>
                          <td className="px-4 py-3 font-mono-num text-slate-600">{po.purchase_request_no}</td>
                          <td className="px-4 py-3 font-mono-num text-slate-700">{po.vendor_code}</td>
                          <td className="px-4 py-3 text-right font-mono-num font-bold text-slate-900">{formatIDR(po.total_amount)}</td>
                          <td className="px-4 py-3">
                            <div className="flex flex-wrap items-center gap-1">
                              {(po.required_roles || []).map((role: string, idx: number) => (
                                <span
                                  key={`${po.po_no}-${role}-${idx}`}
                                  className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-700"
                                >
                                  {ROLE_LABELS[role] || role}
                                </span>
                              ))}
                            </div>
                          </td>
                          <td className="px-4 py-3 text-right">
                            <div className="inline-flex items-center gap-2">
                                <button
                                  type="button"
                                  disabled={busyKey === `po-${po.po_no}`}
                                  onClick={() => decidePo(po.po_no, "approve")}
                                  className="rounded-xl bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-emerald-700 disabled:opacity-50 cursor-pointer"
                                >
                                  Approve
                                </button>
                                <button
                                  type="button"
                                  disabled={busyKey === `po-${po.po_no}`}
                                  onClick={() => decidePo(po.po_no, "reject")}
                                  className="rounded-xl border border-[#E6E9F0] bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-700 cursor-pointer"
                                >
                                  Reject
                                </button>
                              </div>
                            </td>
                          </tr>
                        ))}
                      {pendingPos.length === 0 && (
                        <tr>
                          <td colSpan={6} className="px-4 py-8 text-center text-[#8790A2]">
                            Tidak ada PO yang menunggu approval.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Vendor Bills */}
              <div className="rounded-2xl border border-[#E6E9F0] bg-white shadow-[0_1px_2px_rgba(16,24,40,0.04)] overflow-hidden">
                <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E6E9F0] px-5 py-4">
                  <div>
                    <h2 className="font-display text-sm font-bold text-slate-900">
                      Vendor Bills (AP) &amp; 3-Way Match
                    </h2>
                    <p className="text-xs text-[#8790A2]">Tagihan bisa dibayar setelah Goods Receipt diterima SCM (3-Way Match).</p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <div className="relative">
                      <IconSearch className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                      <input
                        value={apSearch}
                        onChange={(e) => setApSearch(e.target.value)}
                        placeholder="Cari bill, PO, atau vendor..."
                        className="h-9 w-52 rounded-xl border border-[#E6E9F0] bg-[#F7F8FB] pl-8 pr-3 text-xs outline-none transition focus:border-[#E11D2E] focus:bg-white"
                      />
                    </div>
                    <div className="inline-flex rounded-xl border border-[#E6E9F0] bg-[#F7F8FB] p-0.5 text-xs font-semibold">
                      {[
                        { id: "ALL", label: "Semua" },
                        { id: "OPEN", label: "Open" },
                        { id: "PAID", label: "Paid" },
                      ].map((f) => (
                        <button
                          key={f.id}
                          type="button"
                          onClick={() => setApFilter(f.id)}
                          className={`rounded-lg px-3 py-1.5 transition cursor-pointer ${
                            apFilter === f.id ? "bg-white text-slate-900 shadow-xs" : "text-[#5B6476] hover:text-slate-900"
                          }`}
                        >
                          {f.label}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead className="bg-[#F7F8FB] text-[#5B6476]">
                      <tr className="border-b border-[#E6E9F0]">
                        <th className="px-4 py-3 text-left font-semibold">Bill No.</th>
                        <th className="px-4 py-3 text-left font-semibold">PO No.</th>
                        <th className="px-4 py-3 text-left font-semibold">Vendor</th>
                        <th className="px-4 py-3 text-right font-semibold">Subtotal</th>
                        <th className="px-4 py-3 text-right font-semibold">PPN</th>
                        <th className="px-4 py-3 text-right font-semibold">Total</th>
                        <th className="px-4 py-3 text-left font-semibold">3-Way Match</th>
                        <th className="px-4 py-3 text-left font-semibold">Status</th>
                        <th className="px-4 py-3 text-right font-semibold">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E6E9F0]">
                      {filteredVendorBills.map((b: any) => (
                        <tr key={b.bill_no} className="transition hover:bg-[#F7F8FB]">
                          <td className="px-4 py-3 font-mono-num font-bold text-slate-900">{b.bill_no}</td>
                          <td className="px-4 py-3 font-mono-num text-slate-600">{b.po_no}</td>
                          <td className="px-4 py-3 font-mono-num text-slate-700">{b.vendor_code}</td>
                          <td className="px-4 py-3 text-right font-mono-num">{formatIDR(b.subtotal)}</td>
                          <td className="px-4 py-3 text-right font-mono-num text-slate-600">{formatIDR(b.tax_amount)}</td>
                          <td className="px-4 py-3 text-right font-mono-num font-bold text-slate-900">{formatIDR(b.total)}</td>
                          <td className="px-4 py-3">
                            {(() => {
                              const matchUpper = String(b.match_status || "").toUpperCase();
                              const isMatched = matchUpper === "MATCHED";
                              const isMismatch = matchUpper === "MISMATCH";
                              const isPaid = String(b.status || "").toUpperCase() === "PAID";
                              const steps = [
                                { key: "PO", done: true, warn: false },
                                { key: "GR", done: isMatched, warn: isMismatch },
                                { key: "Paid", done: isPaid, warn: false },
                              ];
                              return (
                                <div
                                  className="inline-flex items-center gap-1 whitespace-nowrap"
                                  title={`3-Way Match: ${b.match_status || "PENDING"}`}
                                >
                                  {steps.map((st, idx) => (
                                    <div key={st.key} className="inline-flex items-center gap-1">
                                      <span
                                        className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-bold ${
                                          st.warn
                                            ? "border-rose-200 bg-rose-50 text-rose-700"
                                            : st.done
                                            ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                                            : "border-slate-200 bg-slate-50 text-slate-400"
                                        }`}
                                      >
                                        <span
                                          className={`h-1.5 w-1.5 rounded-full ${
                                            st.warn ? "bg-rose-500" : st.done ? "bg-emerald-500" : "bg-slate-300"
                                          }`}
                                        />
                                        {st.key}
                                      </span>
                                      {idx < steps.length - 1 && (
                                        <span className={`h-[1.5px] w-2 ${st.done ? "bg-emerald-300" : "bg-slate-200"}`} />
                                      )}
                                    </div>
                                  ))}
                                </div>
                              );
                            })()}
                          </td>
                          <td className="px-4 py-3">
                            <StatusPill status={b.status} />
                          </td>
                          <td className="px-4 py-3 text-right">
                            {b.status === "PAID" ? (
                              <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold">
                                <IconCheck className="h-3.5 w-3.5" /> Paid
                              </span>
                            ) : !canManageAp ? (
                              <span className="text-[11px] text-[#8790A2]">Khusus Staf AP / Manajer</span>
                            ) : (
                              <button
                                type="button"
                                disabled={busyKey === `bill-${b.bill_no}`}
                                onClick={() => payVendorBill(b.bill_no)}
                                className="rounded-xl bg-[#0F172A] px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-[#E11D2E] disabled:opacity-50 cursor-pointer"
                              >
                                {busyKey === `bill-${b.bill_no}` ? "Membayar..." : "Bayar Vendor"}
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                      {filteredVendorBills.length === 0 && (
                        <tr>
                          <td colSpan={9} className="px-4 py-8 text-center text-[#8790A2]">
                            Belum ada vendor bill.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {/* TAB: GL & PERIODS */}
          {tab === "gl" && (
            <div className="animate-fade-in grid grid-cols-1 gap-6 xl:grid-cols-12">
              <div className="rounded-2xl border border-[#E6E9F0] bg-white shadow-[0_1px_2px_rgba(16,24,40,0.04)] xl:col-span-8 overflow-hidden">
                <div className="border-b border-[#E6E9F0]">
                  <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
                    <div>
                      <h2 className="font-display text-sm font-bold text-slate-900">General Ledger (Jurnal Otomatis)</h2>
                      <p className="text-xs text-[#8790A2]">Klik baris jurnal untuk lihat detail Debit &amp; Kredit.</p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <select
                        value={glPeriod}
                        onChange={(e) => setGlPeriod(e.target.value)}
                        className="h-9 rounded-xl border border-[#E6E9F0] bg-white px-3 text-xs font-semibold text-slate-700 outline-none focus:border-[#E11D2E]"
                      >
                        <option value="ALL">Semua Periode</option>
                        {periodOptions.map((p) => (
                          <option key={p} value={p}>
                            {formatPeriodLabel(p)}
                          </option>
                        ))}
                      </select>
                      <div className="relative">
                        <IconSearch className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                        <input
                          value={glSearch}
                          onChange={(e) => setGlSearch(e.target.value)}
                          placeholder="Cari journal no., rule, atau keterangan..."
                          className="h-9 w-52 rounded-xl border border-[#E6E9F0] bg-[#F7F8FB] pl-8 pr-3 text-xs outline-none transition focus:border-[#E11D2E] focus:bg-white"
                        />
                      </div>
                      <button
                        type="button"
                        onClick={toggleExpandAll}
                        className="h-9 rounded-xl border border-[#E6E9F0] bg-white px-3 text-xs font-semibold text-slate-700 transition hover:bg-[#F7F8FB] cursor-pointer"
                      >
                        {allVisibleExpanded ? "Collapse All" : "Expand All"}
                      </button>
                      <button
                        type="button"
                        onClick={exportJournalsCsv}
                        className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-[#E6E9F0] bg-white px-3 text-xs font-semibold text-slate-700 transition hover:bg-[#F7F8FB] cursor-pointer"
                      >
                        <IconDownload className="h-3.5 w-3.5" />
                        Export CSV
                      </button>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5 border-t border-[#E6E9F0] bg-[#F7F8FB]/60 px-5 py-2.5">
                    {[
                      { id: "ALL", label: "Semua" },
                      { id: "AR", label: "AR" },
                      { id: "REVENUE", label: "Revenue" },
                      { id: "AP", label: "AP" },
                      { id: "PAYROLL", label: "Payroll" },
                      { id: "COMMISSION", label: "Komisi" },
                      { id: "OTHER", label: "Aset & Pajak" },
                    ].map((chip) => (
                      <button
                        key={chip.id}
                        type="button"
                        onClick={() => setGlSource(chip.id)}
                        className={`rounded-full px-3 py-1 text-[11px] font-semibold transition cursor-pointer ${
                          glSource === chip.id
                            ? "bg-slate-900 text-white shadow-xs"
                            : "border border-[#E6E9F0] bg-white text-[#5B6476] hover:text-slate-900"
                        }`}
                      >
                        {chip.label}
                      </button>
                    ))}
                    <span className="ml-auto text-[11px] font-medium text-[#8790A2]">
                      {filteredJournals.length} jurnal
                    </span>
                  </div>
                </div>

                <div className="divide-y divide-[#E6E9F0]">
                  {filteredJournals.map((j: any) => {
                    const isOpen = Boolean(expandedMap[j.journal_no]);
                    const totD = (j.lines || []).reduce((s: number, l: any) => s + (l.debit || 0), 0);
                    const totC = (j.lines || []).reduce((s: number, l: any) => s + (l.credit || 0), 0);
                    return (
                      <div key={j.journal_no} className="p-4 transition hover:bg-[#F7F8FB]/60">
                        <button
                          type="button"
                          onClick={() => setExpandedMap((prev) => ({ ...prev, [j.journal_no]: !isOpen }))}
                          className="flex w-full items-center justify-between gap-3 text-left cursor-pointer"
                        >
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-mono-num text-xs font-bold text-slate-900">{j.journal_no}</span>
                              <span className="font-mono-num text-[11px] text-[#5B6476]">{j.entry_date}</span>
                              <span className="rounded-md bg-rose-50 px-2 py-0.5 font-mono-num text-[10px] font-bold text-[#E11D2E]">
                                {j.rule_code}
                              </span>
                              <span className="font-mono-num text-[11px] text-[#8790A2]">
                                {j.source_type} ({j.source_id})
                              </span>
                            </div>
                            <div className="mt-1 text-xs text-[#5B6476]">{j.description}</div>
                          </div>
                          <div className="flex items-center gap-2.5 shrink-0">
                            <StatusPill status={j.status} />
                            <IconChevronDown
                              className={`h-4 w-4 text-slate-400 transition-transform ${isOpen ? "rotate-180" : ""}`}
                            />
                          </div>
                        </button>

                        {isOpen && (
                          <div className="mt-3 overflow-hidden rounded-xl border border-[#E6E9F0] bg-[#F7F8FB]">
                            <table className="w-full text-xs">
                              <thead className="border-b border-[#E6E9F0] text-[#5B6476]">
                                <tr>
                                  <th className="px-3.5 py-2 text-left font-semibold">Akun</th>
                                  <th className="px-3.5 py-2 text-right font-semibold">Debit</th>
                                  <th className="px-3.5 py-2 text-right font-semibold">Kredit</th>
                                </tr>
                              </thead>
                              <tbody className="divide-y divide-[#E6E9F0] bg-white">
                                {(j.lines || []).map((ln: any, idx: number) => (
                                  <tr key={idx}>
                                    <td className="px-3.5 py-2">
                                      <span className="font-mono-num font-bold text-slate-900">{ln.account_code}</span>{" "}
                                      <span className="text-slate-700">{ln.account_name}</span>
                                    </td>
                                    <td className="px-3.5 py-2 text-right font-mono-num">
                                      {ln.debit ? formatIDR(ln.debit) : <span className="text-slate-300">—</span>}
                                    </td>
                                    <td className="px-3.5 py-2 text-right font-mono-num">
                                      {ln.credit ? formatIDR(ln.credit) : <span className="text-slate-300">—</span>}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                              <tfoot className="border-t border-[#E6E9F0] bg-[#F7F8FB] font-mono-num font-bold text-slate-900">
                                <tr>
                                  <td className="px-3.5 py-2 text-right text-[11px] text-[#5B6476]">Total</td>
                                  <td className="px-3.5 py-2 text-right">{formatIDR(totD)}</td>
                                  <td className="px-3.5 py-2 text-right">{formatIDR(totC)}</td>
                                </tr>
                              </tfoot>
                            </table>
                          </div>
                        )}
                      </div>
                    );
                  })}
                  {filteredJournals.length === 0 && (
                    <div className="px-5 py-10 text-center text-xs text-[#8790A2]">
                      Tidak ada jurnal yang cocok dengan pencarian.
                    </div>
                  )}
                </div>
              </div>

              {/* Fiscal Period Locks */}
              <div className="rounded-2xl border border-[#E6E9F0] bg-white p-5 shadow-[0_1px_2px_rgba(16,24,40,0.04)] xl:col-span-4 h-fit space-y-4">
                <div>
                  <h2 className="font-display text-sm font-bold text-slate-900">Fiscal Period</h2>
                  <p className="mt-0.5 text-xs text-[#8790A2]">
                    Periode yang di-lock otomatis menolak posting jurnal baru.
                  </p>
                </div>
                <div className="space-y-2.5">
                  {(data?.fiscal_periods || []).map((fp: any) => {
                    const locked = fp.status === "LOCKED";
                    return (
                      <div
                        key={fp.period_code}
                        className="flex items-center justify-between rounded-xl border border-[#E6E9F0] bg-[#F7F8FB] px-3.5 py-3 text-xs"
                      >
                        <div className="flex items-center gap-2.5">
                          <span
                            className={`grid h-8 w-8 place-items-center rounded-lg ${
                              locked ? "bg-rose-50 text-rose-600" : "bg-emerald-50 text-emerald-600"
                            }`}
                          >
                            {locked ? <IconLock /> : <IconUnlock />}
                          </span>
                          <div>
                            <div className="font-mono-num font-bold text-slate-900">{fp.period_code}</div>
                            <div className="mt-0.5">
                              <StatusPill status={fp.status} />
                            </div>
                          </div>
                        </div>
                        {canManagePeriods ? (
                          <button
                            type="button"
                            disabled={busyKey === `fp-${fp.period_code}`}
                            onClick={() => togglePeriod(fp.period_code)}
                            className="rounded-xl border border-[#D5DBE6] bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
                          >
                            {locked ? "Unlock" : "Lock"}
                          </button>
                        ) : (
                          <span className="text-[11px] text-[#8790A2]">Read-only</span>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          )}

          {/* TAB: BUDGET */}
          {tab === "budget" && (
            <div className="animate-fade-in grid grid-cols-1 gap-6 xl:grid-cols-12">
              <div className="rounded-2xl border border-[#E6E9F0] bg-white p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] xl:col-span-7 space-y-5">
                <div>
                  <h2 className="font-display text-sm font-bold text-slate-900">
                    Budget &amp; Cost Center (2026)
                  </h2>
                  <p className="text-xs text-[#8790A2]">Pemakaian budget (Committed PO + Realized) terhadap alokasi tahunan.</p>
                </div>

                <div className="space-y-4">
                  {(data?.budgets || []).map((b: any) => {
                    const used = (b.committed_amount || 0) + (b.realized_amount || 0);
                    const remaining = Math.max(0, (b.allocated_amount || 0) - used);
                    const pct = Math.min(100, Math.round((used / Math.max(1, b.allocated_amount)) * 100));
                    const barColor = pct >= 90 ? "bg-rose-500" : pct >= 70 ? "bg-amber-500" : "bg-emerald-500";
                    return (
                      <div key={b.cost_center_code} className="rounded-xl border border-[#E6E9F0] bg-[#F7F8FB] p-4 space-y-2.5">
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                          <span className="font-mono-num font-bold text-slate-900">{b.cost_center_code}</span>
                          <span className="font-mono-num font-bold text-slate-800">
                            {formatIDR(used)} <span className="font-normal text-[#8790A2]">/ {formatIDR(b.allocated_amount)}</span> ({pct}%)
                          </span>
                        </div>
                        <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-200/80">
                          <div className={`h-full rounded-full transition-all ${barColor}`} style={{ width: `${pct}%` }} />
                        </div>
                        <div className="flex flex-wrap justify-between gap-2 text-[11px] text-[#5B6476] font-mono-num">
                          <span>Committed: {formatIDR(b.committed_amount || 0)}</span>
                          <span>Realized: {formatIDR(b.realized_amount || 0)}</span>
                          <span className="font-semibold text-slate-800">Sisa: {formatIDR(remaining)}</span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="rounded-2xl border border-[#E6E9F0] bg-white p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] xl:col-span-5 h-fit space-y-4">
                <div>
                  <h2 className="font-display text-sm font-bold text-slate-900">
                    Cek Budget (API Simulator)
                  </h2>
                  <p className="text-xs text-[#8790A2]">
                    Tes ketersediaan sisa budget sebelum membuat pengajuan belanja.
                  </p>
                </div>

                <form onSubmit={checkBudgetSim} className="space-y-3.5">
                  <div>
                    <label className="mb-1.5 block text-xs font-semibold text-slate-700">Cost Center</label>
                    <select
                      value={simCC}
                      onChange={(e) => setSimCC(e.target.value)}
                      className="w-full rounded-xl border border-[#D5DBE6] bg-[#F7F8FB] px-3.5 py-2.5 text-xs font-medium text-slate-900 outline-none focus:border-[#E11D2E] focus:bg-white"
                    >
                      <option value="CC-SCM">CC-SCM (Pengadaan Barang)</option>
                      <option value="CC-OPS">CC-OPS (Operasional &amp; Teknisi)</option>
                      <option value="CC-SALES">CC-SALES (Komisi &amp; Marketing)</option>
                      <option value="CC-HR">CC-HR (Rekrutmen &amp; SDM)</option>
                    </select>
                  </div>

                  <div>
                    <label className="mb-1.5 block text-xs font-semibold text-slate-700">Nominal Pengajuan (Rp)</label>
                    <input
                      type="number"
                      value={simAmount}
                      onChange={(e) => setSimAmount(Number(e.target.value))}
                      className="w-full rounded-xl border border-[#D5DBE6] bg-[#F7F8FB] px-3.5 py-2.5 font-mono-num text-xs font-semibold text-slate-900 outline-none focus:border-[#E11D2E] focus:bg-white"
                    />
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {[5000000, 15000000, 50000000, 150000000].map((amt) => (
                        <button
                          key={amt}
                          type="button"
                          onClick={() => setSimAmount(amt)}
                          className="rounded-lg border border-[#E6E9F0] bg-[#F7F8FB] px-2.5 py-1 font-mono-num text-[11px] font-semibold text-slate-600 hover:bg-slate-100 cursor-pointer"
                        >
                          {formatIDR(amt)}
                        </button>
                      ))}
                    </div>
                  </div>

                  <button
                    type="submit"
                    disabled={busyKey === "sim-budget"}
                    className="w-full rounded-xl bg-[#0F172A] py-2.5 text-xs font-bold text-white transition hover:bg-[#E11D2E] disabled:opacity-50 cursor-pointer"
                  >
                    {busyKey === "sim-budget" ? "Mengecek..." : "Cek Budget"}
                  </button>
                </form>

                {simResult && (
                  <div
                    className={`rounded-xl border p-4 text-xs ${
                      simResult.approved
                        ? "border-emerald-200 bg-emerald-50/70 text-emerald-900"
                        : "border-rose-200 bg-rose-50/70 text-rose-900"
                    }`}
                  >
                    <div className="flex items-center justify-between font-bold">
                      <span>Status Budget</span>
                      <StatusPill status={simResult.approved ? "APPROVED" : "REJECTED"} />
                    </div>
                    <div className="mt-2 font-mono-num text-xs">
                      Sisa budget saat ini: <strong>{formatIDR(simResult.remaining)}</strong>
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB: KONEKSI LAYANAN */}
          {tab === "koneksi" && (
            <div className="animate-fade-in max-w-3xl rounded-2xl border border-[#E6E9F0] bg-white p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-5">
              <div>
                <h2 className="font-display text-sm font-bold text-slate-900">Service Endpoints</h2>
                <p className="mt-0.5 text-xs text-[#8790A2]">
                  Isi URL server (lokal / ngrok) untuk CRM, HRM, dan SCM. Langsung aktif tanpa restart.
                </p>
              </div>

              <div className="space-y-3">
                {[
                  { name: "crm", label: "CRM API", desc: "Sinkronisasi invoice & data order pelanggan" },
                  { name: "hrm", label: "HRM API", desc: "Login karyawan (SSO) & approval payroll" },
                  { name: "scm", label: "SCM API", desc: "Approval PO & notifikasi pembayaran vendor" },
                ].map((svc) => {
                  const test = endpointTests[svc.name];
                  return (
                    <div key={svc.name} className="rounded-xl border border-[#E6E9F0] bg-[#F7F8FB] p-4 space-y-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <div className="text-xs font-bold text-slate-900">{svc.label}</div>
                          <div className="text-[11px] text-[#8790A2]">{svc.desc}</div>
                        </div>
                        {test && (
                          <StatusPill
                            status={test.ok ? "APPROVED" : "REJECTED"}
                            customLabel={test.ok ? `Terhubung · ${test.latency_ms} ms` : `Gagal · ${test.detail}`}
                          />
                        )}
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <input
                          value={endpoints[svc.name] || ""}
                          onChange={(e) => setEndpoints({ ...endpoints, [svc.name]: e.target.value })}
                          placeholder="https://xxxx.ngrok-free.dev"
                          className="min-w-0 flex-1 rounded-xl border border-[#D5DBE6] bg-white px-3.5 py-2 font-mono-num text-xs outline-none focus:border-[#E11D2E]"
                        />
                        <button
                          type="button"
                          disabled={busyKey === `test-${svc.name}`}
                          onClick={() => testEndpoint(svc.name)}
                          className="rounded-xl border border-[#D5DBE6] bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
                        >
                          {busyKey === `test-${svc.name}` ? "Testing..." : "Test"}
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="flex justify-end pt-1">
                <button
                  type="button"
                  disabled={busyKey === "save-endpoints"}
                  onClick={saveEndpoints}
                  className="rounded-xl bg-[#E11D2E] px-5 py-2.5 text-xs font-bold text-white shadow-sm shadow-rose-600/20 transition hover:bg-[#BE123C] disabled:opacity-50 cursor-pointer"
                >
                  {busyKey === "save-endpoints" ? "Menyimpan..." : "Simpan URL"}
                </button>
              </div>
            </div>
          )}
        </main>
        </div>
      </div>

      {/* Invoice Preview Modal (Printable) */}
      {detailInvoice && (
        <InvoiceDetailModal
          invoice={detailInvoice}
          canManageAr={canManageAr}
          busyKey={busyKey}
          onClose={() => setDetailInvoice(null)}
          onCopyVa={copyVa}
          onSendInvoice={sendInvoice}
          onConfirmPayment={(inv) => setConfirmingInvoice(inv)}
        />
      )}

      {/* Confirm AR Payment Modal */}
      {confirmingInvoice && (
        <ConfirmPaymentModal
          invoice={confirmingInvoice}
          busy={busyKey === `inv-${confirmingInvoice.invoice_no}`}
          onCancel={() => setConfirmingInvoice(null)}
          onConfirm={(amt, ref) => confirmPayment(confirmingInvoice.invoice_no, amt, ref)}
        />
      )}

      {/* Reject Payroll Modal */}
      {rejectingRunId && (
        <RejectModal
          runId={rejectingRunId}
          busy={busyKey === `pay-${rejectingRunId}`}
          onCancel={() => setRejectingRunId(null)}
          onConfirm={(note) => decidePayroll(rejectingRunId, "reject", note)}
        />
      )}

      {/* Floating Toasts */}
      <div className="no-print">
        <ToastStack
          items={toasts}
          onDismiss={(id) => setToasts((prev) => prev.filter((item) => item.id !== id))}
        />
      </div>
    </div>
  );
}
