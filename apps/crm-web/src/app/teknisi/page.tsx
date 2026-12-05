"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CRM_API, CRM_STAFF_ROLES, buildEmployeeSsoUrl, clearAuth, getAuth } from "@/lib/auth";

interface ItemLineDraft {
  item_sku: string;
  used: string;
  returned: string;
  serial_numbers_installed: string;
}

interface ResolveFormDraft {
  latitude: string;
  longitude: string;
  ont_serial_number: string;
  signal_dbm: string;
  speedtest_mbps: string;
  site_condition_notes: string;
  resolution_notes: string;
}

const EMPTY_RESOLVE_FORM: ResolveFormDraft = {
  latitude: "",
  longitude: "",
  ont_serial_number: "",
  signal_dbm: "",
  speedtest_mbps: "",
  site_condition_notes: "",
  resolution_notes: "",
};

function extractErrorMessage(body: any, fallback: string): string {
  const d = body?.detail;
  if (typeof d === "string") return d;
  if (d && typeof d?.message === "string") return d.message;
  if (Array.isArray(d) && d.length > 0) {
    return d.map((x: any) => `${(x.loc || []).slice(-1)[0] || "field"}: ${x.msg}`).join("; ");
  }
  return fallback;
}

export default function TechnicianDashboardPage() {
  const router = useRouter();
  const [user, setUser] = useState<any>(null);
  const [token, setToken] = useState<string | null>(null);
  const [tickets, setTickets] = useState<any[]>([]);
  const [itemsByTicket, setItemsByTicket] = useState<Record<string, ItemLineDraft[]>>({});
  const [resolveByTicket, setResolveByTicket] = useState<Record<string, ResolveFormDraft>>({});
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  async function load(t: string) {
    setErr(null);
    const res = await fetch(`${CRM_API}/api/v1/technician/tickets`, {
      headers: { Authorization: `Bearer ${t}` },
      cache: "no-store",
    });
    if (res.status === 401 || res.status === 403) {
      clearAuth();
      router.replace("/login");
      return;
    }
    if (res.ok) {
      const list = await res.json();
      setTickets(list);
      setItemsByTicket((prev) => {
        const next = { ...prev };
        for (const tkt of list) {
          if (!next[tkt.ticket_code]) {
            const base = (tkt.issued_items?.length ? tkt.issued_items : tkt.required_items) || [];
            next[tkt.ticket_code] = base.map((it: any) => ({
              item_sku: it.item_sku,
              used: "",
              returned: "",
              serial_numbers_installed: "",
            }));
          }
        }
        return next;
      });
    }
  }

  useEffect(() => {
    const { token: t, user: u } = getAuth();
    if (!t || !u || !CRM_STAFF_ROLES.includes(u.role)) {
      router.replace("/login");
      return;
    }
    setToken(t);
    setUser(u);
    load(t);
  }, []);

  async function startTicket(ticketCode: string) {
    if (!token) return;
    setMsg(null);
    setErr(null);
    const res = await fetch(`${CRM_API}/api/v1/tickets/${ticketCode}/start`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    if (res.ok) {
      setMsg(`Tiket ${ticketCode} dimulai (IN_PROGRESS).`);
      load(token);
    } else {
      const b = await res.json().catch(() => ({}));
      setErr(extractErrorMessage(b, "Gagal memulai tiket"));
    }
  }

  async function uploadPhoto(ticketCode: string, file: File | null) {
    if (!token || !file) return;
    setMsg(null);
    setErr(null);
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch(`${CRM_API}/api/v1/tickets/${ticketCode}/photos`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: fd,
    });
    if (res.ok) {
      const d = await res.json();
      setMsg(`Foto bukti ${ticketCode} diunggah (total ${d.photo_count} foto).`);
      load(token);
    } else {
      const b = await res.json().catch(() => ({}));
      setErr(extractErrorMessage(b, "Gagal mengunggah foto"));
    }
  }

  async function reportItems(ticketCode: string) {
    if (!token) return;
    setMsg(null);
    setErr(null);
    const drafts = itemsByTicket[ticketCode] || [];
    const lines = drafts
      .filter((d) => d.item_sku.trim() !== "")
      .map((d) => ({
        item_sku: d.item_sku.trim(),
        used: Number(d.used || 0),
        returned: Number(d.returned || 0),
        ...(d.serial_numbers_installed.trim()
          ? { serial_numbers_installed: d.serial_numbers_installed.split(",").map((s) => s.trim()).filter(Boolean) }
          : {}),
      }));
    const res = await fetch(`${CRM_API}/api/v1/tickets/${ticketCode}/items-report`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({ lines }),
    });
    if (res.ok) {
      setMsg(`Laporan barang ${ticketCode} terkirim ke SCM.`);
      load(token);
    } else {
      const b = await res.json().catch(() => ({}));
      setErr(extractErrorMessage(b, "Gagal mengirim laporan barang"));
    }
  }

  async function resolveTicket(ticketCode: string, photoCount: number) {
    if (!token) return;
    setMsg(null);
    setErr(null);
    if (photoCount < 1) {
      setErr("Minimal 1 foto bukti pengerjaan wajib diunggah di langkah 1 sebelum menyelesaikan tiket.");
      return;
    }
    const f = resolveByTicket[ticketCode] || EMPTY_RESOLVE_FORM;
    if (
      !f.latitude.trim() ||
      !f.longitude.trim() ||
      !f.ont_serial_number.trim() ||
      !f.signal_dbm.trim() ||
      !f.speedtest_mbps.trim() ||
      !f.site_condition_notes.trim()
    ) {
      setErr("Semua kolom Profil Lokasi (Latitude, Longitude, Serial ONT, Redaman dBm, Speedtest Mbps, dan Catatan Kondisi) wajib diisi.");
      return;
    }
    const res = await fetch(`${CRM_API}/api/v1/tickets/${ticketCode}/resolve`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({
        site_profile: {
          latitude: Number(f.latitude),
          longitude: Number(f.longitude),
          ont_serial_number: f.ont_serial_number.trim(),
          signal_dbm: Number(f.signal_dbm),
          speedtest_mbps: Number(f.speedtest_mbps),
          site_condition_notes: f.site_condition_notes.trim(),
        },
        resolution_notes: f.resolution_notes.trim() || undefined,
      }),
    });
    if (res.ok) {
      setMsg(`Tiket ${ticketCode} selesai (RESOLVED)! Profil lokasi tersimpan & langganan aktif.`);
      load(token);
    } else {
      const b = await res.json().catch(() => ({}));
      setErr(extractErrorMessage(b, "Gagal menyelesaikan tiket"));
    }
  }

  return (
    <div className="min-h-screen bg-slate-900 text-slate-100">
      <header className="bg-slate-950 border-b border-slate-800 px-6 py-4">
        <div className="max-w-6xl mx-auto flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Link href="/teknisi">
              <img src="/brand/logos/telconusa-orbit-dark.svg" alt="TelcoNusa" className="h-8 w-auto" />
            </Link>
            <span className="px-2.5 py-0.5 rounded-lg bg-[#E11D2E] text-[11px] font-bold">
              CRM Internal Portal · :3001 · FIELD TECHNICIAN
            </span>
          </div>
          <div className="flex items-center gap-3 text-xs">
            <span className="text-slate-300 font-semibold">{user?.name} ({user?.code})</span>
            <a href={buildEmployeeSsoUrl(token)} className="px-3.5 py-2 rounded-xl bg-white/10 hover:bg-white/20 text-white font-bold">
              Portal Karyawan Saya (ESS)
            </a>
            <button onClick={() => { clearAuth(); router.push("/login"); }} className="px-3 py-2 rounded-xl border border-slate-700 cursor-pointer">
              Keluar
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-6xl mx-auto p-6 space-y-6">
        {msg && <div className="rounded-xl bg-emerald-950 border border-emerald-700 p-4 text-xs text-emerald-200">{msg}</div>}
        {err && <div className="rounded-xl bg-rose-950 border border-rose-700 p-4 text-xs text-rose-200">{err}</div>}

        {tickets.length === 0 && (
          <div className="rounded-2xl bg-slate-800/70 border border-slate-700 p-8 text-center text-sm text-slate-400">
            Belum ada tiket yang ditugaskan kepada Anda.
          </div>
        )}

        <div className="space-y-5">
          {tickets.map((t) => {
            const rf = resolveByTicket[t.ticket_code] || EMPTY_RESOLVE_FORM;
            const lines = itemsByTicket[t.ticket_code] || [];
            const returnPending = t.materials_status === "ISSUED" && !t.items_reported;

            return (
              <div key={t.ticket_code} className="rounded-2xl bg-white text-slate-900 p-6 shadow-md space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="font-mono-num font-extrabold text-base">
                      {t.ticket_code} · {t.type} — {t.recipient_name}
                    </div>
                    <div className="text-xs text-slate-600 mt-0.5">
                      {t.install_address?.address} ({t.install_address?.city_code}, {t.install_address?.postal_code})
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="px-2.5 py-1 rounded-full text-[11px] font-bold bg-slate-100 text-slate-700">
                      Material: {t.materials_status}
                    </span>
                    {returnPending && (
                      <span className="px-2.5 py-1 rounded-full text-[11px] font-bold bg-amber-100 text-amber-800">
                        Return Pending
                      </span>
                    )}
                    <span className={`px-3 py-1 rounded-full text-xs font-bold ${
                      t.status === "RESOLVED" || t.status === "CLOSED" ? "bg-emerald-100 text-emerald-800" : "bg-rose-100 text-[#BE123C]"
                    }`}>
                      {t.status}
                    </span>
                  </div>
                </div>

                {/* Required & Issued items */}
                {(t.required_items?.length > 0 || t.issued_items?.length > 0) && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs bg-slate-50 rounded-xl p-3">
                    <div>
                      <div className="font-bold text-slate-700 mb-1">Barang Dibutuhkan:</div>
                      {(t.required_items || []).map((i: any) => (
                        <div key={i.item_sku} className="font-mono-num">{i.item_sku} · {i.qty} {i.unit}</div>
                      ))}
                    </div>
                    <div>
                      <div className="font-bold text-slate-700 mb-1">Barang Dikeluarkan SCM:</div>
                      {(t.issued_items || []).length === 0 ? (
                        <div className="text-slate-400">Belum dikeluarkan</div>
                      ) : (
                        t.issued_items.map((i: any) => (
                          <div key={i.item_sku} className="font-mono-num">{i.item_sku} · {i.qty} {i.unit}</div>
                        ))
                      )}
                    </div>
                  </div>
                )}

                {(t.status === "ASSIGNED" || t.status === "REOPENED") && (
                  <button
                    onClick={() => startTicket(t.ticket_code)}
                    className="rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold px-4 py-2 cursor-pointer"
                  >
                    Mulai Kerjakan Tiket
                  </button>
                )}

                {t.status === "IN_PROGRESS" && (
                  <div className="space-y-4 pt-3 border-t border-slate-100">
                    {/* 1. Upload foto bukti */}
                    <div className="flex flex-wrap items-center justify-between gap-3 bg-slate-50 rounded-xl p-3 text-xs">
                      <div>
                        <span className="font-bold">1. Foto Bukti Pengerjaan</span>{" "}
                        <span className="text-slate-500">({t.photos?.length || 0} foto terunggah, minimal 1 wajib)</span>
                      </div>
                      <input
                        type="file"
                        accept="image/*"
                        onChange={(e) => uploadPhoto(t.ticket_code, e.target.files?.[0] || null)}
                        className="text-xs"
                      />
                    </div>

                    {/* 2. Laporan barang */}
                    {lines.length > 0 && (
                      <div className="bg-slate-50 rounded-xl p-3 space-y-2 text-xs">
                        <div className="font-bold">2. Laporan Barang Terpakai &amp; Dikembalikan</div>
                        {lines.map((ln, idx) => (
                          <div key={ln.item_sku} className="grid grid-cols-1 sm:grid-cols-4 gap-2">
                            <input readOnly value={ln.item_sku} className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 font-mono-num font-bold" />
                            <input
                              type="number"
                              min={0}
                              placeholder="Terpakai"
                              value={ln.used}
                              onChange={(e) => {
                                const copy = [...lines];
                                copy[idx] = { ...ln, used: e.target.value };
                                setItemsByTicket({ ...itemsByTicket, [t.ticket_code]: copy });
                              }}
                              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono-num"
                            />
                            <input
                              type="number"
                              min={0}
                              placeholder="Dikembalikan"
                              value={ln.returned}
                              onChange={(e) => {
                                const copy = [...lines];
                                copy[idx] = { ...ln, returned: e.target.value };
                                setItemsByTicket({ ...itemsByTicket, [t.ticket_code]: copy });
                              }}
                              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono-num"
                            />
                            <input
                              placeholder="Serial terpasang (opsional)"
                              value={ln.serial_numbers_installed}
                              onChange={(e) => {
                                const copy = [...lines];
                                copy[idx] = { ...ln, serial_numbers_installed: e.target.value };
                                setItemsByTicket({ ...itemsByTicket, [t.ticket_code]: copy });
                              }}
                              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono-num"
                            />
                          </div>
                        ))}
                        <button
                          onClick={() => reportItems(t.ticket_code)}
                          className="rounded-lg bg-slate-900 text-white font-bold px-3.5 py-1.5 cursor-pointer"
                        >
                          Kirim Laporan Barang ke SCM
                        </button>
                      </div>
                    )}

                    {/* 3. Profil lokasi & Resolve */}
                    <div className="space-y-2 text-xs">
                      <div className="font-bold">3. Profil Lokasi &amp; Penyelesaian Tiket</div>
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                        <input type="number" step="0.0001" value={rf.latitude} onChange={(e) => setResolveByTicket({ ...resolveByTicket, [t.ticket_code]: { ...rf, latitude: e.target.value } })} placeholder="Latitude (mis. -6.8842)" className="rounded-lg border border-slate-300 px-3 py-2 font-mono-num" />
                        <input type="number" step="0.0001" value={rf.longitude} onChange={(e) => setResolveByTicket({ ...resolveByTicket, [t.ticket_code]: { ...rf, longitude: e.target.value } })} placeholder="Longitude (mis. 107.6138)" className="rounded-lg border border-slate-300 px-3 py-2 font-mono-num" />
                        <input value={rf.ont_serial_number} onChange={(e) => setResolveByTicket({ ...resolveByTicket, [t.ticket_code]: { ...rf, ont_serial_number: e.target.value } })} placeholder="Serial Number ONT" className="rounded-lg border border-slate-300 px-3 py-2 font-mono-num" />
                        <input type="number" step="0.1" value={rf.signal_dbm} onChange={(e) => setResolveByTicket({ ...resolveByTicket, [t.ticket_code]: { ...rf, signal_dbm: e.target.value } })} placeholder="Redaman dBm (mis. -18.5)" className="rounded-lg border border-slate-300 px-3 py-2 font-mono-num" />
                        <input type="number" step="0.1" value={rf.speedtest_mbps} onChange={(e) => setResolveByTicket({ ...resolveByTicket, [t.ticket_code]: { ...rf, speedtest_mbps: e.target.value } })} placeholder="Speedtest Mbps" className="rounded-lg border border-slate-300 px-3 py-2 font-mono-num" />
                        <input value={rf.site_condition_notes} onChange={(e) => setResolveByTicket({ ...resolveByTicket, [t.ticket_code]: { ...rf, site_condition_notes: e.target.value } })} placeholder="Catatan kondisi lokasi..." className="rounded-lg border border-slate-300 px-3 py-2" />
                      </div>
                      <input value={rf.resolution_notes} onChange={(e) => setResolveByTicket({ ...resolveByTicket, [t.ticket_code]: { ...rf, resolution_notes: e.target.value } })} placeholder="Catatan penyelesaian (opsional)" className="w-full rounded-lg border border-slate-300 px-3 py-2" />
                      <button
                        onClick={() => resolveTicket(t.ticket_code, t.photos?.length || 0)}
                        className="rounded-lg bg-[#E11D2E] hover:bg-[#BE123C] text-white font-bold px-4 py-2 cursor-pointer"
                      >
                        ✓ Selesaikan Tiket (Resolve)
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </main>
    </div>
  );
}
