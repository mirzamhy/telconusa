"use client";

import { useMemo, useState } from "react";
import { IconCheck, IconDownload, IconPrinter, IconSearch } from "@/components/Icons";
import type { TrialBalanceAccount } from "@/components/MonthlyCharts";
import { StatusPill } from "@/components/StatusPill";
import { formatIDR } from "@/lib/auth";

type ReportSubTab = "tb" | "bs" | "pnl";

export function FinancialStatements({
  accounts,
  totalDebit,
  totalCredit,
  revenue,
  expense,
  netProfit,
  tbSearch,
  setTbSearch,
  tbFilter,
  setTbFilter,
  onExportCsv,
}: {
  accounts: TrialBalanceAccount[];
  totalDebit: number;
  totalCredit: number;
  revenue: number;
  expense: number;
  netProfit: number;
  tbSearch: string;
  setTbSearch: (v: string) => void;
  tbFilter: string;
  setTbFilter: (v: string) => void;
  onExportCsv: () => void;
}) {
  const [subTab, setSubTab] = useState<ReportSubTab>("tb");

  const filteredTb = useMemo(() => {
    const q = tbSearch.trim().toLowerCase();
    return accounts.filter((a) => {
      if (tbFilter !== "ALL" && a.account_type !== tbFilter) return false;
      if (!q) return true;
      return (
        String(a.account_code).toLowerCase().includes(q) ||
        String(a.account_name).toLowerCase().includes(q)
      );
    });
  }, [accounts, tbFilter, tbSearch]);

  const balanceSheet = useMemo(() => {
    const assets = accounts
      .filter((a) => a.account_type === "ASSET" || a.account_type === "CONTRA_ASSET")
      .map((a) => ({
        code: a.account_code,
        name: a.account_name,
        isContra: a.account_type === "CONTRA_ASSET",
        amount:
          a.account_type === "CONTRA_ASSET"
            ? -(Number(a.credit || 0) - Number(a.debit || 0))
            : Number(a.debit || 0) - Number(a.credit || 0),
      }))
      .filter((r) => r.amount !== 0);

    const liabilities = accounts
      .filter((a) => a.account_type === "LIABILITY")
      .map((a) => ({
        code: a.account_code,
        name: a.account_name,
        amount: Number(a.credit || 0) - Number(a.debit || 0),
      }))
      .filter((r) => r.amount !== 0);

    const equities = accounts
      .filter((a) => a.account_type === "EQUITY")
      .map((a) => ({
        code: a.account_code,
        name: a.account_name,
        amount: Number(a.credit || 0) - Number(a.debit || 0),
      }))
      .filter((r) => r.amount !== 0);

    const totalAssets = assets.reduce((s, r) => s + r.amount, 0);
    const totalLiabilities = liabilities.reduce((s, r) => s + r.amount, 0);
    const totalEquityBase = equities.reduce((s, r) => s + r.amount, 0);
    const totalEquity = totalEquityBase + netProfit;
    const totalLiabAndEquity = totalLiabilities + totalEquity;
    const diff = totalAssets - totalLiabAndEquity;

    return {
      assets,
      liabilities,
      equities,
      totalAssets,
      totalLiabilities,
      totalEquity,
      totalLiabAndEquity,
      diff,
    };
  }, [accounts, netProfit]);

  const pnlRows = useMemo(() => {
    const revItems = accounts
      .filter((a) => a.account_type === "REVENUE")
      .map((a) => ({
        code: a.account_code,
        name: a.account_name,
        amount: Number(a.credit || 0) - Number(a.debit || 0),
      }))
      .filter((r) => r.amount !== 0);

    const expItems = accounts
      .filter((a) => a.account_type === "COGS" || a.account_type === "EXPENSE")
      .map((a) => ({
        code: a.account_code,
        name: a.account_name,
        type: a.account_type,
        amount: Number(a.debit || 0) - Number(a.credit || 0),
      }))
      .filter((r) => r.amount !== 0);

    return { revItems, expItems };
  }, [accounts]);

  return (
    <div className="rounded-2xl border border-[#E6E9F0] bg-white shadow-[0_1px_2px_rgba(16,24,40,0.04)] overflow-hidden">
      {/* Header + Sub-tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E6E9F0] px-5 py-4">
        <div className="flex flex-wrap items-center gap-3">
          <div>
            <h2 className="font-display text-sm font-bold text-slate-900">Laporan Keuangan (SAK)</h2>
            <p className="mt-0.5 font-mono-num text-xs text-emerald-700 font-semibold">
              {subTab === "tb" && `Total Debit = Kredit = ${formatIDR(totalDebit)}`}
              {subTab === "bs" &&
                `Total Aset ${formatIDR(balanceSheet.totalAssets)} · Selisih ${formatIDR(balanceSheet.diff)}`}
              {subTab === "pnl" &&
                `Revenue ${formatIDR(revenue)} − Expense ${formatIDR(expense)} = ${formatIDR(netProfit)}`}
            </p>
          </div>
          <div className="no-print inline-flex rounded-xl border border-[#E6E9F0] bg-[#F7F8FB] p-0.5 text-xs font-semibold">
            {[
              { id: "tb" as ReportSubTab, label: "Trial Balance" },
              { id: "bs" as ReportSubTab, label: "Neraca (Balance Sheet)" },
              { id: "pnl" as ReportSubTab, label: "Rincian Laba Rugi" },
            ].map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setSubTab(t.id)}
                className={`rounded-lg px-3 py-1.5 transition cursor-pointer ${
                  subTab === t.id ? "bg-white text-slate-900 shadow-xs" : "text-[#5B6476] hover:text-slate-900"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
        </div>

        <div className="no-print flex flex-wrap items-center gap-2">
          {subTab === "tb" && (
            <>
              <div className="relative">
                <IconSearch className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                <input
                  value={tbSearch}
                  onChange={(e) => setTbSearch(e.target.value)}
                  placeholder="Cari kode atau nama akun..."
                  className="h-9 w-44 rounded-xl border border-[#E6E9F0] bg-[#F7F8FB] pl-8 pr-3 text-xs outline-none transition focus:border-[#E11D2E] focus:bg-white"
                />
              </div>
              <select
                value={tbFilter}
                onChange={(e) => setTbFilter(e.target.value)}
                className="h-9 rounded-xl border border-[#E6E9F0] bg-white px-3 text-xs font-semibold text-slate-700 outline-none focus:border-[#E11D2E]"
              >
                <option value="ALL">Semua Tipe</option>
                <option value="ASSET">Asset</option>
                <option value="CONTRA_ASSET">Contra Asset</option>
                <option value="LIABILITY">Liability</option>
                <option value="EQUITY">Equity</option>
                <option value="REVENUE">Revenue</option>
                <option value="COGS">COGS</option>
                <option value="EXPENSE">Expense</option>
              </select>
              <button
                type="button"
                onClick={onExportCsv}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-[#E6E9F0] bg-white px-3 text-xs font-semibold text-slate-700 transition hover:bg-[#F7F8FB] cursor-pointer"
              >
                <IconDownload className="h-3.5 w-3.5" />
                Export CSV
              </button>
            </>
          )}
          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-[#E6E9F0] bg-white px-3 text-xs font-semibold text-slate-700 transition hover:bg-[#F7F8FB] cursor-pointer"
          >
            <IconPrinter className="h-3.5 w-3.5" />
            Print / PDF
          </button>
        </div>
      </div>

      {/* SUBTAB 1: TRIAL BALANCE */}
      {subTab === "tb" && (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-[#F7F8FB] text-[#5B6476]">
              <tr className="border-b border-[#E6E9F0]">
                <th className="px-4 py-3 text-left font-semibold">Kode</th>
                <th className="px-4 py-3 text-left font-semibold">Nama Akun</th>
                <th className="px-4 py-3 text-left font-semibold">Tipe</th>
                <th className="px-4 py-3 text-right font-semibold">Debit</th>
                <th className="px-4 py-3 text-right font-semibold">Kredit</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E6E9F0]">
              {filteredTb.map((a) => (
                <tr key={a.account_code} className="transition hover:bg-[#F7F8FB]">
                  <td className="px-4 py-3 font-mono-num font-bold text-slate-900">{a.account_code}</td>
                  <td className="px-4 py-3 font-medium text-slate-800">{a.account_name}</td>
                  <td className="px-4 py-3">
                    <StatusPill status={a.account_type} />
                  </td>
                  <td className="px-4 py-3 text-right font-mono-num text-slate-800">
                    {a.debit ? formatIDR(a.debit) : <span className="text-slate-300">—</span>}
                  </td>
                  <td className="px-4 py-3 text-right font-mono-num text-slate-800">
                    {a.credit ? formatIDR(a.credit) : <span className="text-slate-300">—</span>}
                  </td>
                </tr>
              ))}
              {filteredTb.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-8 text-center text-[#8790A2]">
                    Tidak ada akun yang cocok.
                  </td>
                </tr>
              )}
            </tbody>
            <tfoot className="bg-[#0F172A] font-mono-num font-bold text-white">
              <tr>
                <td colSpan={3} className="px-4 py-3.5 text-right text-[11px] uppercase tracking-wider text-slate-300">
                  Total Trial Balance
                </td>
                <td className="px-4 py-3.5 text-right">{formatIDR(totalDebit)}</td>
                <td className="px-4 py-3.5 text-right">{formatIDR(totalCredit)}</td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}

      {/* SUBTAB 2: NERACA (BALANCE SHEET) */}
      {subTab === "bs" && (
        <div className="p-5 space-y-5">
          <div
            className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border px-4 py-2.5 text-xs font-semibold ${
              balanceSheet.diff === 0
                ? "border-emerald-200 bg-emerald-50/70 text-emerald-800"
                : "border-rose-200 bg-rose-50 text-rose-800"
            }`}
          >
            <span className="inline-flex items-center gap-2">
              <IconCheck className="h-4 w-4" />
              Persamaan Akuntansi: Aset = Liabilitas + Ekuitas
            </span>
            <span className="font-mono-num">
              {balanceSheet.diff === 0 ? "Seimbang · Selisih Rp0" : `Selisih ${formatIDR(balanceSheet.diff)}`}
            </span>
          </div>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            {/* ASET */}
            <div className="rounded-xl border border-[#E6E9F0] overflow-hidden">
              <div className="border-b border-[#E6E9F0] bg-[#F7F8FB] px-4 py-2.5 text-xs font-bold text-slate-800">
                ASET (Assets)
              </div>
              <div className="divide-y divide-[#E6E9F0]">
                {balanceSheet.assets.map((r) => (
                  <div key={r.code} className="flex items-center justify-between px-4 py-2.5 text-xs">
                    <span className="text-slate-700">
                      <span className="font-mono-num font-bold text-slate-900">{r.code}</span> {r.name}
                    </span>
                    <span
                      className={`font-mono-num font-semibold ${
                        r.amount < 0 ? "text-rose-600" : "text-slate-900"
                      }`}
                    >
                      {formatIDR(r.amount)}
                    </span>
                  </div>
                ))}
              </div>
              <div className="flex items-center justify-between border-t border-slate-200 bg-[#0F172A] px-4 py-3 text-xs font-bold text-white">
                <span>Total Aset</span>
                <span className="font-mono-num">{formatIDR(balanceSheet.totalAssets)}</span>
              </div>
            </div>

            {/* LIABILITAS & EKUITAS */}
            <div className="rounded-xl border border-[#E6E9F0] overflow-hidden flex flex-col justify-between">
              <div>
                <div className="border-b border-[#E6E9F0] bg-[#F7F8FB] px-4 py-2.5 text-xs font-bold text-slate-800">
                  LIABILITAS (Liabilities)
                </div>
                <div className="divide-y divide-[#E6E9F0]">
                  {balanceSheet.liabilities.map((r) => (
                    <div key={r.code} className="flex items-center justify-between px-4 py-2.5 text-xs">
                      <span className="text-slate-700">
                        <span className="font-mono-num font-bold text-slate-900">{r.code}</span> {r.name}
                      </span>
                      <span className="font-mono-num font-semibold text-slate-900">{formatIDR(r.amount)}</span>
                    </div>
                  ))}
                  {balanceSheet.liabilities.length === 0 && (
                    <div className="px-4 py-3 text-xs text-[#8790A2]">Tidak ada liabilitas terbuka.</div>
                  )}
                  <div className="flex items-center justify-between bg-[#F7F8FB] px-4 py-2 text-xs font-bold text-slate-800">
                    <span>Subtotal Liabilitas</span>
                    <span className="font-mono-num">{formatIDR(balanceSheet.totalLiabilities)}</span>
                  </div>
                </div>

                <div className="border-y border-[#E6E9F0] bg-[#F7F8FB] px-4 py-2.5 text-xs font-bold text-slate-800">
                  EKUITAS (Equity)
                </div>
                <div className="divide-y divide-[#E6E9F0]">
                  {balanceSheet.equities.map((r) => (
                    <div key={r.code} className="flex items-center justify-between px-4 py-2.5 text-xs">
                      <span className="text-slate-700">
                        <span className="font-mono-num font-bold text-slate-900">{r.code}</span> {r.name}
                      </span>
                      <span className="font-mono-num font-semibold text-slate-900">{formatIDR(r.amount)}</span>
                    </div>
                  ))}
                  <div className="flex items-center justify-between px-4 py-2.5 text-xs">
                    <span className="text-slate-700 font-medium">Laba Bersih Tahun Berjalan</span>
                    <span className="font-mono-num font-semibold text-emerald-700">{formatIDR(netProfit)}</span>
                  </div>
                  <div className="flex items-center justify-between bg-[#F7F8FB] px-4 py-2 text-xs font-bold text-slate-800">
                    <span>Subtotal Ekuitas</span>
                    <span className="font-mono-num">{formatIDR(balanceSheet.totalEquity)}</span>
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between border-t border-slate-200 bg-[#0F172A] px-4 py-3 text-xs font-bold text-white">
                <span>Total Liabilitas &amp; Ekuitas</span>
                <span className="font-mono-num">{formatIDR(balanceSheet.totalLiabAndEquity)}</span>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* SUBTAB 3: RINCIAN LABA RUGI */}
      {subTab === "pnl" && (
        <div className="p-5 space-y-5 text-xs">
          <div className="space-y-2.5">
            <div className="font-bold uppercase tracking-wider text-[11px] text-emerald-700">Pendapatan Usaha</div>
            <div className="divide-y divide-[#E6E9F0] rounded-xl border border-[#E6E9F0]">
              {pnlRows.revItems.map((r) => {
                const pct = revenue > 0 ? Math.round((r.amount / revenue) * 100) : 0;
                return (
                  <div key={r.code} className="px-4 py-3 space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-slate-800">
                        <span className="font-mono-num font-bold text-slate-900">{r.code}</span> {r.name}
                      </span>
                      <span className="font-mono-num font-bold text-emerald-700">
                        {formatIDR(r.amount)} <span className="text-[11px] font-normal text-[#8790A2]">({pct}%)</span>
                      </span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                      <div className="h-full rounded-full bg-emerald-500" style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                );
              })}
              <div className="flex items-center justify-between bg-emerald-50/70 px-4 py-2.5 font-bold text-emerald-900">
                <span>Total Pendapatan</span>
                <span className="font-mono-num">{formatIDR(revenue)}</span>
              </div>
            </div>
          </div>

          <div className="space-y-2.5">
            <div className="font-bold uppercase tracking-wider text-[11px] text-rose-700">Beban Operasional &amp; HPP</div>
            <div className="divide-y divide-[#E6E9F0] rounded-xl border border-[#E6E9F0]">
              {pnlRows.expItems.map((r) => {
                const pct = expense > 0 ? Math.round((r.amount / expense) * 100) : 0;
                return (
                  <div key={r.code} className="px-4 py-3 space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-slate-800">
                        <span className="font-mono-num font-bold text-slate-900">{r.code}</span> {r.name}
                      </span>
                      <span className="font-mono-num font-bold text-rose-600">
                        -{formatIDR(r.amount)} <span className="text-[11px] font-normal text-[#8790A2]">({pct}%)</span>
                      </span>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                      <div className="h-full rounded-full bg-[#E11D2E]" style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                );
              })}
              <div className="flex items-center justify-between bg-rose-50/70 px-4 py-2.5 font-bold text-rose-900">
                <span>Total Beban &amp; HPP</span>
                <span className="font-mono-num">-{formatIDR(expense)}</span>
              </div>
            </div>
          </div>

          <div className="flex items-center justify-between rounded-xl bg-[#0F172A] px-5 py-3.5 text-sm font-extrabold text-white">
            <span>Laba Bersih Tahun Berjalan</span>
            <span className="font-mono-num">
              {formatIDR(netProfit)}{" "}
              <span className="text-xs font-semibold text-emerald-300">
                ({revenue > 0 ? `${Math.round((netProfit / revenue) * 100)}%` : "0%"} margin)
              </span>
            </span>
          </div>
        </div>
      )}
    </div>
  );
}
