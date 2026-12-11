"use client";

import { useEffect, useState } from "react";
import { SCM_API, clearAuth, getAuth } from "@/lib/auth";

const SERVICES = [
  { name: "crm", label: "CRM" },
  { name: "hrm", label: "HRM" },
  { name: "finance", label: "Finance" },
];

export default function SettingsPage() {
  const [token, setToken] = useState<string | null>(null);
  const [urls, setUrls] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    const { token: t, user } = getAuth();
    if (!t || !user || !["SCM_MANAGER", "DIRECTOR"].includes(user.role)) {
      clearAuth();
      return;
    }
    setToken(t);
    fetch(`${SCM_API}/api/v1/settings/endpoints`, { headers: { Authorization: `Bearer ${t}` }, cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d && setUrls(d.endpoints || {}));
  }, []);

  async function save() {
    if (!token) return;
    const res = await fetch(`${SCM_API}/api/v1/settings/endpoints`, {
      method: "PUT",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify(urls),
    });
    const body = await res.json().catch(() => null);
    if (res.ok) {
      setUrls(body.endpoints || urls);
      setMsg("Base URL tersimpan dan langsung dipakai SCM.");
    } else setMsg(body?.detail || "Gagal menyimpan URL.");
  }

  async function test(name: string) {
    if (!token) return;
    const res = await fetch(`${SCM_API}/api/v1/settings/endpoints/test`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({ name, base_url: urls[name] || "" }),
    });
    const body = await res.json().catch(() => null);
    setMsg(res.ok ? `${name.toUpperCase()}: ${body.ok ? "terhubung" : "gagal"} (${body.detail}, ${body.latency_ms} ms)` : body?.detail || "Gagal menguji.");
  }

  return (
    <div className="max-w-3xl space-y-4">
      <div>
        <h1 className="font-display text-xl font-extrabold">Koneksi Layanan</h1>
        <p className="text-sm text-slate-500">Base URL ngrok CRM, HRM, dan Finance; berlaku tanpa restart.</p>
      </div>
      {msg && <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs font-semibold text-emerald-800">{msg}</div>}
      <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5">
        {SERVICES.map((svc) => (
          <div key={svc.name} className="flex flex-wrap items-center gap-2">
            <label className="w-20 text-xs font-bold">{svc.label}</label>
            <input
              value={urls[svc.name] || ""}
              onChange={(e) => setUrls({ ...urls, [svc.name]: e.target.value })}
              placeholder="https://xxxx.ngrok-free.app"
              className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 font-mono num text-xs"
            />
            <button onClick={() => test(svc.name)} className="rounded-lg bg-slate-900 px-3 py-2 text-xs font-bold text-white">Tes</button>
          </div>
        ))}
        <button onClick={save} className="rounded-lg bg-[#E11D2E] px-4 py-2 text-xs font-bold text-white">Simpan URL</button>
      </div>
    </div>
  );
}
