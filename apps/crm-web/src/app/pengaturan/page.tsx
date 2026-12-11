"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CRM_API, clearAuth, getAuth } from "@/lib/auth";

const SERVICES = [
  { name: "hrm", label: "HRM" },
  { name: "scm", label: "SCM" },
  { name: "finance", label: "Finance" },
];

export default function ConnectionSettingsPage() {
  const router = useRouter();
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<any>(null);
  const [urls, setUrls] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function load(t: string) {
    const res = await fetch(`${CRM_API}/api/v1/settings/endpoints`, {
      headers: { Authorization: `Bearer ${t}` },
      cache: "no-store",
    });
    if (res.status === 401 || res.status === 403) {
      clearAuth();
      router.replace("/login");
      return;
    }
    if (res.ok) setUrls((await res.json()).endpoints || {});
  }

  useEffect(() => {
    const { token: t, user: u } = getAuth();
    if (!t || !u || !["CRM_MANAGER", "DIRECTOR"].includes(u.role)) {
      router.replace("/manager");
      return;
    }
    setToken(t);
    setUser(u);
    load(t);
  }, []);

  async function save() {
    if (!token) return;
    setBusy(true);
    const res = await fetch(`${CRM_API}/api/v1/settings/endpoints`, {
      method: "PUT",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify(urls),
    });
    const body = await res.json().catch(() => null);
    setBusy(false);
    if (res.ok) {
      setUrls(body.endpoints || urls);
      setMsg("Base URL tersimpan dan langsung dipakai CRM.");
    } else {
      setMsg(body?.detail || "Gagal menyimpan URL.");
    }
  }

  async function test(name: string) {
    if (!token) return;
    setMsg(`Menguji ${name.toUpperCase()}...`);
    const res = await fetch(`${CRM_API}/api/v1/settings/endpoints/test`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({ name, base_url: urls[name] || "" }),
    });
    const body = await res.json().catch(() => null);
    setMsg(
      res.ok
        ? `${name.toUpperCase()}: ${body.ok ? "terhubung" : "gagal"} (${body.detail}, ${body.latency_ms} ms)`
        : body?.detail || "Gagal menguji koneksi.",
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white px-6 py-4">
        <div className="mx-auto flex max-w-3xl items-center justify-between">
          <div>
            <div className="font-display text-lg font-extrabold">Koneksi Layanan</div>
            <div className="text-xs text-slate-500">{user?.name} · {user?.role}</div>
          </div>
          <Link href="/manager" className="rounded-xl border border-slate-200 px-3 py-2 text-xs font-bold">
            Kembali
          </Link>
        </div>
      </header>
      <main className="mx-auto max-w-3xl space-y-4 p-6">
        <p className="text-sm text-slate-600">
          Isi base URL ngrok untuk layanan lain. Perubahan langsung dipakai untuk HTTP dan event keluar CRM.
        </p>
        {msg && <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs font-semibold text-emerald-800">{msg}</div>}
        <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5">
          {SERVICES.map((svc) => (
            <div key={svc.name} className="flex flex-wrap items-center gap-2">
              <label className="w-24 text-xs font-bold">{svc.label}</label>
              <input
                value={urls[svc.name] || ""}
                onChange={(e) => setUrls({ ...urls, [svc.name]: e.target.value })}
                placeholder="https://xxxx.ngrok-free.app"
                className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 font-mono-num text-xs"
              />
              <button onClick={() => test(svc.name)} className="rounded-lg bg-slate-900 px-3 py-2 text-xs font-bold text-white">
                Tes
              </button>
            </div>
          ))}
          <button onClick={save} disabled={busy} className="mt-2 rounded-lg bg-[#E11D2E] px-4 py-2 text-xs font-bold text-white disabled:opacity-50">
            {busy ? "Menyimpan..." : "Simpan URL"}
          </button>
        </div>
      </main>
    </div>
  );
}
