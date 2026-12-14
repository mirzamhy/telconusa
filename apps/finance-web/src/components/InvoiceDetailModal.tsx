"use client";

import { useEffect } from "react";
import { IconCopy, IconPrinter, IconX } from "@/components/Icons";
import { StatusPill } from "@/components/StatusPill";
import { formatIDR } from "@/lib/auth";

export function InvoiceDetailModal({
  invoice,
  canManageAr,
  busyKey,
  onClose,
  onCopyVa,
  onSendInvoice,
  onConfirmPayment,
}: {
  invoice: any;
  canManageAr: boolean;
  busyKey: string | null;
  onClose: () => void;
  onCopyVa: (va: string) => void;
  onSendInvoice: (invoiceNo: string) => void;
  onConfirmPayment: (invoice: any) => void;
}) {
  useEffect(() => {
    const cleanup = () => document.body.classList.remove("print-invoice");
    window.addEventListener("afterprint", cleanup);
    return () => {
      window.removeEventListener("afterprint", cleanup);
      cleanup();
    };
  }, []);

  if (!invoice) return null;

  const total = Number(invoice.total || 0);
  const paid = Number(invoice.paid_amount || 0);
  const remaining = Math.max(0, total - paid);
  const pct = total > 0 ? Math.min(100, Math.round((paid / total) * 100)) : 0;

  function printInvoice() {
    document.body.classList.add("print-invoice");
    window.print();
  }

  return (
    <div className="invoice-print-backdrop fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 p-4 backdrop-blur-[2px]">
      <div className="invoice-print-sheet animate-fade-in w-full max-w-2xl overflow-hidden rounded-2xl border border-[#E6E9F0] bg-white shadow-2xl">
        {/* Top Letterhead */}
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[#E6E9F0] bg-[#F7F8FB] px-6 py-5">
          <div className="space-y-1.5">
            <img src="/brand/logos/telconusa-orbit-light.svg" alt="TelcoNusa" className="h-7 w-auto" />
            <div className="text-xs text-[#5B6476]">PT TelkoNusa Digital · Divisi Keuangan &amp; AR</div>
          </div>
          <div className="flex items-start gap-3">
            <div className="text-right">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[#8790A2]">Invoice Resmi</div>
              <div className="font-mono-num text-base font-extrabold text-slate-900">{invoice.invoice_no}</div>
              <div className="mt-1">
                <StatusPill status={invoice.status} />
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              className="no-print grid h-8 w-8 place-items-center rounded-lg border border-[#E6E9F0] bg-white text-slate-500 hover:text-slate-900 cursor-pointer"
              aria-label="Tutup detail invoice"
            >
              <IconX />
            </button>
          </div>
        </div>

        {/* Body */}
        <div className="space-y-5 p-6 text-xs">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="rounded-xl border border-[#E6E9F0] bg-[#F7F8FB] p-4 space-y-1">
              <div className="text-[11px] font-semibold text-[#8790A2]">Ditagihkan Kepada</div>
              <div className="text-sm font-bold text-slate-900">{invoice.customer_name}</div>
              <div className="font-mono-num text-[#5B6476]">
                {invoice.customer_code} · Lini {invoice.business_line}
              </div>
              {invoice.referral_code && (
                <div className="pt-1 font-mono-num text-[11px] text-emerald-700">
                  Referral: {invoice.referral_code}
                </div>
              )}
            </div>

            <div className="rounded-xl border border-[#E6E9F0] bg-[#F7F8FB] p-4 space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold text-[#8790A2]">Order / Periode</span>
                <span className="font-mono-num font-bold text-slate-800">
                  {invoice.order_no} · {invoice.billing_period}
                </span>
              </div>
              <div className="pt-1">
                <div className="text-[11px] font-semibold text-[#8790A2]">Virtual Account Pembayaran</div>
                <div className="mt-1 flex items-center justify-between gap-2 rounded-lg border border-[#D5DBE6] bg-white px-3 py-1.5">
                  <span className="font-mono-num text-sm font-bold text-slate-900">{invoice.virtual_account}</span>
                  <button
                    type="button"
                    onClick={() => onCopyVa(invoice.virtual_account)}
                    className="no-print inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-1 text-[11px] font-semibold text-slate-700 hover:bg-slate-200 cursor-pointer"
                  >
                    <IconCopy /> Copy
                  </button>
                </div>
              </div>
            </div>
          </div>

          {/* Breakdown Table */}
          <div className="overflow-hidden rounded-xl border border-[#E6E9F0]">
            <table className="w-full text-xs">
              <thead className="bg-[#F7F8FB] text-[#5B6476]">
                <tr className="border-b border-[#E6E9F0]">
                  <th className="px-4 py-2.5 text-left font-semibold">Komponen Tagihan</th>
                  <th className="px-4 py-2.5 text-right font-semibold">Nominal</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E6E9F0]">
                <tr>
                  <td className="px-4 py-2.5 text-slate-700">Dasar Pengenaan Pajak (DPP / Subtotal)</td>
                  <td className="px-4 py-2.5 text-right font-mono-num font-semibold text-slate-900">
                    {formatIDR(invoice.subtotal)}
                  </td>
                </tr>
                <tr>
                  <td className="px-4 py-2.5 text-slate-700">PPN Keluaran (11%)</td>
                  <td className="px-4 py-2.5 text-right font-mono-num text-slate-700">
                    {formatIDR(invoice.tax_amount)}
                  </td>
                </tr>
                <tr className="bg-[#F7F8FB] font-bold text-slate-900">
                  <td className="px-4 py-2.5">Total Tagihan</td>
                  <td className="px-4 py-2.5 text-right font-mono-num">{formatIDR(total)}</td>
                </tr>
                <tr>
                  <td className="px-4 py-2.5 text-emerald-700 font-medium">Sudah Dibayar</td>
                  <td className="px-4 py-2.5 text-right font-mono-num font-bold text-emerald-700">
                    {formatIDR(paid)}
                  </td>
                </tr>
                <tr>
                  <td className="px-4 py-2.5 text-slate-900 font-bold">Sisa Tagihan</td>
                  <td
                    className={`px-4 py-2.5 text-right font-mono-num font-extrabold ${
                      remaining > 0 ? "text-[#E11D2E]" : "text-emerald-700"
                    }`}
                  >
                    {formatIDR(remaining)}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          {/* Payment Progress */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-[11px] font-semibold text-[#5B6476]">
              <span>Progres Pelunasan</span>
              <span className="font-mono-num">{pct}%</span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                className={`h-full rounded-full transition-all ${pct >= 100 ? "bg-emerald-500" : "bg-[#E11D2E]"}`}
                style={{ width: `${pct}%` }}
              />
            </div>
          </div>
        </div>

        {/* Actions */}
        <div className="no-print flex flex-wrap items-center justify-between gap-2 border-t border-[#E6E9F0] bg-[#F7F8FB] px-6 py-4">
          <button
            type="button"
            onClick={printInvoice}
            className="inline-flex items-center gap-2 rounded-xl border border-[#D5DBE6] bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 cursor-pointer"
          >
            <IconPrinter /> Print / Save PDF
          </button>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-[#E6E9F0] bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 cursor-pointer"
            >
              Tutup
            </button>
            {canManageAr && invoice.status === "DRAFT" && (
              <button
                type="button"
                disabled={busyKey === `send-${invoice.invoice_no}`}
                onClick={() => {
                  onClose();
                  onSendInvoice(invoice.invoice_no);
                }}
                className="rounded-xl bg-[#0F172A] px-4 py-2 text-xs font-bold text-white hover:bg-slate-800 disabled:opacity-50 cursor-pointer"
              >
                Kirim Invoice
              </button>
            )}
            {canManageAr && invoice.status !== "DRAFT" && invoice.status !== "PAID" && invoice.status !== "VOID" && (
              <button
                type="button"
                onClick={() => {
                  onClose();
                  onConfirmPayment(invoice);
                }}
                className="rounded-xl bg-[#E11D2E] px-4 py-2 text-xs font-bold text-white hover:bg-[#BE123C] cursor-pointer"
              >
                Konfirmasi Bayar
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
