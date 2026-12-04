"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import CSWidget from "@/components/CSWidget";
import { CRM_API, CustomerUser, clearCustomerAuth, formatIDR, getCustomerAuth } from "@/lib/auth";

export default function CustomerPortalPage() {
  const router = useRouter();
  const [user, setUser] = useState<CustomerUser | null>(null);
  const [data, setData] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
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
      setMsg(`Tiket ${json.ticket_code} (${json.type}) berhasil dibuat!`);
      setTicketForm((prev) => ({ ...prev, subject: "", description: "" }));
      loadPortal(token);
    } else {
      const b = await res.json().catch(() => ({}));
      setErr(b.detail?.message || b.detail || "Gagal membuat tiket");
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
      setMsg(`Terima kasih! Penilaian untuk tiket ${ticketCode} berhasil dikirim.`);
      loadPortal(token);
    } else {
      const b = await res.json().catch(() => ({}));
      setErr(b.detail?.message || b.detail || "Gagal mengirim rating");
    }
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="bg-white border-b border-slate-200 px-6 py-4">
        <div className="max-w-6xl mx-auto flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Link href="/">
              <img src="/brand/logos/telconusa-orbit-light.svg" alt="TelcoNusa" className="h-8 w-auto" />
            </Link>
            <span className="px-2.5 py-0.5 rounded-full bg-rose-50 text-[#BE123C] text-[11px] font-bold">
              MyTelcoNusa · Portal Pelanggan
            </span>
          </div>
          <div className="flex items-center gap-3 text-xs">
            <span className="font-semibold text-slate-600 hidden sm:inline">Halo, {user?.name}</span>
            <Link href="/bantuan" className="px-3 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 font-bold text-slate-700">
              Pusat Bantuan
            </Link>
            <Link href="/order" className="px-3.5 py-2 rounded-xl bg-[#E11D2E] text-white font-bold">
              + Tambah Paket
            </Link>
            <button
              onClick={() => {
                clearCustomerAuth();
                router.push("/login");
              }}
              className="px-3 py-2 rounded-xl border border-slate-200 font-semibold cursor-pointer"
            >
              Keluar
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-6xl mx-auto p-6 space-y-6">
        {msg && <div className="rounded-2xl bg-emerald-50 border border-emerald-200 p-4 text-xs font-semibold text-emerald-800">{msg}</div>}
        {err && <div className="rounded-2xl bg-rose-50 border border-rose-200 p-4 text-xs font-semibold text-rose-800">{err}</div>}

        <div className="rounded-3xl bg-gradient-to-r from-[#0F172A] via-[#88131D] to-[#E11D2E] text-white p-7 shadow-xl flex flex-col md:flex-row md:items-center justify-between gap-6">
          <div>
            <div className="text-[11px] uppercase tracking-widest text-rose-200 font-bold">
              Pelanggan {data?.customer?.customer_code || user?.code}
            </div>
            <h1 className="font-display text-2xl sm:text-3xl font-extrabold mt-1">
              {data?.subscriptions?.[0] ? `${data.subscriptions[0].sku} — ${data.subscriptions[0].status}` : "Selamat Datang di MyTelcoNusa"}
            </h1>
            <p className="text-xs text-rose-100 mt-1">
              {data?.subscriptions?.[0]?.install_address || "Belum ada langganan aktif"}
            </p>
          </div>
          <div className="bg-white/10 border border-white/15 rounded-2xl px-5 py-4 backdrop-blur-sm">
            <div className="text-[11px] text-rose-200">Tagihan Terakhir</div>
            <div className="font-mono-num text-xl font-extrabold mt-0.5">
              {data?.invoices?.[0] ? formatIDR(data.invoices[0].total) : "Rp0"}
            </div>
            <div className="text-[11px] font-mono-num mt-1">
              VA: {data?.invoices?.[0]?.virtual_account || "-"} · {data?.invoices?.[0]?.status || "SIAP"}
            </div>
          </div>
        </div>

        {/* Langganan Saya */}
        <div className="bg-white rounded-3xl border border-slate-200 p-6 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="font-display text-lg font-extrabold">Langganan Saya</h2>
            <Link href="/order?sku=HOME-50" className="text-xs font-bold text-[#E11D2E] hover:underline">
              + Pesan Paket Baru
            </Link>
          </div>
          {(data?.subscriptions || []).length === 0 ? (
            <div className="text-xs text-slate-500">Belum ada langganan terdaftar.</div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {(data?.subscriptions || []).map((s: any) => (
                <div key={s.subscription_code} className="rounded-2xl border border-slate-200 p-4 space-y-1.5 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-mono-num font-bold text-sm">{s.subscription_code} · {s.sku}</span>
                    <span className="px-2.5 py-0.5 rounded-full bg-slate-100 font-bold">{s.status}</span>
                  </div>
                  <div className="text-slate-600">Penerima: {s.recipient_name}</div>
                  <div className="text-slate-600">Alamat: {s.install_address}</div>
                  <div className="flex items-center justify-between pt-1">
                    <span className="font-mono-num font-semibold">{formatIDR(s.monthly_price)}/bln</span>
                    <span className="text-[#BE123C] font-bold">{s.installation_label}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Tiket & Rating Teknisi */}
        <div className="bg-white rounded-3xl border border-slate-200 p-6 space-y-4">
          <h2 className="font-display text-lg font-extrabold">Status Pekerjaan Lapangan &amp; Rating Teknisi</h2>
          {(data?.tickets || []).length === 0 ? (
            <div className="text-xs text-slate-500">Belum ada tiket pemasangan atau keluhan.</div>
          ) : (
            (data?.tickets || []).map((t: any) => {
              const curr = ratingChoice[t.ticket_code] || { score: 5, comment: "" };
              const canRate = (t.status === "RESOLVED" || t.status === "CLOSED") && !t.rating_score;
              return (
                <div key={t.ticket_code} className="rounded-2xl border border-slate-200 p-5 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="font-mono-num text-sm font-bold">{t.ticket_code} · {t.type}</div>
                      <div className="text-xs text-slate-500">
                        Status: {t.installation_label} · Material: {t.materials_status === "PENDING_STOCK" ? "Menunggu Barang (SCM)" : t.materials_status}
                      </div>
                    </div>
                    <span className="px-3 py-1 rounded-full bg-rose-50 text-[#BE123C] text-xs font-bold">
                      {t.status}
                    </span>
                  </div>

                  {t.rating_score ? (
                    <div className="text-xs text-emerald-700 font-semibold">
                      ★ Anda sudah memberi rating {t.rating_score} / 5 untuk tiket ini.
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
                            className={`text-xl cursor-pointer ${star <= curr.score ? "text-amber-500" : "text-slate-300"}`}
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
                          className="flex-1 rounded-xl border border-slate-300 px-3 py-1.5 text-xs"
                        />
                        <button
                          onClick={() => submitRating(t.ticket_code)}
                          className="px-4 py-1.5 rounded-xl bg-[#E11D2E] text-white text-xs font-bold cursor-pointer"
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

        {/* Invoice & Buat Tiket */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="bg-white rounded-3xl border border-slate-200 p-6">
            <h2 className="font-display text-base font-extrabold mb-3">Tagihan &amp; Invoice (Finance)</h2>
            {(data?.invoices || []).length === 0 ? (
              <div className="text-xs text-slate-500">Belum ada tagihan.</div>
            ) : (
              <div className="space-y-2.5">
                {(data?.invoices || []).map((inv: any) => (
                  <div key={inv.invoice_no} className="p-3.5 rounded-2xl bg-slate-50 border border-slate-100 text-xs flex justify-between items-center">
                    <div>
                      <div className="font-mono-num font-bold">{inv.invoice_no} · {inv.order_no}</div>
                      <div className="text-slate-500 font-mono-num">VA: {inv.virtual_account}</div>
                    </div>
                    <div className="text-right">
                      <div className="font-mono-num font-bold">{formatIDR(inv.total)}</div>
                      <span className="px-2 py-0.5 rounded bg-slate-200 font-bold text-[10px]">{inv.status}</span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="bg-white rounded-3xl border border-slate-200 p-6">
            <h2 className="font-display text-base font-extrabold mb-3">Ajukan Keluhan / Maintenance</h2>
            <form onSubmit={handleTicket} className="space-y-3">
              <div className="grid grid-cols-2 gap-2">
                <select
                  required
                  value={ticketForm.subscription_code}
                  onChange={(e) => setTicketForm({ ...ticketForm, subscription_code: e.target.value })}
                  className="rounded-xl border border-slate-300 px-3 py-2 text-xs font-mono-num"
                >
                  <option value="" disabled>Pilih Langganan...</option>
                  {(data?.subscriptions || []).map((s: any) => (
                    <option key={s.subscription_code} value={s.subscription_code}>
                      {s.subscription_code} ({s.sku})
                    </option>
                  ))}
                </select>
                <select
                  value={ticketForm.type}
                  onChange={(e) => setTicketForm({ ...ticketForm, type: e.target.value })}
                  className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
                >
                  <option value="COMPLAINT">COMPLAINT (Keluhan)</option>
                  <option value="MAINTENANCE">MAINTENANCE (Perawatan)</option>
                </select>
              </div>
              <input
                required
                value={ticketForm.subject}
                onChange={(e) => setTicketForm({ ...ticketForm, subject: e.target.value })}
                placeholder="Subjek keluhan..."
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
              />
              <textarea
                required
                rows={2}
                value={ticketForm.description}
                onChange={(e) => setTicketForm({ ...ticketForm, description: e.target.value })}
                placeholder="Jelaskan kendala Anda..."
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs"
              />
              <button type="submit" className="px-5 py-2.5 rounded-xl bg-slate-900 hover:bg-[#E11D2E] text-white text-xs font-bold cursor-pointer">
                Kirim Tiket
              </button>
            </form>
          </div>
        </div>
      </main>

      <CSWidget />
    </div>
  );
}
