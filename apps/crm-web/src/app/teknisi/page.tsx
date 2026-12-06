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
  const [filter, setFilter] = useState<"ALL" | "ACTIVE" | "DONE">("ALL");
  const [itemsByTicket, setItemsByTicket] = useState<Record<string, ItemLineDraft[]>>({});
  const [resolveByTicket, setResolveByTicket] = useState<Record<string, ResolveFormDraft>>({});
  const [siteProfileByTicket, setSiteProfileByTicket] = useState<Record<string, any>>({});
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

  async function loadTicketSiteProfile(ticketCode: string) {
    if (!token) return;
    const res = await fetch(`${CRM_API}/api/v1/tickets/${ticketCode}`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    if (res.ok) {
      const detail = await res.json();
      setSiteProfileByTicket((prev) => ({ ...prev, [ticketCode]: detail.site_profile || null }));
    }
  }

  async function startTicket(ticketCode: string) {
    if (!token) return;
    setMsg(null);
    setErr(null);
    const res = await fetch(`${CRM_API}/api/v1/tickets/${ticketCode}/start`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    if (res.ok) {
      setMsg(`Tiket ${ticketCode} dimulai (IN_PROGRESS). Silakan unggah foto bukti & isi profil lokasi.`);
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
      setMsg(`Foto bukti ${ticketCode} terunggah (total ${d.photo_count} foto).`);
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
      setMsg(`Tiket ${ticketCode} selesai (RESOLVED)! Profil lokasi tersimpan & langganan otomatis aktif.`);
      load(token);
    } else {
      const b = await res.json().catch(() => ({}));
      setErr(extractErrorMessage(b, "Gagal menyelesaikan tiket"));
    }
  }

  const assignedCount = tickets.filter((t) => t.status === "ASSIGNED" || t.status === "REOPENED").length;
  const inProgressCount = tickets.filter((t) => t.status === "IN_PROGRESS").length;
  const doneCount = tickets.filter((t) => t.status === "RESOLVED" || t.status === "CLOSED").length;
  const returnPendingCount = tickets.filter((t) => t.materials_status === "ISSUED" && !t.items_reported).length;

  const visibleTickets = tickets.filter((t) => {
    if (filter === "ACTIVE") return t.status !== "RESOLVED" && t.status !== "CLOSED";
    if (filter === "DONE") return t.status === "RESOLVED" || t.status === "CLOSED";
    return true;
  });

  return (
    <div className="min-h-screen bg-[#F5F7FA] text-slate-900">
      <header className="bg-[#0B1221] text-white border-b border-white/10 px-5 sm:px-6 py-3.5 sticky top-0 z-30">
        <div className="max-w-6xl mx-auto flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <Link href="/teknisi">
              <img src="/brand/logos/telconusa-orbit-dark.svg" alt="TelcoNusa" className="h-8 w-auto" />
            </Link>
            <span className="px-2.5 py-0.5 rounded-full bg-[#E11D2E] text-[11px] font-bold">
              FIELD WORKBENCH
            </span>
          </div>
          <div className="flex items-center gap-2.5 text-xs">
            <span className="text-slate-300 font-semibold hidden sm:inline">{user?.name} ({user?.code})</span>
            <button
              type="button"
              onClick={() => token && load(token)}
              className="px-3 py-1.5 rounded-xl bg-white/10 hover:bg-white/20 text-white font-bold cursor-pointer"
            >
              ↻ Refresh
            </button>
            <a href={buildEmployeeSsoUrl(token)} className="px-3.5 py-1.5 rounded-xl bg-white/10 hover:bg-white/20 text-white font-bold">
              ESS ↗
            </a>
            <button onClick={() => { clearAuth(); router.push("/login"); }} className="px-3 py-1.5 rounded-xl border border-white/20 text-slate-200 cursor-pointer">
              Keluar
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-6xl mx-auto p-5 sm:p-6 space-y-6">
        {msg && <div className="rounded-2xl bg-emerald-50 border border-emerald-200 px-5 py-3.5 text-xs font-semibold text-emerald-800">{msg}</div>}
        {err && <div className="rounded-2xl bg-rose-50 border border-rose-200 px-5 py-3.5 text-xs font-semibold text-rose-800">{err}</div>}

        {/* KPI Cards */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {[
            { label: "Tugas Baru (ASSIGNED)", val: assignedCount, border: "border-l-[#E11D2E]" },
            { label: "Sedang Dikerjakan", val: inProgressCount, border: "border-l-amber-500" },
            { label: "Selesai (RESOLVED)", val: doneCount, border: "border-l-emerald-600" },
            { label: "Return Material Pending", val: returnPendingCount, border: "border-l-blue-600" },
          ].map((k) => (
            <div key={k.label} className={`bg-white rounded-2xl border border-slate-200/80 border-l-4 ${k.border} p-4 shadow-xs`}>
              <div className="text-xs text-slate-500">{k.label}</div>
              <div className="font-mono-num text-2xl font-extrabold text-slate-900 mt-1">{k.val}</div>
            </div>
          ))}
        </div>

        {/* Filter Bar */}
        <div className="flex items-center justify-between">
          <div className="flex gap-2">
            {[
              { id: "ALL", label: `Semua (${tickets.length})` },
              { id: "ACTIVE", label: `Aktif (${assignedCount + inProgressCount})` },
              { id: "DONE", label: `Selesai (${doneCount})` },
            ].map((f) => (
              <button
                key={f.id}
                onClick={() => setFilter(f.id as any)}
                className={`px-4 py-1.5 rounded-full text-xs font-bold cursor-pointer ${
                  filter === f.id ? "bg-[#E11D2E] text-white" : "bg-white border border-slate-200 text-slate-600"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>

        {visibleTickets.length === 0 && (
          <div className="rounded-2xl bg-white border border-slate-200 p-10 text-center text-sm text-slate-400">
            Belum ada tiket pada kategori ini.
          </div>
        )}

        <div className="space-y-5">
          {visibleTickets.map((t) => {
            const rf = resolveByTicket[t.ticket_code] || EMPTY_RESOLVE_FORM;
            const lines = itemsByTicket[t.ticket_code] || [];
            const photoCount = t.photos?.length || 0;
            const returnPending = t.materials_status === "ISSUED" && !t.items_reported;
            const prevSiteProfile = siteProfileByTicket[t.ticket_code];

            return (
              <div key={t.ticket_code} className="rounded-3xl bg-white border border-slate-200/90 p-6 shadow-xs space-y-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono-num font-extrabold text-base text-slate-900">{t.ticket_code}</span>
                      <span className="px-2.5 py-0.5 rounded-md bg-slate-100 text-[11px] font-bold">{t.type}</span>
                      <span className="text-sm font-bold text-slate-700">— {t.recipient_name}</span>
                    </div>
                    <div className="text-xs text-slate-600 mt-1">
                      📍 {t.install_address?.address} ({t.install_address?.city_code} · {t.install_address?.postal_code})
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="px-3 py-1 rounded-full text-[11px] font-bold bg-slate-100 text-slate-700">
                      Material: {t.materials_status}
                    </span>
                    {returnPending && (
                      <span className="px-3 py-1 rounded-full text-[11px] font-bold bg-amber-100 text-amber-800">
                        ⚠ Return Pending
                      </span>
                    )}
                    <span className={`px-3 py-1 rounded-full text-xs font-bold ${
                      t.status === "RESOLVED" || t.status === "CLOSED"
                        ? "bg-emerald-100 text-emerald-800"
                        : t.status === "IN_PROGRESS"
                        ? "bg-amber-100 text-amber-800"
                        : "bg-rose-100 text-[#BE123C]"
                    }`}>
                      {t.status}
                    </span>
                  </div>
                </div>

                {/* Previous site profile button for maintenance / complaint */}
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => loadTicketSiteProfile(t.ticket_code)}
                    className="px-3 py-1.5 rounded-xl bg-slate-100 hover:bg-slate-200 text-[11px] font-bold text-slate-700 cursor-pointer"
                  >
                    Lihat Profil Lokasi Tercatat
                  </button>
                  {prevSiteProfile && (
                    <span className="text-[11px] font-mono-num text-emerald-700 bg-emerald-50 border border-emerald-200 px-3 py-1 rounded-xl">
                      ONT: {prevSiteProfile.ont_serial_number} · {prevSiteProfile.signal_dbm} dBm · {prevSiteProfile.speedtest_mbps} Mbps ({prevSiteProfile.site_condition_notes})
                    </span>
                  )}
                </div>

                {/* Required & Issued items */}
                {(t.required_items?.length > 0 || t.issued_items?.length > 0) && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs bg-slate-50 border border-slate-200/70 rounded-2xl p-4">
                    <div>
                      <div className="font-bold text-slate-700 mb-1">Material Dibutuhkan:</div>
                      {(t.required_items || []).map((i: any) => (
                        <div key={i.item_sku} className="font-mono-num text-slate-600">• {i.item_sku} ({i.qty} {i.unit})</div>
                      ))}
                    </div>
                    <div>
                      <div className="font-bold text-slate-700 mb-1">Material Dikeluarkan SCM:</div>
                      {(t.issued_items || []).length === 0 ? (
                        <div className="text-slate-400">Belum dikeluarkan gudang SCM</div>
                      ) : (
                        t.issued_items.map((i: any) => (
                          <div key={i.item_sku} className="font-mono-num text-emerald-700">✓ {i.item_sku} ({i.qty} {i.unit})</div>
                        ))
                      )}
                    </div>
                  </div>
                )}

                {(t.status === "ASSIGNED" || t.status === "REOPENED") && (
                  <button
                    onClick={() => startTicket(t.ticket_code)}
                    className="rounded-xl bg-[#0B1221] hover:bg-[#E11D2E] text-white text-xs font-bold px-5 py-2.5 cursor-pointer transition"
                  >
                    ▶ Mulai Kerjakan Tiket
                  </button>
                )}

                {t.status === "IN_PROGRESS" && (
                  <div className="space-y-4 pt-4 border-t border-slate-100">
                    {/* Step 1: Photo */}
                    <div className={`flex flex-wrap items-center justify-between gap-3 rounded-2xl p-4 text-xs border ${
                      photoCount > 0 ? "bg-emerald-50/70 border-emerald-200" : "bg-amber-50/70 border-amber-200"
                    }`}>
                      <div>
                        <span className="font-bold text-slate-900">1. Foto Bukti Pengerjaan</span>{" "}
                        <span className={`font-semibold ${photoCount > 0 ? "text-emerald-700" : "text-amber-800"}`}>
                          {photoCount > 0 ? `(✓ ${photoCount} foto terunggah)` : "(Wajib minimal 1 foto)"}
                        </span>
                      </div>
                      <input
                        type="file"
                        accept="image/*"
                        onChange={(e) => uploadPhoto(t.ticket_code, e.target.files?.[0] || null)}
                        className="text-xs file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:bg-slate-900 file:text-white file:font-bold file:cursor-pointer"
                      />
                    </div>

                    {/* Step 2: Material report */}
                    {lines.length > 0 && (
                      <div className="bg-slate-50 border border-slate-200/80 rounded-2xl p-4 space-y-2.5 text-xs">
                        <div className="font-bold text-slate-900">2. Laporan Barang Terpakai &amp; Dikembalikan ke SCM</div>
                        {lines.map((ln, idx) => (
                          <div key={ln.item_sku} className="grid grid-cols-1 sm:grid-cols-4 gap-2">
                            <input readOnly value={ln.item_sku} className="rounded-xl border border-slate-200 bg-white px-3 py-2 font-mono-num font-bold" />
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
                              className="rounded-xl border border-slate-300 bg-white px-3 py-2 font-mono-num"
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
                              className="rounded-xl border border-slate-300 bg-white px-3 py-2 font-mono-num"
                            />
                            <input
                              placeholder="Serial terpasang (opsional)"
                              value={ln.serial_numbers_installed}
                              onChange={(e) => {
                                const copy = [...lines];
                                copy[idx] = { ...ln, serial_numbers_installed: e.target.value };
                                setItemsByTicket({ ...itemsByTicket, [t.ticket_code]: copy });
                              }}
                              className="rounded-xl border border-slate-300 bg-white px-3 py-2 font-mono-num"
                            />
                          </div>
                        ))}
                        <button
                          onClick={() => reportItems(t.ticket_code)}
                          className="rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-bold px-4 py-2 cursor-pointer"
                        >
                          Kirim Laporan Barang ke SCM
                        </button>
                      </div>
                    )}

                    {/* Step 3: Site Profile & Resolve */}
                    <div className="space-y-3 text-xs">
                      <div className="font-bold text-slate-900">3. Profil Lokasi &amp; Penyelesaian Tiket</div>
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                        <input type="number" step="0.0001" value={rf.latitude} onChange={(e) => setResolveByTicket({ ...resolveByTicket, [t.ticket_code]: { ...rf, latitude: e.target.value } })} placeholder="Latitude (mis. -6.8842)" className="rounded-xl border border-slate-300 px-3 py-2 font-mono-num" />
                        <input type="number" step="0.0001" value={rf.longitude} onChange={(e) => setResolveByTicket({ ...resolveByTicket, [t.ticket_code]: { ...rf, longitude: e.target.value } })} placeholder="Longitude (mis. 107.6138)" className="rounded-xl border border-slate-300 px-3 py-2 font-mono-num" />
                        <input value={rf.ont_serial_number} onChange={(e) => setResolveByTicket({ ...resolveByTicket, [t.ticket_code]: { ...rf, ont_serial_number: e.target.value } })} placeholder="Serial Number ONT" className="rounded-xl border border-slate-300 px-3 py-2 font-mono-num" />
                        <input type="number" step="0.1" value={rf.signal_dbm} onChange={(e) => setResolveByTicket({ ...resolveByTicket, [t.ticket_code]: { ...rf, signal_dbm: e.target.value } })} placeholder="Redaman dBm (mis. -18.5)" className="rounded-xl border border-slate-300 px-3 py-2 font-mono-num" />
                        <input type="number" step="0.1" value={rf.speedtest_mbps} onChange={(e) => setResolveByTicket({ ...resolveByTicket, [t.ticket_code]: { ...rf, speedtest_mbps: e.target.value } })} placeholder="Speedtest Mbps" className="rounded-xl border border-slate-300 px-3 py-2 font-mono-num" />
                        <input value={rf.site_condition_notes} onChange={(e) => setResolveByTicket({ ...resolveByTicket, [t.ticket_code]: { ...rf, site_condition_notes: e.target.value } })} placeholder="Catatan kondisi lokasi..." className="rounded-xl border border-slate-300 px-3 py-2" />
                      </div>
                      <input value={rf.resolution_notes} onChange={(e) => setResolveByTicket({ ...resolveByTicket, [t.ticket_code]: { ...rf, resolution_notes: e.target.value } })} placeholder="Catatan penyelesaian (opsional)" className="w-full rounded-xl border border-slate-300 px-3 py-2" />
                      <button
                        onClick={() => resolveTicket(t.ticket_code, photoCount)}
                        className="rounded-xl bg-[#E11D2E] hover:bg-[#BE123C] text-white font-bold px-5 py-2.5 cursor-pointer shadow-sm"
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
