"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { CustomerUser, clearCustomerAuth, getCustomerAuth } from "@/lib/auth";

interface TelcoNavbarProps {
  activeSegment?: "personal" | "enterprise" | "about";
  searchValue?: string;
  onSearchChange?: (val: string) => void;
  onSelectBusinessLine?: (line: string) => void;
}

const PRODUK_COL_1 = [
  {
    title: "TelcoHome Fiber",
    desc: "Hiburan & Internet Rumah",
    href: "/order?sku=HOME-50",
    line: "HOME",
  },
  {
    title: "Prabayar 5G+",
    desc: "Kuota 5G Cepat Tanpa Batas Jam",
    href: "/order?sku=MOB-PRE-50",
    line: "PREPAID",
  },
  {
    title: "Pascabayar Priority",
    desc: "Tagihan Bulanan Fleksibel",
    href: "/order?sku=MOB-POST-50",
    line: "POSTPAID",
  },
  {
    title: "TelcoHome 20 Mbps",
    desc: "Internet Rumah Terjangkau",
    href: "/order?sku=HOME-20",
    line: "HOME",
  },
  {
    title: "TelcoHome 100 Mbps",
    desc: "Gaming, 4K & Smart Home",
    href: "/order?sku=HOME-100",
    line: "HOME",
  },
];

const PRODUK_COL_2 = [
  {
    title: "Cek Cakupan Fiber",
    desc: "Jakarta, Bandung & Surabaya",
    href: "/#cakupan",
  },
  {
    title: "TelcoNusa 5G+",
    desc: "Kecepatan Ultra hingga 1.2 Gbps",
    href: "/#produk",
  },
  {
    title: "Program Referral",
    desc: "Prioritas Penjadwalan Teknisi",
    href: "/order?sku=HOME-50",
  },
  {
    title: "Modem ONT Wi-Fi 6",
    desc: "Gratis Sewa Perangkat & Instalasi",
    href: "/#keunggulan",
  },
  {
    title: "Layanan CS 24/7",
    desc: "Bantuan & Tiket Gangguan Cepat",
    href: "/bantuan",
  },
];

const TAGIHAN_MENU = [
  {
    title: "Portal MyTelcoNusa",
    desc: "Pantau langganan aktif & status pemasangan",
    href: "/portal",
  },
  {
    title: "Invoice & Virtual Account",
    desc: "Lihat tagihan PPN 11% dan nomor VA pembayaran",
    href: "/portal?tab=invoices",
  },
  {
    title: "Pesan untuk Orang Lain",
    desc: "Daftarkan paket untuk rumah keluarga atau kantor",
    href: "/order?sku=HOME-50",
  },
  {
    title: "Ajukan Maintenance / Keluhan",
    desc: "Buat tiket perbaikan langsung ke teknisi",
    href: "/portal?tab=support",
  },
];

export default function TelcoNavbar({
  activeSegment = "personal",
  searchValue,
  onSearchChange,
  onSelectBusinessLine,
}: TelcoNavbarProps) {
  const router = useRouter();
  const navRef = useRef<HTMLDivElement>(null);
  const [user, setUser] = useState<CustomerUser | null>(null);
  const [openMenu, setOpenMenu] = useState<"produk" | "layanan" | "cs" | null>(null);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [lang, setLang] = useState<"ID" | "EN">("ID");
  const [localSearch, setLocalSearch] = useState(searchValue || "");

  useEffect(() => {
    const auth = getCustomerAuth();
    if (auth.token && auth.user && auth.user.role === "CUSTOMER") {
      setUser(auth.user);
    } else {
      setUser(null);
    }
  }, []);

  useEffect(() => {
    if (searchValue !== undefined) setLocalSearch(searchValue);
  }, [searchValue]);

  useEffect(() => {
    function handleOutside(e: MouseEvent) {
      if (navRef.current && !navRef.current.contains(e.target as Node)) {
        setOpenMenu(null);
      }
    }
    function handleEsc(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setOpenMenu(null);
        setMobileOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleEsc);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleEsc);
    };
  }, []);

  function handleSearchInput(val: string) {
    setLocalSearch(val);
    if (onSearchChange) onSearchChange(val);
  }

  function handleSearchSubmit(e: React.FormEvent) {
    e.preventDefault();
    const q = localSearch.trim();
    if (!q) return;
    if (onSearchChange) {
      const el = document.getElementById("produk");
      if (el) el.scrollIntoView({ behavior: "smooth" });
    } else {
      router.push(`/?q=${encodeURIComponent(q)}#produk`);
    }
    setOpenMenu(null);
  }

  function handleLogout() {
    clearCustomerAuth();
    setUser(null);
    router.push("/");
  }

  return (
    <div ref={navRef} className="sticky top-0 z-50 bg-white shadow-[0_1px_0_0_rgba(15,23,42,0.06)]">
      {/* Row 1: Top Utility Bar (Telkomsel-style slim bar) */}
      <div className="bg-[#F7F8FA] border-b border-slate-200/70">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-9 flex items-center justify-between text-xs">
          <div className="flex items-center gap-6">
            <Link
              href="/"
              className={`font-semibold transition ${
                activeSegment === "personal" ? "text-[#E11D2E]" : "text-slate-500 hover:text-slate-900"
              }`}
            >
              Personal
            </Link>
            <Link
              href="/#produk"
              onClick={() => onSelectBusinessLine?.("HOME")}
              className={`font-medium transition ${
                activeSegment === "enterprise" ? "text-[#E11D2E]" : "text-slate-500 hover:text-slate-900"
              }`}
            >
              Enterprise
            </Link>
            <Link
              href="/#keunggulan"
              className={`hidden sm:inline font-medium transition ${
                activeSegment === "about" ? "text-[#E11D2E]" : "text-slate-500 hover:text-slate-900"
              }`}
            >
              Tentang Kami
            </Link>
          </div>

          <div className="flex items-center gap-4 sm:gap-5">
            <Link
              href="/portal"
              className="hidden md:inline-flex items-center gap-1.5 font-semibold text-slate-800 hover:text-[#E11D2E] transition"
            >
              <span className="inline-flex items-center justify-center w-4 h-4 rounded bg-[#E11D2E] text-white text-[9px] font-extrabold">
                T
              </span>
              MyTelcoNusa
            </Link>

            {user ? (
              <div className="flex items-center gap-3">
                <Link
                  href="/portal"
                  className="inline-flex items-center gap-1 font-semibold text-[#E11D2E] hover:underline"
                >
                  {user.name.split(" ")[0]}
                  <span className="text-[10px]">↗</span>
                </Link>
                <button
                  type="button"
                  onClick={handleLogout}
                  className="text-slate-400 hover:text-slate-700 font-medium cursor-pointer"
                >
                  Keluar
                </button>
              </div>
            ) : (
              <Link
                href="/login"
                className="inline-flex items-center gap-1 font-medium text-slate-600 hover:text-[#E11D2E] transition"
              >
                Login
                <span className="text-[10px]">↗</span>
              </Link>
            )}

            <div className="hidden sm:flex items-center gap-1.5 pl-2 border-l border-slate-200">
              <button
                type="button"
                onClick={() => setLang("ID")}
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold cursor-pointer transition ${
                  lang === "ID" ? "bg-slate-200/80 text-slate-900" : "text-slate-400 hover:text-slate-700"
                }`}
              >
                <span className="w-2.5 h-2.5 rounded-full overflow-hidden inline-flex flex-col border border-slate-300">
                  <span className="h-1/2 bg-[#E11D2E]" />
                  <span className="h-1/2 bg-white" />
                </span>
                ID
              </button>
              <button
                type="button"
                onClick={() => setLang("EN")}
                className={`px-1.5 py-0.5 rounded-full text-[11px] font-semibold cursor-pointer transition ${
                  lang === "EN" ? "bg-slate-200/80 text-slate-900" : "text-slate-400 hover:text-slate-700"
                }`}
              >
                EN
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Row 2: Main White Navigation Bar */}
      <header className="bg-white">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-7">
            <Link href="/" onClick={() => setOpenMenu(null)} className="flex items-center shrink-0">
              <img src="/brand/logos/telconusa-orbit-light.svg" alt="TelcoNusa" className="h-8 sm:h-9 w-auto" />
            </Link>

            <nav className="hidden lg:flex items-center gap-6 text-[13.5px] font-semibold text-slate-800">
              <button
                type="button"
                onClick={() => setOpenMenu(openMenu === "produk" ? null : "produk")}
                className={`inline-flex items-center gap-1.5 py-2 cursor-pointer transition ${
                  openMenu === "produk" ? "text-[#E11D2E]" : "hover:text-[#E11D2E]"
                }`}
              >
                Produk
                <svg
                  className={`w-3.5 h-3.5 transition-transform ${openMenu === "produk" ? "rotate-180 text-[#E11D2E]" : "text-slate-400"}`}
                  viewBox="0 0 20 20"
                  fill="none"
                >
                  <path d="M5 7.5L10 12.5L15 7.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </button>

              <button
                type="button"
                onClick={() => setOpenMenu(openMenu === "layanan" ? null : "layanan")}
                className={`inline-flex items-center gap-1.5 py-2 cursor-pointer transition ${
                  openMenu === "layanan" ? "text-[#E11D2E]" : "hover:text-[#E11D2E]"
                }`}
              >
                Tagihan &amp; Layanan
                <svg
                  className={`w-3.5 h-3.5 transition-transform ${openMenu === "layanan" ? "rotate-180 text-[#E11D2E]" : "text-slate-400"}`}
                  viewBox="0 0 20 20"
                  fill="none"
                >
                  <path d="M5 7.5L10 12.5L15 7.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </button>

              <Link href="/#cakupan" onClick={() => setOpenMenu(null)} className="hover:text-[#E11D2E] transition">
                Cek Cakupan
              </Link>

              <Link href="/bantuan" onClick={() => setOpenMenu(null)} className="hover:text-[#E11D2E] transition">
                Bantuan CS
              </Link>

              <Link href="/order?sku=HOME-50" onClick={() => setOpenMenu(null)} className="hover:text-[#E11D2E] transition">
                TShop
              </Link>
            </nav>
          </div>

          {/* Right: Search Pill + Red Outlined CS Headset Button */}
          <div className="flex items-center gap-2.5">
            <form onSubmit={handleSearchSubmit} className="hidden md:flex items-center relative">
              <svg
                className="w-4 h-4 text-slate-500 absolute left-3.5 pointer-events-none"
                viewBox="0 0 24 24"
                fill="none"
              >
                <circle cx="11" cy="11" r="7" stroke="currentColor" strokeWidth="2" />
                <path d="M20 20L16.5 16.5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
              </svg>
              <input
                type="text"
                value={localSearch}
                onChange={(e) => handleSearchInput(e.target.value)}
                placeholder="Cari Apa?"
                className="w-52 lg:w-64 rounded-full bg-[#F3F4F6] border border-slate-200/80 focus:border-[#E11D2E] focus:bg-white pl-10 pr-4 py-2 text-xs text-slate-800 placeholder:text-slate-500 outline-none transition"
              />
            </form>

            {/* Red-outlined CS Headset button (like screenshot) */}
            <div className="relative">
              <button
                type="button"
                onClick={() => setOpenMenu(openMenu === "cs" ? null : "cs")}
                aria-label="Layanan CS 24/7"
                className="inline-flex items-center gap-1.5 rounded-full border border-[#E11D2E] text-[#E11D2E] hover:bg-rose-50 px-3.5 py-2 text-xs font-bold cursor-pointer transition"
              >
                <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none">
                  <path d="M4 12a8 8 0 0116 0" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" />
                  <rect x="2.5" y="12" width="3.5" height="6" rx="1.5" stroke="currentColor" strokeWidth="1.8" />
                  <rect x="18" y="12" width="3.5" height="6" rx="1.5" stroke="currentColor" strokeWidth="1.8" />
                  <path d="M18 18c0 1.8-1.5 3-4 3h-2" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
                </svg>
                <svg className={`w-3 h-3 transition-transform ${openMenu === "cs" ? "rotate-180" : ""}`} viewBox="0 0 20 20" fill="none">
                  <path d="M5 7.5L10 12.5L15 7.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </button>

              {openMenu === "cs" && (
                <div className="absolute right-0 mt-2 w-64 rounded-2xl bg-white border border-slate-200 shadow-xl p-2 z-50">
                  <Link
                    href="/bantuan"
                    onClick={() => setOpenMenu(null)}
                    className="block rounded-xl px-3.5 py-2.5 hover:bg-rose-50 transition"
                  >
                    <div className="text-xs font-bold text-slate-900">Pusat Bantuan &amp; CS 24/7</div>
                    <div className="text-[11px] text-slate-500">Buat tiket keluhan tanpa antre</div>
                  </Link>
                  <Link
                    href="/portal"
                    onClick={() => setOpenMenu(null)}
                    className="block rounded-xl px-3.5 py-2.5 hover:bg-rose-50 transition"
                  >
                    <div className="text-xs font-bold text-slate-900">Lacak Tiket &amp; Teknisi</div>
                    <div className="text-[11px] text-slate-500">Pantau progres di MyTelcoNusa</div>
                  </Link>
                  <Link
                    href="/order?sku=HOME-50"
                    onClick={() => setOpenMenu(null)}
                    className="block rounded-xl px-3.5 py-2.5 hover:bg-rose-50 transition"
                  >
                    <div className="text-xs font-bold text-[#E11D2E]">Pesan Pasang Baru →</div>
                    <div className="text-[11px] text-slate-500">TelcoHome Fiber &amp; 5G+</div>
                  </Link>
                </div>
              )}
            </div>

            <button
              type="button"
              onClick={() => setMobileOpen(!mobileOpen)}
              className="lg:hidden p-2 rounded-xl border border-slate-200 text-slate-700 cursor-pointer"
              aria-label="Menu"
            >
              <svg className="w-5 h-5" viewBox="0 0 24 24" fill="none">
                <path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
              </svg>
            </button>
          </div>
        </div>
      </header>

      {/* FULL-WIDTH TELKOMSEL-STYLE MEGA MENU: PRODUK */}
      {openMenu === "produk" && (
        <div className="hidden lg:block absolute left-0 right-0 bg-white border-t border-slate-100 shadow-2xl">
          <div className="max-w-7xl mx-auto px-6 pt-7 pb-6">
            <div className="grid grid-cols-12 gap-8">
              <div className="col-span-3 border-r border-slate-200/80 pr-6 space-y-4">
                {PRODUK_COL_1.map((item) => (
                  <Link
                    key={item.title}
                    href={item.href}
                    onClick={() => {
                      if (item.line) onSelectBusinessLine?.(item.line);
                      setOpenMenu(null);
                    }}
                    className="block group"
                  >
                    <div className="text-[13.5px] font-bold text-slate-900 group-hover:text-[#E11D2E] transition">
                      {item.title}
                    </div>
                    <div className="text-xs text-slate-500 mt-0.5">{item.desc}</div>
                  </Link>
                ))}
              </div>

              <div className="col-span-3 border-r border-slate-200/80 pr-6 space-y-4">
                {PRODUK_COL_2.map((item) => (
                  <Link
                    key={item.title}
                    href={item.href}
                    onClick={() => setOpenMenu(null)}
                    className="block group"
                  >
                    <div className="text-[13.5px] font-bold text-slate-900 group-hover:text-[#E11D2E] transition">
                      {item.title}
                    </div>
                    <div className="text-xs text-slate-500 mt-0.5">{item.desc}</div>
                  </Link>
                ))}
              </div>

              <div className="col-span-6 pl-2">
                <div className="text-[13.5px] font-bold text-slate-900 mb-3">Untuk Pengguna Baru</div>
                <div className="rounded-2xl bg-gradient-to-br from-[#0F172A] via-[#88131D] to-[#E11D2E] p-6 text-white flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
                  <div className="space-y-1.5">
                    <span className="inline-block px-2.5 py-0.5 rounded-full bg-white/15 text-[10px] font-bold uppercase tracking-wider">
                      Favorit Keluarga · Bebas FUP
                    </span>
                    <div className="font-display text-lg font-extrabold">
                      TelcoHome Fiber 50 Mbps
                    </div>
                    <p className="text-xs text-rose-100 max-w-sm">
                      Gratis sewa modem ONT Wi-Fi 6, instalasi rapi oleh teknisi bersertifikat, dan pantau progres langsung di MyTelcoNusa.
                    </p>
                  </div>
                  <div className="flex flex-col gap-2 shrink-0">
                    <Link
                      href="/order?sku=HOME-50"
                      onClick={() => setOpenMenu(null)}
                      className="px-4 py-2.5 rounded-full bg-white text-[#BE123C] hover:bg-rose-50 text-xs font-extrabold text-center transition"
                    >
                      Pesan Rp400rb/bln →
                    </Link>
                    <Link
                      href="/register"
                      onClick={() => setOpenMenu(null)}
                      className="px-4 py-2 rounded-full border border-white/30 text-white hover:bg-white/10 text-xs font-semibold text-center transition"
                    >
                      Daftar Akun Baru
                    </Link>
                  </div>
                </div>
              </div>
            </div>

            {/* Bottom Strip inside Mega Menu (matching screenshot) */}
            <div className="mt-7 rounded-2xl bg-[#F4F5F7] px-5 py-3 flex items-center justify-between">
              <div className="text-xs text-slate-500">
                Punya kode referral marketing? Masukkan langsung saat checkout untuk prioritas jadwal pemasangan.
              </div>
              <div className="flex items-center gap-3 shrink-0">
                <span className="inline-flex items-center justify-center w-6 h-6 rounded-lg bg-[#E11D2E] text-white text-[11px] font-extrabold">
                  T
                </span>
                <span className="text-xs font-medium text-slate-700">
                  TelcoHome, Prabayar 5G+, Pascabayar
                </span>
                <Link
                  href="/order?sku=HOME-50"
                  onClick={() => setOpenMenu(null)}
                  className="px-5 py-2 rounded-full bg-[#E11D2E] hover:bg-[#BE123C] text-white text-xs font-bold shadow-sm transition"
                >
                  Berlangganan
                </Link>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* MEGA MENU: TAGIHAN & LAYANAN */}
      {openMenu === "layanan" && (
        <div className="hidden lg:block absolute left-0 right-0 bg-white border-t border-slate-100 shadow-2xl">
          <div className="max-w-7xl mx-auto px-6 py-7">
            <div className="grid grid-cols-4 gap-5">
              {TAGIHAN_MENU.map((item) => (
                <Link
                  key={item.title}
                  href={item.href}
                  onClick={() => setOpenMenu(null)}
                  className="rounded-2xl border border-slate-200/80 hover:border-[#E11D2E] hover:bg-rose-50/30 p-4 transition group"
                >
                  <div className="text-sm font-bold text-slate-900 group-hover:text-[#E11D2E]">{item.title}</div>
                  <div className="text-xs text-slate-500 mt-1">{item.desc}</div>
                </Link>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* MOBILE MENU */}
      {mobileOpen && (
        <div className="lg:hidden bg-white border-t border-slate-100 px-5 py-4 space-y-3 shadow-xl">
          <form onSubmit={handleSearchSubmit}>
            <input
              type="text"
              value={localSearch}
              onChange={(e) => handleSearchInput(e.target.value)}
              placeholder="Cari paket atau layanan..."
              className="w-full rounded-full bg-[#F3F4F6] border border-slate-200 px-4 py-2 text-xs"
            />
          </form>
          <div className="grid grid-cols-2 gap-2 text-xs font-semibold">
            <Link href="/order?sku=HOME-50" onClick={() => setMobileOpen(false)} className="p-3 rounded-xl bg-rose-50 text-[#BE123C]">
              TelcoHome Fiber
            </Link>
            <Link href="/portal" onClick={() => setMobileOpen(false)} className="p-3 rounded-xl bg-slate-100 text-slate-800">
              MyTelcoNusa
            </Link>
            <Link href="/#cakupan" onClick={() => setMobileOpen(false)} className="p-3 rounded-xl bg-slate-100 text-slate-800">
              Cek Cakupan
            </Link>
            <Link href="/bantuan" onClick={() => setMobileOpen(false)} className="p-3 rounded-xl bg-slate-100 text-slate-800">
              Bantuan CS 24/7
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}
