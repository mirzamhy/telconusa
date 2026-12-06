"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CRM_API, CRM_MANAGER_ROLES, buildEmployeeSsoUrl, clearAuth, formatIDR, getAuth } from "@/lib/auth";

export default function CRMManagerDashboardPage() {
  const router = useRouter();
  const [user, setUser] = useState<any>(null);
  const [token, setToken] = useState<string | null>(null);
  const [data, setData] = useState<any>(null);
  const [techs, setTechs] = useState<any[]>([]);
  const [activeNav, setActiveNav] = useState<"tickets" | "orders" | "techs" | "create">("tickets");
  const [orderFilter, setOrderFilter] = useState<string>("ALL");
  const [ticketFilter, setTicketFilter] = useState<string>("ALL");
  const [typeFilter, setTypeFilter] = useState<string>("ALL");
  const [search, setSearch] = useState<string>("");
  const [selectedTicket, setSelectedTicket] = useState<any>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [lastSync, setLastSync] = useState<string>("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [newTicket, setNewTicket] = useState({
    subscription_code: "",
    type: "COMPLAINT",
    subject: "",
    description: "",
  });

  async function load(t: string) {
    setErr(null);
    const [sumRes, techRes] = await Promise.all([
      fetch(`${CRM_API}/api/v1/dashboard/summary`, {
        headers: { Authorization: `Bearer ${t}` },
        cache: "no-store",
      }),
      fetch(`${CRM_API}/api/v1/technicians/available`, {
        headers: { Authorization: `Bearer ${t}` },
        cache: "no-store",
      }),
    ]);

    if (sumRes.status === 401 || sumRes.status === 403) {
      clearAuth();
      router.replace("/login");
      return;
    }
    if (sumRes.ok) setData(await sumRes.json());
    if (techRes.ok) setTechs(await techRes.json());
    setLastSync(new Date().toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit", second: "2-digit" }));
  }

  useEffect(() => {
    const { token: t, user: u } = getAuth();
    if (!t || !u || !CRM_MANAGER_ROLES.includes(u.role)) {
      router.replace("/login");
      return;
    }
    setToken(t);
    setUser(u);
    load(t);
  }, []);

  async function openDetail(ticketCode: string) {
    if (!token) return;
    setDetailLoading(true);
    try {
      const res = await fetch(`${CRM_API}/api/v1/tickets/${ticketCode}`, {
        headers: { Authorization: `Bearer ${token}` },
        cache: "no-store",
      });
      if (res.ok) setSelectedTicket(await res.json());
    } finally {
      setDetailLoading(false);
    }
  }

  async function assignTech(ticketCode: string, techCode: string) {
    if (!token || !techCode) return;
    setMsg(null);
    setErr(null);
    const res = await fetch(`${CRM_API}/api/v1/tickets/${ticketCode}/assign`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({ technician_employee_id: techCode }),
    });
    if (res.ok) {
      setMsg(`Teknisi ${techCode} berhasil ditugaskan ke ${ticketCode} (event ticket.assigned dikirim ke HRM & SCM).`);
      load(token);
      if (selectedTicket?.ticket_code === ticketCode) openDetail(ticketCode);
    } else {
      const body = await res.json().catch(() => ({}));
      setErr(body.detail?.message || body.detail || `Gagal menugaskan teknisi (${res.status})`);
    }
  }

  async function createTicket(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    setMsg(null);
    setErr(null);
    const res = await fetch(`${CRM_API}/api/v1/tickets`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify(newTicket),
    });
    if (res.ok) {
      const created = await res.json();
      setMsg(`Tiket ${created.ticket_code} (${created.type}) berhasil dibuat dan masuk antrean.`);
      setNewTicket({ subscription_code: "", type: "COMPLAINT", subject: "", description: "" });
      setActiveNav("tickets");
      load(token);
    } else {
      const body = await res.json().catch(() => ({}));
      setErr(body.detail?.message || body.detail || `Gagal membuat tiket (${res.status})`);
    }
  }

  const q = search.trim().toLowerCase();
  const orders = (data?.orders || []).filter((o: any) => orderFilter === "ALL" || o.status === orderFilter);
  const tickets = (data?.tickets || []).filter((t: any) => {
    const okStatus = ticketFilter === "ALL" || t.status === ticketFilter;
    const okType = typeFilter === "ALL" || t.type === typeFilter;
    const okSearch =
      !q ||
      t.ticket_code.toLowerCase().includes(q) ||
      (t.customer_name || "").toLowerCase().includes(q) ||
      (t.subscription_code || "").toLowerCase().includes(q);
    return okStatus && okType && okSearch;
  });
  const canAssign = user?.role === "CRM_MANAGER" || user?.role === "DIRECTOR";

  return (
    <div className="min-h-screen bg-[#F5F7FA] text-slate-900 flex">
      {/* Left Enterprise Sidebar */}
      <aside className="hidden lg:flex w-64 bg-[#0B1221] text-slate-200 flex-col justify-between p-5 shrink-0">
        <div className="space-y-6">
          <div className="flex items-center gap-2.5 pb-4 border-b border-white/10">
            <img src="/brand/logos/telconusa-orbit-dark.svg" alt="TelcoNusa" className="h-8 w-auto" />
          </div>

          <div className="space-y-1">
            <div className="px-3 text-[10px] font-bold uppercase tracking-widest text-slate-500 mb-2">
              CRM Command Center
            </div>
            {[
              { id: "tickets", label: "Tiket & Penugasan", count: data?.kpis?.open_tickets },
              { id: "orders", label: "Pipeline Order", count: (data?.orders || []).length },
              { id: "techs", label: "Ketersediaan Teknisi", count: techs.length },
              { id: "create", label: "+ Buat Tiket Baru" },
            ].map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveNav(item.id as any)}
                className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl text-xs font-semibold cursor-pointer transition ${
                  activeNav === item.id
                    ? "bg-[#E11D2E] text-white shadow-md shadow-red-900/30"
                    : "text-slate-300 hover:bg-white/5 hover:text-white"
                }`}
              >
                <span>{item.label}</span>
                {item.count !== undefined && (
                  <span className={`px-2 py-0.5 rounded-full text-[10px] font-mono-num font-bold ${
                    activeNav === item.id ? "bg-white/20 text-white" : "bg-white/10 text-slate-300"
                  }`}>
                    {item.count}
                  </span>
                )}
              </button>
            ))}
          </div>

          <div className="space-y-1.5 pt-4 border-t border-white/10 text-xs">
            <div className="px-3 text-[10px] font-bold uppercase tracking-widest text-slate-500 mb-1">
              Navigasi Portal
            </div>
            <Link href="/teknisi" className="block px-3.5 py-2 rounded-xl text-slate-300 hover:bg-white/5 hover:text-white">
              Portal Teknisi Lapangan →
            </Link>
            <a href={buildEmployeeSsoUrl(token)} className="block px-3.5 py-2 rounded-xl text-slate-300 hover:bg-white/5 hover:text-white">
              Portal Karyawan (HRM ESS) ↗
            </a>
          </div>
        </div>

        <div className="pt-4 border-t border-white/10 space-y-3">
          <div className="px-2">
            <div className="text-xs font-bold text-white truncate">{user?.name}</div>
            <div className="text-[11px] text-slate-400">{user?.role} · {user?.code}</div>
          </div>
          <button
            onClick={() => { clearAuth(); router.push("/login"); }}
            className="w-full py-2 rounded-xl border border-white/15 hover:bg-white/10 text-xs font-semibold text-slate-200 cursor-pointer"
          >
            Keluar
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Topbar */}
        <header className="bg-white border-b border-slate-200/80 px-5 sm:px-7 h-16 flex items-center justify-between gap-4 sticky top-0 z-30">
          <div className="flex items-center gap-3">
            <img src="/brand/logos/telconusa-orbit-light.svg" alt="TelcoNusa" className="h-7 w-auto lg:hidden" />
            <div>
              <h1 className="font-display text-sm sm:text-base font-extrabold text-slate-900">
                CRM Operations &amp; Dispatch Console
              </h1>
              <div className="text-[11px] text-slate-500">
                Sinkronisasi langsung dengan HRM &amp; SCM {lastSync ? `· Update ${lastSync}` : ""}
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2.5 text-xs">
            <button
              type="button"
              onClick={() => token && load(token)}
              className="px-3.5 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 font-bold text-slate-700 cursor-pointer"
            >
              ↻ Refresh
            </button>
            <button
              type="button"
              onClick={() => setActiveNav("create")}
              className="px-4 py-2 rounded-xl bg-[#E11D2E] hover:bg-[#BE123C] text-white font-bold cursor-pointer"
            >
              + Tiket Baru
            </button>
          </div>
        </header>

        <main className="p-5 sm:p-7 space-y-6 max-w-7xl w-full mx-auto">
          {/* Mobile Tab Bar */}
          <div className="flex lg:hidden flex-wrap gap-1.5">
            {[
              { id: "tickets", label: "Tiket" },
              { id: "orders", label: "Orders" },
              { id: "techs", label: "Teknisi" },
              { id: "create", label: "+ Tiket" },
            ].map((item) => (
              <button
                key={item.id}
                onClick={() => setActiveNav(item.id as any)}
                className={`px-3 py-1.5 rounded-lg text-xs font-bold ${
                  activeNav === item.id ? "bg-[#E11D2E] text-white" : "bg-white border border-slate-200 text-slate-700"
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>

          {msg && <div className="rounded-2xl bg-emerald-50 border border-emerald-200 px-5 py-3.5 text-xs font-semibold text-emerald-800">{msg}</div>}
          {err && <div className="rounded-2xl bg-rose-50 border border-rose-200 px-5 py-3.5 text-xs font-semibold text-rose-800">{err}</div>}

          {/* KPI Strip */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            {[
              { label: "Total Pelanggan", val: data?.kpis?.total_customers ?? "-", accent: "border-l-slate-900" },
              { label: "Langganan Aktif", val: data?.kpis?.active_subscriptions ?? "-", accent: "border-l-emerald-600" },
              { label: "Tiket Terbuka", val: data?.kpis?.open_tickets ?? "-", accent: "border-l-[#E11D2E]" },
              { label: "Rata-rata Rating", val: data?.kpis ? `${data.kpis.avg_technician_rating} / 5 ★` : "-", accent: "border-l-amber-500" },
            ].map((k) => (
              <div key={k.label} className={`bg-white rounded-2xl border border-slate-200/80 border-l-4 ${k.accent} p-4 shadow-xs`}>
                <div className="text-xs font-medium text-slate-500">{k.label}</div>
                <div className="font-mono-num text-2xl font-extrabold text-slate-900 mt-1">{k.val}</div>
              </div>
            ))}
          </div>

          {/* VIEW: TICKETS */}
          {activeNav === "tickets" && (
            <div className="bg-white rounded-2xl border border-slate-200/80 shadow-xs overflow-hidden">
              <div className="p-5 border-b border-slate-100 flex flex-col md:flex-row md:items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Cari tiket, pelanggan, SUB-..."
                    className="rounded-xl bg-slate-50 border border-slate-200 px-3.5 py-2 text-xs w-60 outline-none focus:border-[#E11D2E]"
                  />
                  <select
                    value={typeFilter}
                    onChange={(e) => setTypeFilter(e.target.value)}
                    className="rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700"
                  >
                    <option value="ALL">Semua Tipe</option>
                    <option value="INSTALLATION">INSTALLATION</option>
                    <option value="MAINTENANCE">MAINTENANCE</option>
                    <option value="COMPLAINT">COMPLAINT</option>
                  </select>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {["ALL", "OPEN", "ASSIGNED", "IN_PROGRESS", "RESOLVED"].map((st) => (
                    <button
                      key={st}
                      onClick={() => setTicketFilter(st)}
                      className={`px-3 py-1.5 rounded-lg text-[11px] font-bold cursor-pointer transition ${
                        ticketFilter === st ? "bg-[#E11D2E] text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                      }`}
                    >
                      {st}
                    </button>
                  ))}
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-xs sm:text-sm">
                  <thead className="bg-slate-50 text-[11px] uppercase tracking-wider text-slate-500">
                    <tr>
                      <th className="p-3.5 text-left">Tiket</th>
                      <th className="p-3.5 text-left">Tipe</th>
                      <th className="p-3.5 text-left">Pelanggan &amp; Langganan</th>
                      <th className="p-3.5 text-left">Material SCM</th>
                      <th className="p-3.5 text-left">Teknisi</th>
                      <th className="p-3.5 text-left">Status</th>
                      <th className="p-3.5 text-right">Aksi / Dispatch</th>
                    </tr>
                  </thead>
                  <tbody>
                    {tickets.map((t: any) => (
                      <tr key={t.ticket_code} className="border-t border-slate-100 hover:bg-slate-50/70 transition">
                        <td className="p-3.5 font-mono-num font-bold text-slate-900">{t.ticket_code}</td>
                        <td className="p-3.5">
                          <span className="px-2 py-0.5 rounded-md bg-slate-100 text-[11px] font-bold">{t.type}</span>
                        </td>
                        <td className="p-3.5">
                          <div className="font-semibold text-slate-900">{t.customer_name}</div>
                          <div className="text-[11px] text-slate-500 font-mono-num">{t.subscription_code} · {t.city_code}</div>
                        </td>
                        <td className="p-3.5">
                          <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold ${
                            t.materials_status === "PENDING_STOCK"
                              ? "bg-amber-100 text-amber-800"
                              : t.materials_status === "ISSUED"
                              ? "bg-blue-100 text-blue-800"
                              : "bg-slate-100 text-slate-600"
                          }`}>
                            {t.materials_status}
                          </span>
                        </td>
                        <td className="p-3.5 font-mono-num text-xs font-semibold text-slate-700">
                          {t.technician_employee_id || <span className="text-slate-400">Belum ada</span>}
                        </td>
                        <td className="p-3.5">
                          <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold ${
                            t.status === "RESOLVED" || t.status === "CLOSED"
                              ? "bg-emerald-100 text-emerald-800"
                              : t.status === "OPEN"
                              ? "bg-rose-100 text-[#BE123C]"
                              : "bg-amber-100 text-amber-800"
                          }`}>
                            {t.status}
                          </span>
                        </td>
                        <td className="p-3.5 text-right">
                          <div className="inline-flex items-center gap-2">
                            {canAssign && (t.status === "OPEN" || t.status === "REOPENED") && (
                              <select
                                defaultValue=""
                                onChange={(e) => assignTech(t.ticket_code, e.target.value)}
                                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                              >
                                <option value="" disabled>Tugaskan...</option>
                                {techs.map((tech) => (
                                  <option key={tech.employee_code} value={tech.employee_code}>
                                    {tech.employee_code} · {tech.full_name} ({tech.city_code}, {tech.open_tickets} aktif)
                                  </option>
                                ))}
                              </select>
                            )}
                            <button
                              type="button"
                              onClick={() => openDetail(t.ticket_code)}
                              className="px-2.5 py-1.5 rounded-lg border border-slate-200 hover:border-[#E11D2E] text-xs font-bold text-slate-700 hover:text-[#E11D2E] cursor-pointer"
                            >
                              Detail
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                    {tickets.length === 0 && (
                      <tr>
                        <td colSpan={7} className="p-8 text-center text-xs text-slate-400">
                          Tidak ada tiket yang cocok dengan filter.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* VIEW: ORDERS */}
          {activeNav === "orders" && (
            <div className="bg-white rounded-2xl border border-slate-200/80 shadow-xs overflow-hidden">
              <div className="p-5 border-b border-slate-100 flex flex-wrap items-center justify-between gap-3">
                <h2 className="font-display font-bold text-sm">Pipeline Order Pelanggan</h2>
                <div className="flex flex-wrap gap-1.5">
                  {["ALL", "SUBMITTED", "AWAITING_PAYMENT", "PAID", "COMPLETED"].map((st) => (
                    <button
                      key={st}
                      onClick={() => setOrderFilter(st)}
                      className={`px-3 py-1 rounded-lg text-[11px] font-bold cursor-pointer ${
                        orderFilter === st ? "bg-[#E11D2E] text-white" : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {st}
                    </button>
                  ))}
                </div>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-slate-50 text-xs text-slate-500">
                    <tr>
                      <th className="p-3.5 text-left">No. Order</th>
                      <th className="p-3.5 text-left">Pelanggan</th>
                      <th className="p-3.5 text-left">SKU</th>
                      <th className="p-3.5 text-right">Subtotal</th>
                      <th className="p-3.5 text-left">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {orders.map((o: any) => (
                      <tr key={o.order_no} className="border-t border-slate-100">
                        <td className="p-3.5 font-mono-num font-bold">{o.order_no}</td>
                        <td className="p-3.5">{o.customer_name}</td>
                        <td className="p-3.5 font-mono-num">{o.sku}</td>
                        <td className="p-3.5 text-right font-mono-num font-semibold">{formatIDR(o.subtotal)}</td>
                        <td className="p-3.5">
                          <span className="px-2.5 py-0.5 rounded-full bg-slate-100 text-[11px] font-bold">{o.status}</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* VIEW: AVAILABLE TECHNICIANS */}
          {activeNav === "techs" && (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {techs.map((tech) => (
                <div key={tech.employee_code} className="bg-white rounded-2xl border border-slate-200/80 p-5 shadow-xs space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-mono-num font-extrabold text-sm text-[#E11D2E]">{tech.employee_code}</span>
                    <span className="px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-800 text-[11px] font-bold">
                      {tech.city_code} · {tech.shift_name}
                    </span>
                  </div>
                  <div className="font-display font-bold text-base text-slate-900">{tech.full_name}</div>
                  <div className="flex items-center justify-between pt-2 border-t border-slate-100 text-xs text-slate-600">
                    <span>Beban Aktif: <strong>{tech.open_tickets} tiket</strong></span>
                    <span>KPI HRM: <strong className="font-mono-num">{tech.kpi_score}</strong></span>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* VIEW: CREATE TICKET */}
          {activeNav === "create" && (
            <form onSubmit={createTicket} className="bg-white rounded-2xl border border-slate-200/80 p-6 shadow-xs space-y-4 max-w-xl">
              <h2 className="font-display font-bold text-base">Buat Tiket Maintenance / Keluhan</h2>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <input
                  required
                  value={newTicket.subscription_code}
                  onChange={(e) => setNewTicket({ ...newTicket, subscription_code: e.target.value })}
                  placeholder="Kode Langganan (mis. SUB-000001)"
                  className="rounded-xl border border-slate-300 px-3.5 py-2.5 text-xs font-mono-num"
                />
                <select
                  value={newTicket.type}
                  onChange={(e) => setNewTicket({ ...newTicket, type: e.target.value })}
                  className="rounded-xl border border-slate-300 px-3.5 py-2.5 text-xs"
                >
                  <option value="COMPLAINT">COMPLAINT (Keluhan)</option>
                  <option value="MAINTENANCE">MAINTENANCE (Perawatan)</option>
                </select>
              </div>
              <input
                required
                value={newTicket.subject}
                onChange={(e) => setNewTicket({ ...newTicket, subject: e.target.value })}
                placeholder="Judul keluhan / maintenance"
                className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
              />
              <textarea
                required
                rows={3}
                value={newTicket.description}
                onChange={(e) => setNewTicket({ ...newTicket, description: e.target.value })}
                placeholder="Detail kendala pelanggan..."
                className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
              />
              <button type="submit" className="px-6 py-2.5 rounded-xl bg-[#E11D2E] hover:bg-[#BE123C] text-white text-xs font-bold cursor-pointer">
                Buat Tiket &amp; Masuk Antrean
              </button>
            </form>
          )}
        </main>
      </div>

      {/* TICKET DETAIL MODAL */}
      {(selectedTicket || detailLoading) && (
        <div className="fixed inset-0 z-50 bg-slate-950/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-3xl max-w-2xl w-full max-h-[85vh] overflow-y-auto p-6 shadow-2xl space-y-4">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <h3 className="font-display font-extrabold text-base">
                {detailLoading ? "Memuat detail tiket..." : `Detail Tiket ${selectedTicket.ticket_code}`}
              </h3>
              <button
                type="button"
                onClick={() => setSelectedTicket(null)}
                className="w-8 h-8 rounded-full bg-slate-100 hover:bg-slate-200 text-xs font-bold cursor-pointer"
              >
                ✕
              </button>
            </div>

            {selectedTicket && (
              <div className="space-y-4 text-xs">
                <div className="grid grid-cols-2 gap-3 bg-slate-50 rounded-2xl p-4">
                  <div>
                    <div className="text-slate-400">Penerima Layanan</div>
                    <div className="font-bold text-slate-900 mt-0.5">{selectedTicket.recipient?.name}</div>
                    <div className="text-slate-600">{selectedTicket.recipient?.whatsapp}</div>
                  </div>
                  <div>
                    <div className="text-slate-400">Alamat Pemasangan</div>
                    <div className="font-semibold text-slate-900 mt-0.5">{selectedTicket.install_address?.address}</div>
                    <div className="text-slate-500 font-mono-num">
                      {selectedTicket.install_address?.city_code} · {selectedTicket.install_address?.postal_code}
                    </div>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div className="rounded-2xl border border-slate-200 p-3.5">
                    <div className="font-bold text-slate-700 mb-1">Material Dibutuhkan ({selectedTicket.materials_status})</div>
                    {(selectedTicket.required_items || []).length === 0 ? (
                      <div className="text-slate-400">Tidak ada paket material</div>
                    ) : (
                      selectedTicket.required_items.map((it: any) => (
                        <div key={it.item_sku} className="font-mono-num">{it.item_sku} · {it.qty} {it.unit}</div>
                      ))
                    )}
                  </div>
                  <div className="rounded-2xl border border-slate-200 p-3.5">
                    <div className="font-bold text-slate-700 mb-1">Foto Bukti ({(selectedTicket.photos || []).length})</div>
                    {(selectedTicket.photos || []).length === 0 ? (
                      <div className="text-slate-400">Belum ada foto bukti</div>
                    ) : (
                      selectedTicket.photos.map((p: string) => (
                        <div key={p} className="font-mono-num text-[11px] truncate text-emerald-700">✓ {p}</div>
                      ))
                    )}
                  </div>
                </div>

                {selectedTicket.site_profile && (
                  <div className="rounded-2xl bg-emerald-50 border border-emerald-200 p-4 space-y-1">
                    <div className="font-bold text-emerald-900">Profil Lokasi Tercatat</div>
                    <div className="font-mono-num text-emerald-800">
                      ONT: {selectedTicket.site_profile.ont_serial_number} · Signal: {selectedTicket.site_profile.signal_dbm} dBm · Speed: {selectedTicket.site_profile.speedtest_mbps} Mbps
                    </div>
                    <div className="font-mono-num text-[11px] text-emerald-700">
                      Koordinat: {selectedTicket.site_profile.latitude}, {selectedTicket.site_profile.longitude}
                    </div>
                    <div className="text-emerald-900">Catatan: {selectedTicket.site_profile.site_condition_notes}</div>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
