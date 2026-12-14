"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { FINANCE_ROLES, HRM_API, saveAuth } from "@/lib/auth";

const ROLE_LABELS: Record<string, string> = {
  FINANCE_MANAGER: "Manajer Keuangan",
  AP_STAFF: "Staf AP",
  AR_STAFF: "Staf AR",
  ACCOUNTANT: "Akuntan",
  DIRECTOR: "Direktur Utama",
};

const DEMO_PASSWORD = process.env.NEXT_PUBLIC_DEMO_PASSWORD || "";

const DEMO_ACCOUNTS = [
  {
    name: "Maya Anggraini",
    role: "Manajer Keuangan",
    email: "maya@telkonusa.test",
    badge: "FINANCE_MANAGER",
    scope: "Akses penuh AR, AP, Approval & Tutup Buku",
  },
  {
    name: "Eko Wibowo",
    role: "Staf AR",
    email: "eko@telkonusa.test",
    badge: "AR_STAFF",
    scope: "Kirim Invoice & Konfirmasi Bayar AR",
  },
  {
    name: "Fajar Nugroho",
    role: "Staf AP",
    email: "fajar@telkonusa.test",
    badge: "AP_STAFF",
    scope: "Bayar Vendor Bill (3-Way Match)",
  },
  {
    name: "Citra Melati",
    role: "Akuntan",
    email: "citra@telkonusa.test",
    badge: "ACCOUNTANT",
    scope: "Laporan & Lock/Unlock Fiscal Period",
  },
  {
    name: "Hendra Wijaya",
    role: "Direktur Utama",
    email: "hendra@telkonusa.test",
    badge: "DIRECTOR",
    scope: "Approval PO/Payroll, Tutup Buku & Endpoints",
  },
];

export default function FinanceLoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("maya@telkonusa.test");
  const [password, setPassword] = useState(DEMO_PASSWORD);
  const [showPw, setShowPw] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${HRM_API}/api/v1/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email.trim(), password }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error?.message || data.detail || "Email atau password salah");
      if (!FINANCE_ROLES.includes(data.user.role)) {
        throw new Error(
          `Akun Anda (${ROLE_LABELS[data.user.role] || data.user.role}) tidak punya akses ke halaman Keuangan. Gunakan Portal Karyawan atau halaman divisi Anda.`
        );
      }
      saveAuth(data.access_token, data.user);
      router.push("/");
    } catch (err: any) {
      setError(err.message || "Tidak bisa terhubung ke server login HRM.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-[#F3F5F9] flex items-center justify-center p-4 sm:p-6">
      <div className="animate-fade-in grid w-full max-w-4xl grid-cols-1 overflow-hidden rounded-3xl border border-[#E6E9F0] bg-white shadow-xl shadow-slate-900/5 md:grid-cols-12">
        {/* Left Brand Panel */}
        <div className="relative flex flex-col justify-between bg-[#0F172A] p-8 text-white md:col-span-5">
          <div>
            <img src="/brand/logos/telconusa-orbit-dark.svg" alt="TelcoNusa" className="h-8 w-auto" />
            <div className="mt-8 inline-flex items-center gap-2 rounded-full bg-white/10 px-3 py-1 text-[11px] font-semibold text-rose-300">
              <span className="h-1.5 w-1.5 rounded-full bg-[#E11D2E]" />
              TelcoNusa Finance
            </div>
            <h1 className="mt-4 font-display text-2xl font-extrabold leading-tight tracking-tight">
              Dashboard Keuangan, Buku Besar &amp; Approval Anggaran.
            </h1>
            <p className="mt-3 text-xs leading-relaxed text-slate-400">
              Terhubung langsung dengan CRM, SCM, dan HRM dengan jurnal otomatis dan Trial Balance seimbang.
            </p>
          </div>

          <div className="mt-8 space-y-2.5 border-t border-white/10 pt-5 text-xs text-slate-300">
            <div className="flex items-center gap-2.5">
              <span className="grid h-6 w-6 place-items-center rounded-lg bg-emerald-500/15 text-emerald-400 font-bold">✓</span>
              <span>Jurnal otomatis untuk AR, AP, Komisi &amp; Payroll</span>
            </div>
            <div className="flex items-center gap-2.5">
              <span className="grid h-6 w-6 place-items-center rounded-lg bg-sky-500/15 text-sky-400 font-bold">✓</span>
              <span>Approval PO dari SCM &amp; Payroll dari HRM</span>
            </div>
            <div className="flex items-center gap-2.5">
              <span className="grid h-6 w-6 place-items-center rounded-lg bg-rose-500/15 text-rose-400 font-bold">✓</span>
              <span>Login terpusat dengan akun HRM (SSO)</span>
            </div>
          </div>
        </div>

        {/* Right Login Form */}
        <div className="flex flex-col justify-center p-8 sm:p-10 md:col-span-7">
          <div className="mb-6">
            <h2 className="font-display text-xl font-extrabold text-slate-900">Login Finance</h2>
            <p className="mt-1 text-xs text-slate-500">
              Masuk menggunakan akun divisi Keuangan atau Direksi.
            </p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-slate-700">Email</label>
              <input
                required
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="nama@telkonusa.test"
                className="w-full rounded-xl border border-[#D5DBE6] bg-[#F7F8FB] px-3.5 py-2.5 text-sm text-slate-900 outline-none transition focus:border-[#E11D2E] focus:bg-white focus:ring-3 focus:ring-rose-100"
              />
            </div>

            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <label className="text-xs font-semibold text-slate-700">Password</label>
                <button
                  type="button"
                  onClick={() => setShowPw((s) => !s)}
                  className="text-[11px] font-semibold text-slate-500 hover:text-slate-800 cursor-pointer"
                >
                  {showPw ? "Hide" : "Show"}
                </button>
              </div>
              <input
                required
                type={showPw ? "text" : "password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Masukkan password"
                className="w-full rounded-xl border border-[#D5DBE6] bg-[#F7F8FB] px-3.5 py-2.5 text-sm text-slate-900 outline-none transition focus:border-[#E11D2E] focus:bg-white focus:ring-3 focus:ring-rose-100"
              />
            </div>

            {error && (
              <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-700">
                {error}
              </div>
            )}

            <button
              disabled={loading}
              type="submit"
              className="w-full rounded-xl bg-[#E11D2E] py-3 font-display text-sm font-bold text-white shadow-sm shadow-rose-600/20 transition hover:bg-[#BE123C] disabled:opacity-50 cursor-pointer"
            >
              {loading ? "Memverifikasi..." : "Login"}
            </button>
          </form>

          <div className="mt-6 border-t border-[#E6E9F0] pt-5">
            <div className="mb-2.5 text-[11px] font-semibold text-slate-400">
              {DEMO_PASSWORD
                ? "Akun demo (5 role) — klik untuk isi email & password"
                : "Akun demo (5 role) — klik untuk isi email"}
            </div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {DEMO_ACCOUNTS.map((acc) => {
                const active = email === acc.email;
                return (
                  <button
                    key={acc.email}
                    type="button"
                    onClick={() => {
                      setEmail(acc.email);
                      if (DEMO_PASSWORD) setPassword(DEMO_PASSWORD);
                    }}
                    className={`rounded-xl border px-3 py-2 text-left transition cursor-pointer last:sm:col-span-2 ${
                      active
                        ? "border-[#E11D2E] bg-rose-50/70 text-slate-900"
                        : "border-[#E6E9F0] bg-[#F7F8FB] text-slate-700 hover:border-slate-300 hover:bg-white"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold truncate">{acc.name}</span>
                      <span className="shrink-0 rounded-md bg-white/80 px-1.5 py-0.5 text-[10px] font-semibold text-slate-600 ring-1 ring-slate-200/80">
                        {acc.role}
                      </span>
                    </div>
                    <div className="mt-0.5 font-mono-num text-[10.5px] text-slate-500">{acc.email}</div>
                    <div className="mt-0.5 text-[10.5px] text-slate-500">{acc.scope}</div>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
