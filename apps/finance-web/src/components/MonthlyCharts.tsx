"use client";

import { useMemo, useState } from "react";
import { StatusPill } from "@/components/StatusPill";
import { formatIDR } from "@/lib/auth";

export interface MonthlySummaryItem {
  period_code: string;
  status: string;
  revenue_idr: number;
  expense_idr: number;
  net_profit_idr: number;
  invoice_count: number;
  invoiced_idr: number;
  journal_count: number;
}

export interface TrialBalanceAccount {
  account_code: string;
  account_name: string;
  account_type: string;
  debit: number;
  credit: number;
}

function formatShortIDR(v: number): string {
  const abs = Math.abs(v);
  const sign = v < 0 ? "-" : "";
  if (abs >= 1_000_000_000) return `${sign}Rp${(abs / 1_000_000_000).toFixed(1).replace(".0", "")} M`;
  if (abs >= 1_000_000) return `${sign}Rp${(abs / 1_000_000).toFixed(1).replace(".0", "")} jt`;
  if (abs >= 1_000) return `${sign}Rp${Math.round(abs / 1_000)} rb`;
  return formatIDR(v);
}

const EXPENSE_COLORS = ["#E11D2E", "#0284C7", "#F59E0B", "#7C3AED", "#10B981", "#64748B"];

export function MonthlyPerformanceCard({
  items,
  formatPeriodLabel,
  onSelectPeriod,
}: {
  items: MonthlySummaryItem[];
  formatPeriodLabel: (code: string) => string;
  onSelectPeriod: (periodCode: string) => void;
}) {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const activeIdx = useMemo(() => {
    if (!items.length) return -1;
    if (hoveredIdx !== null && hoveredIdx >= 0 && hoveredIdx < items.length) return hoveredIdx;
    return items.length - 1;
  }, [hoveredIdx, items.length]);

  const activeItem = activeIdx >= 0 ? items[activeIdx] : null;

  const chart = useMemo(() => {
    const W = 760;
    const H = 228;
    const padL = 62;
    const padR = 20;
    const padT = 18;
    const padB = 34;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const rawMax = Math.max(
      1_000_000,
      ...items.flatMap((m) => [m.revenue_idr, m.expense_idr, Math.max(0, m.net_profit_idr)])
    );
    // Round up nicely to 10M step when large
    const step = rawMax > 20_000_000 ? 10_000_000 : rawMax > 4_000_000 ? 2_000_000 : 1_000_000;
    const maxVal = Math.ceil(rawMax / step) * step;
    const yTicks = [0, 0.25, 0.5, 0.75, 1].map((r) => ({
      val: Math.round(maxVal * r),
      y: padT + plotH - r * plotH,
    }));
    const slotW = plotW / Math.max(1, items.length);
    const barW = Math.min(26, Math.max(12, Math.floor(slotW * 0.22)));
    const gap = Math.max(4, Math.floor(barW * 0.25));

    const pts = items.map((m, idx) => {
      const cx = padL + slotW * idx + slotW / 2;
      const revH = Math.max(m.revenue_idr > 0 ? 4 : 0, (m.revenue_idr / maxVal) * plotH);
      const expH = Math.max(m.expense_idr > 0 ? 4 : 0, (m.expense_idr / maxVal) * plotH);
      const netClamped = Math.max(0, Math.min(maxVal, m.net_profit_idr));
      const netY = padT + plotH - (netClamped / maxVal) * plotH;
      return {
        m,
        idx,
        cx,
        revX: cx - barW - gap / 2,
        expX: cx + gap / 2,
        revY: padT + plotH - revH,
        revH,
        expY: padT + plotH - expH,
        expH,
        netY,
      };
    });

    const netLine = pts.map((p) => `${p.cx.toFixed(1)},${p.netY.toFixed(1)}`).join(" ");
    return { W, H, padL, padR, padT, padB, plotH, slotW, barW, yTicks, pts, netLine };
  }, [items]);

  if (!items.length) return null;

  const activeMargin =
    activeItem && activeItem.revenue_idr > 0
      ? Math.round((activeItem.net_profit_idr / activeItem.revenue_idr) * 100)
      : 0;

  return (
    <div className="rounded-2xl border border-[#E6E9F0] bg-white shadow-[0_1px_2px_rgba(16,24,40,0.04)] xl:col-span-12 overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E6E9F0] px-5 py-4">
        <div>
          <h2 className="font-display text-sm font-bold text-slate-900">Performa Bulanan (Monthly Summary)</h2>
          <p className="text-xs text-[#8790A2]">
            Perbandingan Revenue, Expense &amp; Net Profit tiap periode · arahkan kursor atau klik untuk buka jurnal bulan
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-4 text-[11px] font-semibold text-[#5B6476]">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-emerald-500" /> Revenue
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-[#E11D2E]" /> Expense &amp; HPP
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-4 rounded-full bg-indigo-600" /> Net Profit
          </span>
        </div>
      </div>

      {/* Interactive SVG Grouped Bar + Net Profit Line Chart */}
      <div className="border-b border-[#E6E9F0] bg-[#F7F8FB]/60 px-5 pt-4 pb-3 space-y-3">
        {activeItem && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#E6E9F0] bg-white px-4 py-2.5 text-xs">
            <div className="flex items-center gap-2">
              <span className="font-mono-num font-bold text-slate-900">
                {formatPeriodLabel(activeItem.period_code)}
              </span>
              <span className="font-mono-num text-[11px] text-[#8790A2]">({activeItem.period_code})</span>
              <StatusPill status={activeItem.status} />
            </div>
            <div className="flex flex-wrap items-center gap-4 font-mono-num">
              <span className="text-emerald-700 font-semibold">
                Rev: {formatIDR(activeItem.revenue_idr)}
              </span>
              <span className="text-rose-600 font-semibold">
                Exp: {formatIDR(activeItem.expense_idr)}
              </span>
              <span className="font-bold text-indigo-700">
                Net: {formatIDR(activeItem.net_profit_idr)} ({activeMargin}%)
              </span>
              <span className="text-[#5B6476]">
                {activeItem.invoice_count} inv · {activeItem.journal_count} JE
              </span>
            </div>
          </div>
        )}

        <div className="w-full overflow-x-auto">
          <svg
            viewBox={`0 0 ${chart.W} ${chart.H}`}
            className="h-[220px] w-full min-w-[540px] select-none"
            role="img"
            aria-label="Grafik Revenue, Expense, dan Net Profit Bulanan"
          >
            {/* Horizontal grid lines + Y-axis labels */}
            {chart.yTicks.map((t) => (
              <g key={t.val}>
                <line
                  x1={chart.padL}
                  y1={t.y}
                  x2={chart.W - chart.padR}
                  y2={t.y}
                  stroke={t.val === 0 ? "#CBD5E1" : "#E6E9F0"}
                  strokeDasharray={t.val === 0 ? undefined : "3 3"}
                  strokeWidth={1}
                />
                <text
                  x={chart.padL - 8}
                  y={t.y + 4}
                  textAnchor="end"
                  className="fill-[#8790A2] text-[10.5px] font-mono-num"
                >
                  {formatShortIDR(t.val)}
                </text>
              </g>
            ))}

            {/* Hover highlight columns & bars */}
            {chart.pts.map((p) => {
              const isHover = activeIdx === p.idx;
              return (
                <g
                  key={p.m.period_code}
                  className="cursor-pointer"
                  onMouseEnter={() => setHoveredIdx(p.idx)}
                  onClick={() => onSelectPeriod(p.m.period_code)}
                >
                  <rect
                    x={p.cx - chart.slotW / 2 + 4}
                    y={chart.padT - 4}
                    width={Math.max(20, chart.slotW - 8)}
                    height={chart.plotH + 8}
                    rx={8}
                    fill={isHover ? "#FFFFFF" : "transparent"}
                    stroke={isHover ? "#E6E9F0" : "transparent"}
                  />
                  {/* Revenue bar */}
                  <rect
                    x={p.revX}
                    y={p.revY}
                    width={chart.barW}
                    height={p.revH}
                    rx={4}
                    fill="#10B981"
                    opacity={isHover ? 1 : 0.88}
                  />
                  {/* Expense bar */}
                  <rect
                    x={p.expX}
                    y={p.expY}
                    width={chart.barW}
                    height={p.expH}
                    rx={4}
                    fill="#E11D2E"
                    opacity={isHover ? 1 : 0.86}
                  />
                  {/* X-axis label */}
                  <text
                    x={p.cx}
                    y={chart.H - 10}
                    textAnchor="middle"
                    className={`text-[11px] font-mono-num ${
                      isHover ? "fill-slate-900 font-bold" : "fill-[#5B6476] font-medium"
                    }`}
                  >
                    {formatPeriodLabel(p.m.period_code)}
                  </text>
                </g>
              );
            })}

            {/* Net profit trend polyline & points */}
            {chart.pts.length > 1 && (
              <polyline
                points={chart.netLine}
                fill="none"
                stroke="#4F46E5"
                strokeWidth={2.2}
                strokeDasharray="5 3"
                className="pointer-events-none"
              />
            )}
            {chart.pts.map((p) => (
              <circle
                key={`net-${p.m.period_code}`}
                cx={p.cx}
                cy={p.netY}
                r={activeIdx === p.idx ? 5 : 3.5}
                fill="#FFFFFF"
                stroke="#4F46E5"
                strokeWidth={2.2}
                className="pointer-events-none"
              />
            ))}
          </svg>
        </div>
      </div>

      {/* Clickable Monthly Breakdown Table */}
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead className="bg-[#F7F8FB] text-[#5B6476]">
            <tr className="border-b border-[#E6E9F0]">
              <th className="px-4 py-2.5 text-left font-semibold">Periode</th>
              <th className="px-4 py-2.5 text-left font-semibold">Status</th>
              <th className="px-4 py-2.5 text-right font-semibold">Invoice</th>
              <th className="px-4 py-2.5 text-right font-semibold">Revenue</th>
              <th className="px-4 py-2.5 text-right font-semibold">Expense &amp; HPP</th>
              <th className="px-4 py-2.5 text-right font-semibold">Laba Bersih</th>
              <th className="px-4 py-2.5 text-right font-semibold">Jurnal</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E6E9F0]">
            {items.map((m, idx) => (
              <tr
                key={m.period_code}
                onMouseEnter={() => setHoveredIdx(idx)}
                onClick={() => onSelectPeriod(m.period_code)}
                className={`transition cursor-pointer ${
                  activeIdx === idx ? "bg-[#F7F8FB]" : "hover:bg-[#F7F8FB]"
                }`}
              >
                <td className="px-4 py-2.5 font-mono-num font-bold text-slate-900">
                  {formatPeriodLabel(m.period_code)}
                  <span className="ml-1.5 text-[11px] font-normal text-[#8790A2]">({m.period_code})</span>
                </td>
                <td className="px-4 py-2.5">
                  <StatusPill status={m.status} />
                </td>
                <td className="px-4 py-2.5 text-right font-mono-num text-slate-700">{m.invoice_count}</td>
                <td className="px-4 py-2.5 text-right font-mono-num font-semibold text-emerald-700">
                  {formatIDR(m.revenue_idr)}
                </td>
                <td className="px-4 py-2.5 text-right font-mono-num font-semibold text-rose-600">
                  {formatIDR(m.expense_idr)}
                </td>
                <td
                  className={`px-4 py-2.5 text-right font-mono-num font-bold ${
                    m.net_profit_idr >= 0 ? "text-slate-900" : "text-rose-600"
                  }`}
                >
                  {formatIDR(m.net_profit_idr)}
                </td>
                <td className="px-4 py-2.5 text-right font-mono-num text-slate-600">{m.journal_count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function ExpenseCompositionCard({ accounts }: { accounts: TrialBalanceAccount[] }) {
  const [hoveredCode, setHoveredCode] = useState<string | null>(null);

  const slices = useMemo(() => {
    const raw = accounts
      .filter((a) => a.account_type === "EXPENSE" || a.account_type === "COGS")
      .map((a) => ({
        code: a.account_code,
        name: a.account_name,
        amount: Math.max(0, Number(a.debit || 0) - Number(a.credit || 0)),
      }))
      .filter((s) => s.amount > 0)
      .sort((a, b) => b.amount - a.amount);

    const total = raw.reduce((sum, s) => sum + s.amount, 0);
    const radius = 52;
    const circ = 2 * Math.PI * radius;
    let offset = 0;
    const mapped = raw.map((s, idx) => {
      const ratio = total > 0 ? s.amount / total : 0;
      const seg = ratio * circ;
      const item = {
        ...s,
        color: EXPENSE_COLORS[idx % EXPENSE_COLORS.length],
        pct: Math.round(ratio * 100),
        dasharray: `${seg} ${Math.max(0, circ - seg)}`,
        dashoffset: -offset,
      };
      offset += seg;
      return item;
    });
    return { total, radius, mapped };
  }, [accounts]);

  const activeSlice = slices.mapped.find((s) => s.code === hoveredCode) || null;

  return (
    <div className="rounded-2xl border border-[#E6E9F0] bg-white p-6 shadow-[0_1px_2px_rgba(16,24,40,0.04)] space-y-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h2 className="font-display text-sm font-bold text-slate-900">Komposisi Beban &amp; HPP</h2>
          <p className="text-xs text-[#8790A2]">Proporsi per akun biaya operasional</p>
        </div>
        <span className="rounded-full bg-[#F7F8FB] px-2.5 py-0.5 font-mono-num text-[11px] font-semibold text-[#5B6476]">
          {slices.mapped.length} Akun
        </span>
      </div>

      {slices.total === 0 ? (
        <div className="rounded-xl bg-[#F7F8FB] py-8 text-center text-xs text-[#8790A2]">
          Belum ada beban yang tercatat.
        </div>
      ) : (
        <div className="flex flex-col items-center gap-4 sm:flex-row">
          <div className="relative h-36 w-36 shrink-0">
            <svg viewBox="0 0 132 132" className="h-full w-full -rotate-90" role="img" aria-label="Donut komposisi beban">
              <circle cx="66" cy="66" r={slices.radius} fill="none" stroke="#F1F5F9" strokeWidth="18" />
              {slices.mapped.map((s) => (
                <circle
                  key={s.code}
                  cx="66"
                  cy="66"
                  r={slices.radius}
                  fill="none"
                  stroke={s.color}
                  strokeWidth={hoveredCode === s.code ? 21 : 18}
                  strokeDasharray={s.dasharray}
                  strokeDashoffset={s.dashoffset}
                  className="transition-all cursor-pointer"
                  onMouseEnter={() => setHoveredCode(s.code)}
                  onMouseLeave={() => setHoveredCode(null)}
                />
              ))}
            </svg>
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center px-3">
              <span className="text-[10px] font-semibold text-[#8790A2]">
                {activeSlice ? `${activeSlice.pct}%` : "Total"}
              </span>
              <span className="font-mono-num text-xs font-extrabold text-slate-900">
                {formatShortIDR(activeSlice ? activeSlice.amount : slices.total)}
              </span>
            </div>
          </div>

          <div className="w-full min-w-0 flex-1 space-y-2">
            {slices.mapped.map((s) => (
              <div
                key={s.code}
                onMouseEnter={() => setHoveredCode(s.code)}
                onMouseLeave={() => setHoveredCode(null)}
                className={`flex items-center justify-between gap-2 rounded-lg px-2 py-1 text-xs transition ${
                  hoveredCode === s.code ? "bg-[#F7F8FB]" : ""
                }`}
              >
                <div className="flex min-w-0 items-center gap-2">
                  <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: s.color }} />
                  <span className="truncate font-medium text-slate-700">
                    {s.code} {s.name}
                  </span>
                </div>
                <span className="shrink-0 font-mono-num font-bold text-slate-900">
                  {s.pct}%
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
