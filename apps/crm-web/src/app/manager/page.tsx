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
  const [orderFilter, setOrderFilter] = useState<string>("ALL");
  const [ticketFilter, setTicketFilter] = useState<string>("ALL");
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
      setMsg(`Teknisi ${techCode} berhasil ditugaskan ke ${ticketCode} & event ticket.assigned dikirim.`);
      load(token);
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
      setMsg(`Tiket ${created.ticket_code} (${created.type}) berhasil dibuat.`);
      setNewTicket({ subscription_code: "", type: "COMPLAINT", subject: "", description: "" });
      load(token);
    } else {
      const body = await res.json().catch(() => ({}));
      setErr(body.detail?.message || body.detail || `Gagal membuat tiket (${res.status})`);
    }
  }

  const orders = (data?.orders || []).filter((o: any) => orderFilter === "ALL" || o.status === orderFilter);
  const tickets = (data?.tickets || []).filter((t: any) => ticketFilter === "ALL" || t.status === ticketFilter);
  const canAssign = user?.role === "CRM_MANAGER" || user?.role === "DIRECTOR";

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="bg-white border-b border-slate-200 px-6 py-4">
        <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-4">
            <Link href="/manager">
              <img src="/brand/logos/telconusa-orbit-light.svg" alt="TelcoNusa" className="h-9 w-auto" />
            </Link>
            <span className="px-2.5 py-1 rounded-lg bg-rose-50 text-[#BE123C] text-xs font-bold">
              CRM Internal Portal · :3001 (Manajer · CS)
            </span>
          </div>
          <div className="flex items-center gap-3 text-xs">
            <span className="font-semibold text-slate-600">{user?.name} ({user?.role})</span>
            <Link href="/teknisi" className="px-3 py-2 rounded-xl border border-slate-200 font-semibold hover:border-[#E11D2E]">
              Portal Teknisi
            </Link>
            <a href={buildEmployeeSsoUrl(token)} className="px-3.5 py-2 rounded-xl bg-slate-900 text-white font-bold">
              Portal Karyawan Saya
            </a>
            <button onClick={() => { clearAuth(); router.push("/login"); }} className="px-3 py-2 rounded-xl border border-slate-200 font-semibold cursor-pointer">
              Keluar
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto p-6 space-y-6">
        {msg && <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-4 text-xs font-semibold text-emerald-800">{msg}</div>}
        {err && <div className="rounded-xl bg-rose-50 border border-rose-200 p-4 text-xs font-semibold text-rose-800">{err}</div>}

        {/* KPI Row */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {[
            { label: "Total Pelanggan", val: data?.kpis?.total_customers ?? "-" },
            { label: "Langganan Aktif", val: data?.kpis?.active_subscriptions ?? "-" },
            { label: "Tiket Terbuka", val: data?.kpis?.open_tickets ?? "-" },
            { label: "Rata-rata Rating Teknisi", val: data?.kpis ? `${data.kpis.avg_technician_rating} / 5 ★` : "-" },
          ].map((k) => (
            <div key={k.label} className="bg-white rounded-2xl border border-slate-200 p-4">
              <div className="text-xs text-slate-500">{k.label}</div>
              <div className="font-mono-num text-2xl font-extrabold mt-1">{k.val}</div>
            </div>
          ))}
        </div>

        {/* Ticket Dispatch */}
        <div className="bg-white rounded-2xl border border-slate-200 overflow-hidden">
          <div className="px-5 py-4 border-b border-slate-100 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-display font-bold text-sm">Tiket Lapangan &amp; Penugasan Teknisi</h2>
              <p className="text-xs text-slate-500">{techs.length} teknisi tersedia (via CRM → HRM)</p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {["ALL", "OPEN", "ASSIGNED", "IN_PROGRESS", "RESOLVED"].map((st) => (
                <button
                  key={st}
                  onClick={() => setTicketFilter(st)}
                  className={`px-3 py-1 rounded-lg text-[11px] font-bold cursor-pointer ${
                    ticketFilter === st ? "bg-[#E11D2E] text-white" : "bg-slate-100 text-slate-600"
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
                  <th className="p-3 text-left">Tiket</th>
                  <th className="p-3 text-left">Tipe</th>
                  <th className="p-3 text-left">Langganan &amp; Pelanggan</th>
                  <th className="p-3 text-left">Material (SCM)</th>
                  <th className="p-3 text-left">Teknisi</th>
                  <th className="p-3 text-left">Status</th>
                  <th className="p-3 text-right">Tugaskan Teknisi</th>
                </tr>
              </thead>
              <tbody>
                {tickets.map((t: any) => (
                  <tr key={t.ticket_code} className="border-t border-slate-100">
                    <td className="p-3 font-mono-num font-bold">{t.ticket_code}</td>
                    <td className="p-3 text-xs font-semibold">{t.type}</td>
                    <td className="p-3 text-xs">
                      <span className="font-mono-num font-semibold">{t.subscription_code}</span> · {t.customer_name} ({t.city_code})
                    </td>
                    <td className="p-3">
                      <span className={`px-2 py-0.5 rounded text-[11px] font-bold ${
                        t.materials_status === "PENDING_STOCK" ? "bg-amber-100 text-amber-800" : "bg-slate-100 text-slate-700"
                      }`}>
                        {t.materials_status}
                      </span>
                    </td>
                    <td className="p-3 font-mono-num text-xs font-semibold">{t.technician_employee_id || "Belum ada"}</td>
                    <td className="p-3">
                      <span className="px-2 py-0.5 rounded bg-slate-100 text-xs font-bold">{t.status}</span>
                      <div className="text-[11px] text-slate-500 mt-0.5">{t.installation_label}</div>
                    </td>
                    <td className="p-3 text-right">
                      {canAssign && (t.status === "OPEN" || t.status === "REOPENED") ? (
                        <select
                          defaultValue=""
                          onChange={(e) => assignTech(t.ticket_code, e.target.value)}
                          className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
                        >
                          <option value="" disabled>Pilih Teknisi...</option>
                          {techs.map((tech) => (
                            <option key={tech.employee_code} value={tech.employee_code}>
                              {tech.employee_code} · {tech.full_name} ({tech.city_code}, {tech.open_tickets} aktif)
                            </option>
                          ))}
                        </select>
                      ) : (
                        <span className="text-xs text-slate-400">-</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Order Pipeline & Create Ticket */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="lg:col-span-2 bg-white rounded-2xl border border-slate-200 overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-100 flex flex-wrap items-center justify-between gap-3">
              <h2 className="font-display font-bold text-sm">Pipeline Order</h2>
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
                    <th className="p-3 text-left">No. Order</th>
                    <th className="p-3 text-left">Pelanggan</th>
                    <th className="p-3 text-left">SKU</th>
                    <th className="p-3 text-right">Subtotal</th>
                    <th className="p-3 text-left">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {orders.map((o: any) => (
                    <tr key={o.order_no} className="border-t border-slate-100">
                      <td className="p-3 font-mono-num font-bold">{o.order_no}</td>
                      <td className="p-3">{o.customer_name}</td>
                      <td className="p-3 font-mono-num">{o.sku}</td>
                      <td className="p-3 text-right font-mono-num">{formatIDR(o.subtotal)}</td>
                      <td className="p-3"><span className="px-2.5 py-0.5 rounded-full bg-slate-100 text-[11px] font-bold">{o.status}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <form onSubmit={createTicket} className="bg-white rounded-2xl border border-slate-200 p-5 space-y-3 h-fit">
            <h2 className="font-display font-bold text-sm">Buat Tiket Maintenance / Keluhan</h2>
            <input
              required
              value={newTicket.subscription_code}
              onChange={(e) => setNewTicket({ ...newTicket, subscription_code: e.target.value })}
              placeholder="Kode Langganan (mis. SUB-000001)"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs font-mono-num"
            />
            <select
              value={newTicket.type}
              onChange={(e) => setNewTicket({ ...newTicket, type: e.target.value })}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            >
              <option value="COMPLAINT">COMPLAINT (Keluhan)</option>
              <option value="MAINTENANCE">MAINTENANCE (Perawatan)</option>
            </select>
            <input
              required
              value={newTicket.subject}
              onChange={(e) => setNewTicket({ ...newTicket, subject: e.target.value })}
              placeholder="Judul keluhan / maintenance"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
            <textarea
              required
              rows={3}
              value={newTicket.description}
              onChange={(e) => setNewTicket({ ...newTicket, description: e.target.value })}
              placeholder="Detail kendala pelanggan..."
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
            />
            <button type="submit" className="w-full rounded-lg bg-[#E11D2E] hover:bg-[#BE123C] text-white text-xs font-bold py-2.5 cursor-pointer">
              Buat Tiket
            </button>
          </form>
        </div>
      </main>
    </div>
  );
}
