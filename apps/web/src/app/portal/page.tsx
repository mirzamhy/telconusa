"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import CSWidget from "@/components/CSWidget";
import TelcoNavbar from "@/components/TelcoNavbar";
import { CRM_API, CustomerUser, clearCustomerAuth, formatIDR, getCustomerAuth } from "@/lib/auth";

const TICKET_STEPS = [
  { key: "OPEN", label: "Menunggu Penugasan" },
  { key: "ASSIGNED", label: "Teknisi Ditugaskan" },
  { key: "IN_PROGRESS", label: "Sedang Dikerjakan" },
  { key: "RESOLVED", label: "Selesai" },
];

function getTicketStepIdx(status: string): number {
  if (status === "RESOLVED" || status === "CLOSED") return 3;
  if (status === "IN_PROGRESS") return 2;
  if (status === "ASSIGNED" || status === "REOPENED") return 1;
  return 0;
}

export default function CustomerPortalPage() {
  const router = useRouter();
  const [user, setUser] = useState<CustomerUser | null>(null);
  const [data, setData] = useState<any>(null);
  const [tab, setTab] = useState<"overview" | "tickets" | "invoices" | "support">("overview");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [copiedVa, setCopiedVa] = useState<string | null>(null);
  const [ticketForm, setTicketForm] = useState({
    subscription_code: "",
    type: "COMPLAINT",
    subject: "",
    description: "",
  });
  const [ratingChoice, setRatingChoice] = useState<Record<string, { score: number; comment: string }>>({});

  async function loadPortal(token: string) {
    const res = await fetch(`${CRM_API}/api/v1/portal/me`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    if (res.status === 401 || res.status === 403) {
      clearCustomerAuth();
      router.replace("/login?next=/portal");
      return;
    }
    if (res.ok) {
      const json = await res.json();
      setData(json);
      if (json.subscriptions?.length && !ticketForm.subscription_code) {
        setTicketForm((prev) => ({ ...prev, subscription_code: json.subscriptions[0].subscription_code }));
      }
    }
  }

  useEffect(() => {
    const { token, user: u } = getCustomerAuth();
    if (!token || !u || u.role !== "CUSTOMER") {
      router.replace("/login?next=/portal");
      return;
    }
    setUser(u);
    loadPortal(token);
  }, []);

  async function handleTicket(e: React.FormEvent) {
    e.preventDefault();
    setMsg(null);
    setErr(null);
    const { token } = getCustomerAuth();
    if (!token) return;
    const res = await fetch(`${CRM_API}/api/v1/tickets`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify(ticketForm),
    });
    if (res.ok) {
      const json = await res.json();
      setMsg(`Tiket ${json.ticket_code} (${json.type}) berhasil dibuat & diteruskan ke tim CRM!`);
      setTicketForm((prev) => ({ ...prev, subject: "", description: "" }));
      setTab("tickets");
      loadPortal(token);
    } else {
      const b = await res.json().catch(() => ({}));
      setErr(typeof b.detail === "string" ? b.detail : "Gagal membuat tiket");
    }
  }

  async function submitRating(ticketCode: string) {
    setMsg(null);
    setErr(null);
    const { token } = getCustomerAuth();
    if (!token) return;
    const choice = ratingChoice[ticketCode] || { score: 5, comment: "" };
    const res = await fetch(`${CRM_API}/api/v1/tickets/${ticketCode}/rating`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({
        rating_score: choice.score,
        ...(choice.comment.trim() ? { rating_comment: choice.comment.trim() } : {}),
      }),
    });
    if (res.ok) {
      setMsg(`Terima kasih! Penilaian bintang ${choice.score} untuk tiket ${ticketCode} berhasil dikirim.`);
      loadPortal(token);
    } else {
      const b = await res.json().catch(() => ({}));
      setErr(typeof b.detail === "string" ? b.detail : "Gagal mengirim rating");
    }
  }

  function copyVA(va: string) {
    navigator.clipboard?.writeText(va);
    setCopiedVa(va);
    setTimeout(() => setCopiedVa(null), 2000);
  }

  const activeSubsCount = (data?.subscriptions || []).filter((s: any) => s.status === "ACTIVE").length;
  const openTicketsCount = (data?.tickets || []).filter((t: any) => t.status !== "RESOLVED" && t.status !== "CLOSED").length;
  const unpaidInvoices = (data?.invoices || []).filter((i: any) => i.status !== "PAID" && i.status !== "VOID");

  return (
    <div className="min-h-screen bg-[#F7F8FA] text-slate-900 flex flex-col">
      <TelcoNavbar activeSegment="personal" />

      <main className="max-w-6xl w-full mx-auto px-4 sm:px-6 py-7 space-y-6 flex-1">
        {msg && <div className="rounded-2xl bg-emerald-50 border border-emerald-200 px-5 py-3.5 text-xs font-semibold text-emerald-800">{msg}</div>}
        {err && <div className="rounded-2xl bg-rose-50 border border-rose-200 px-5 py-3.5 text-xs font-semibold text-rose-800">{err}</div>}

        {/* MyTelcoNusa Hero Account Banner */}
        <div className="rounded-3xl bg-gradient-to-br from-[#0B1221] via-[#7A1120] to-[#E11D2E] text-white p-6 sm:p-8 shadow-xl">
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-6">
            <div>
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white/10 text-[11px] font-bold tracking-wider uppercase text-rose-200">
                MyTelcoNusa · {data?.customer?.customer_code || user?.code}
              </div>
              <h1 className="font-display text-2xl sm:text-3xl font-extrabold mt-2">
                Halo, {data?.customer?.full_name || user?.name}
              </h1>
              <p className="text-xs text-rose-100/90 mt-1">
                {data?.customer?.email} · {data?.customer?.whatsapp_number}
              </p>
              <div className="flex flex-wrap gap-2.5 mt-4">
                <Link
                  href="/order?sku=HOME-50"
                  className="px-4 py-2 rounded-full bg-white text-[#BE123C] hover:bg-rose-50 text-xs font-extrabold transition"
                >
                  + Pesan Paket Baru
                </Link>
                <button
                  type="button"
                  onClick={() => setTab("support")}
                  className="px-4 py-2 rounded-full bg-white/15 hover:bg-white/25 text-white text-xs font-bold cursor-pointer transition"
                >
                  Ajukan Keluhan / Maintenance
                </button>
              </div>
            </div>

            <div className="grid grid-cols-3 gap-3 shrink-0">
              <div className="rounded-2xl bg-white/10 border border-white/15 px-4 py-3.5 backdrop-blur-sm">
                <div className="text-[11px] text-rose-200">Langganan Aktif</div>
                <div className="font-mono-num text-2xl font-extrabold mt-0.5">{activeSubsCount}</div>
              </div>
              <div className="rounded-2xl bg-white/10 border border-white/15 px-4 py-3.5 backdrop-blur-sm">
                <div className="text-[11px] text-rose-200">Tiket Berjalan</div>
                <div className="font-mono-num text-2xl font-extrabold mt-0.5">{openTicketsCount}</div>
              </div>
              <div className="rounded-2xl bg-white/10 border border-white/15 px-4 py-3.5 backdrop-blur-sm">
                <div className="text-[11px] text-rose-200">Tagihan Aktif</div>
                <div className="font-mono-num text-lg sm:text-xl font-extrabold mt-1">
                  {unpaidInvoices[0] ? formatIDR(unpaidInvoices[0].total) : "Lunas"}
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Navigation Tabs */}
        <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 pb-3">
          {[
            { id: "overview", label: `Langganan & Pesanan (${(data?.subscriptions || []).length})` },
            { id: "tickets", label: `Pelacakan Tiket & Rating (${(data?.tickets || []).length})` },
            { id: "invoices", label: `Invoice & Virtual Account (${(data?.invoices || []).length})` },
            { id: "support", label: "+ Buat Tiket Bantuan" },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id as any)}
              className={`px-4 py-2 rounded-full text-xs font-bold cursor-pointer transition ${
                tab === t.id
                  ? "bg-[#E11D2E] text-white shadow-sm"
                  : "bg-white border border-slate-200 text-slate-600 hover:border-slate-300"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        {/* TAB 1: OVERVIEW & SUBSCRIPTIONS */}
        {tab === "overview" && (
          <div className="space-y-6">
            <div className="bg-white rounded-3xl border border-slate-200/80 p-6 shadow-xs space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="font-display text-base font-extrabold">Langganan Saya</h2>
                <Link href="/order?sku=HOME-50" className="text-xs font-bold text-[#E11D2E] hover:underline">
                  + Tambah Alamat / Paket
                </Link>
              </div>
              {(data?.subscriptions || []).length === 0 ? (
                <div className="rounded-2xl bg-slate-50 border border-slate-200 p-8 text-center text-xs text-slate-500">
                  Belum ada langganan terdaftar. Mulai berlangganan TelcoHome Fiber sekarang.
                </div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {(data?.subscriptions || []).map((s: any) => (
                    <div key={s.subscription_code} className="rounded-2xl border border-slate-200 hover:border-[#E11D2E]/50 p-5 space-y-2.5 transition">
                      <div className="flex items-center justify-between">
                        <div>
                          <span className="font-mono-num font-extrabold text-sm text-slate-900">{s.sku}</span>
                          <span className="ml-2 font-mono-num text-xs text-slate-400">{s.subscription_code}</span>
                        </div>
                        <span className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold ${
                          s.status === "ACTIVE" ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"
                        }`}>
                          {s.status}
                        </span>
                      </div>
                      <div className="text-xs text-slate-600 space-y-0.5">
                        <div>Penerima: <strong className="text-slate-800">{s.recipient_name}</strong></div>
                        <div>Alamat: {s.install_address}</div>
                      </div>
                      <div className="flex items-center justify-between pt-2 border-t border-slate-100 text-xs">
                        <span className="font-mono-num font-bold text-slate-900">{formatIDR(s.monthly_price)}/bln</span>
                        <span className="px-2.5 py-0.5 rounded-full bg-rose-50 text-[#BE123C] font-bold">
                          {s.installation_label}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Recent Orders */}
            <div className="bg-white rounded-3xl border border-slate-200/80 overflow-hidden shadow-xs">
              <div className="px-6 py-4 border-b border-slate-100 font-display text-base font-extrabold">
                Riwayat Pesanan
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-xs sm:text-sm">
                  <thead className="bg-slate-50 text-xs text-slate-500">
                    <tr>
                      <th className="p-3.5 text-left">No. Order</th>
                      <th className="p-3.5 text-left">Paket (SKU)</th>
                      <th className="p-3.5 text-right">Subtotal</th>
                      <th className="p-3.5 text-left">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(data?.orders || []).map((o: any) => (
                      <tr key={o.order_no} className="border-t border-slate-100">
                        <td className="p-3.5 font-mono-num font-bold">{o.order_no}</td>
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
          </div>
        )}

        {/* TAB 2: TICKET TRACKING & RATING */}
        {tab === "tickets" && (
          <div className="bg-white rounded-3xl border border-slate-200/80 p-6 shadow-xs space-y-5">
            <h2 className="font-display text-base font-extrabold">Pelacakan Pemasangan, Keluhan &amp; Rating Teknisi</h2>
            {(data?.tickets || []).length === 0 ? (
              <div className="text-xs text-slate-500">Belum ada tiket lapangan atau keluhan.</div>
            ) : (
              (data?.tickets || []).map((t: any) => {
                const stepIdx = getTicketStepIdx(t.status);
                const curr = ratingChoice[t.ticket_code] || { score: 5, comment: "" };
                const canRate = (t.status === "RESOLVED" || t.status === "CLOSED") && !t.rating_score;
                return (
                  <div key={t.ticket_code} className="rounded-2xl border border-slate-200 p-5 space-y-4">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-mono-num text-sm font-extrabold">{t.ticket_code}</span>
                          <span className="px-2 py-0.5 rounded-md bg-slate-100 text-[11px] font-bold">{t.type}</span>
                        </div>
                        <div className="text-xs text-slate-500 mt-1">
                          Teknisi: <strong className="text-slate-700">{t.technician_name || "Menunggu Penugasan"}</strong>
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className={`px-3 py-1 rounded-full text-[11px] font-bold ${
                          t.materials_status === "PENDING_STOCK"
                            ? "bg-amber-100 text-amber-800"
                            : "bg-slate-100 text-slate-700"
                        }`}>
                          Material: {t.materials_status === "PENDING_STOCK" ? "Menunggu Barang (SCM)" : t.materials_status}
                        </span>
                        <span className={`px-3 py-1 rounded-full text-xs font-bold ${
                          t.status === "RESOLVED" || t.status === "CLOSED"
                            ? "bg-emerald-100 text-emerald-800"
                            : "bg-rose-50 text-[#BE123C]"
                        }`}>
                          {t.installation_label}
                        </span>
                      </div>
                    </div>

                    {/* 4-step visual stepper */}
                    <div className="grid grid-cols-4 gap-2 pt-1">
                      {TICKET_STEPS.map((st, idx) => (
                        <div key={st.key} className="text-center">
                          <div className={`h-1.5 rounded-full mb-1.5 ${idx <= stepIdx ? "bg-[#E11D2E]" : "bg-slate-200"}`} />
                          <span className={`text-[11px] font-semibold ${idx <= stepIdx ? "text-slate-900" : "text-slate-400"}`}>
                            {st.label}
                          </span>
                        </div>
                      ))}
                    </div>

                    {t.rating_score ? (
                      <div className="rounded-xl bg-emerald-50 border border-emerald-200 px-4 py-2.5 text-xs text-emerald-800 font-semibold">
                        ★ Rating Anda tersimpan: {t.rating_score} / 5 bintang. Terima kasih atas masukannya!
                      </div>
                    ) : canRate ? (
                      <div className="pt-3 border-t border-slate-100 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                        <div className="flex items-center gap-1.5">
                          <span className="text-xs font-bold text-slate-700 mr-2">Beri Rating Teknisi:</span>
                          {[1, 2, 3, 4, 5].map((star) => (
                            <button
                              key={star}
                              type="button"
                              onClick={() => setRatingChoice({ ...ratingChoice, [t.ticket_code]: { ...curr, score: star } })}
                              className={`text-2xl cursor-pointer transition hover:scale-110 ${star <= curr.score ? "text-amber-500" : "text-slate-300"}`}
                            >
                              ★
                            </button>
                          ))}
                        </div>
                        <div className="flex gap-2 flex-1 max-w-md">
                          <input
                            value={curr.comment}
                            onChange={(e) => setRatingChoice({ ...ratingChoice, [t.ticket_code]: { ...curr, comment: e.target.value } })}
                            placeholder="Tulis ulasan layanan teknisi..."
                            className="flex-1 rounded-xl border border-slate-300 px-3 py-2 text-xs"
                          />
                          <button
                            onClick={() => submitRating(t.ticket_code)}
                            className="px-4 py-2 rounded-xl bg-[#E11D2E] hover:bg-[#BE123C] text-white text-xs font-bold cursor-pointer"
                          >
                            Kirim Rating
                          </button>
                        </div>
                      </div>
                    ) : null}
                  </div>
                );
              })
            )}
          </div>
        )}

        {/* TAB 3: INVOICES */}
        {tab === "invoices" && (
          <div className="bg-white rounded-3xl border border-slate-200/80 p-6 shadow-xs space-y-4">
            <h2 className="font-display text-base font-extrabold">Invoice &amp; Virtual Account (Finance)</h2>
            {(data?.invoices || []).length === 0 ? (
              <div className="rounded-2xl bg-slate-50 border border-slate-200 p-8 text-center text-xs text-slate-500">
                Belum ada tagihan dari modul Finance.
              </div>
            ) : (
              <div className="space-y-3">
                {(data?.invoices || []).map((inv: any) => (
                  <div key={inv.invoice_no} className="rounded-2xl border border-slate-200 p-4 flex flex-wrap justify-between items-center gap-4">
                    <div>
                      <div className="font-mono-num text-sm font-extrabold">{inv.invoice_no} · {inv.order_no}</div>
                      <div className="flex items-center gap-2 mt-1 text-xs text-slate-600 font-mono-num">
                        <span>Virtual Account: <strong>{inv.virtual_account}</strong></span>
                        <button
                          type="button"
                          onClick={() => copyVA(inv.virtual_account)}
                          className="px-2 py-0.5 rounded bg-slate-100 hover:bg-slate-200 text-[11px] font-sans font-bold text-slate-700 cursor-pointer"
                        >
                          {copiedVa === inv.virtual_account ? "✓ Tersalin" : "Salin VA"}
                        </button>
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="font-mono-num text-lg font-extrabold text-[#E11D2E]">{formatIDR(inv.total)}</div>
                      <span className={`inline-block mt-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold ${
                        inv.status === "PAID" ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"
                      }`}>
                        {inv.status}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* TAB 4: CREATE SUPPORT / MAINTENANCE TICKET */}
        {tab === "support" && (
          <div className="bg-white rounded-3xl border border-slate-200/80 p-6 shadow-xs max-w-2xl">
            <h2 className="font-display text-base font-extrabold mb-1">Ajukan Keluhan / Maintenance</h2>
            <p className="text-xs text-slate-500 mb-5">
              Tiket langsung masuk ke antrean Manajer CRM dan terhubung dengan profil lokasi langganan Anda.
            </p>
            <form onSubmit={handleTicket} className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">Langganan</label>
                  <select
                    required
                    value={ticketForm.subscription_code}
                    onChange={(e) => setTicketForm({ ...ticketForm, subscription_code: e.target.value })}
                    className="w-full rounded-xl border border-slate-300 px-3 py-2.5 text-xs font-mono-num"
                  >
                    <option value="" disabled>Pilih Langganan...</option>
                    {(data?.subscriptions || []).map((s: any) => (
                      <option key={s.subscription_code} value={s.subscription_code}>
                        {s.subscription_code} ({s.sku})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">Jenis Tiket</label>
                  <select
                    value={ticketForm.type}
                    onChange={(e) => setTicketForm({ ...ticketForm, type: e.target.value })}
                    className="w-full rounded-xl border border-slate-300 px-3 py-2.5 text-xs"
                  >
                    <option value="COMPLAINT">COMPLAINT (Keluhan Gangguan)</option>
                    <option value="MAINTENANCE">MAINTENANCE (Perawatan / Pindah ONT)</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Subjek</label>
                <input
                  required
                  value={ticketForm.subject}
                  onChange={(e) => setTicketForm({ ...ticketForm, subject: e.target.value })}
                  placeholder="Mis. Lampu LOS berkedip merah sejak pagi"
                  className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">Deskripsi Kendala</label>
                <textarea
                  required
                  rows={3}
                  value={ticketForm.description}
                  onChange={(e) => setTicketForm({ ...ticketForm, description: e.target.value })}
                  placeholder="Jelaskan kendala atau kebutuhan perawatan Anda..."
                  className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm"
                />
              </div>
              <button type="submit" className="px-6 py-3 rounded-full bg-[#E11D2E] hover:bg-[#BE123C] text-white text-xs font-bold cursor-pointer shadow-sm">
                Kirim Tiket ke Tim CRM →
              </button>
            </form>
          </div>
        )}
      </main>

      <CSWidget />
    </div>
  );
}
