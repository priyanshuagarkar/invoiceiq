"use client";

import { useState } from "react";
import Link from "next/link";
import { ChevronRight, Search } from "lucide-react";
import { useInvoices } from "@/lib/hooks/useInvoices";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { PageLoading } from "@/components/ui/LoadingSpinner";
import { ErrorState } from "@/components/ui/ErrorState";
import { EmptyState } from "@/components/ui/EmptyState";
import { formatCurrency, formatDateTime } from "@/lib/utils";
import type { InvoiceStatus } from "@/lib/schemas/invoice";
import { cn } from "@/lib/utils";

const STATUS_FILTERS: { value: string; label: string }[] = [
  { value: "", label: "All" },
  { value: "SUBMITTED", label: "Submitted" },
  { value: "PENDING_APPROVAL", label: "Pending Approval" },
  { value: "PROCESSED", label: "Processed" },
  { value: "REJECTED", label: "Rejected" },
  { value: "FAILED", label: "Failed" },
];

export default function InvoicesPage() {
  const [statusFilter, setStatusFilter] = useState("");
  const [cursor, setCursor] = useState<string | undefined>(undefined);

  const { data, isLoading, error, refetch } = useInvoices({
    status: statusFilter || undefined,
    limit: 25,
    cursor,
  });

  const handleStatusChange = (value: string) => {
    setStatusFilter(value);
    setCursor(undefined);
  };

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <h2 className="text-2xl font-bold tracking-tight">Invoices</h2>
        <Link
          href="/upload"
          className="rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          Upload Invoice
        </Link>
      </div>

      {/* Status filter pills */}
      <div
        className="flex flex-wrap gap-2"
        role="group"
        aria-label="Filter by status"
      >
        {STATUS_FILTERS.map(({ value, label }) => (
          <button
            key={value}
            type="button"
            onClick={() => handleStatusChange(value)}
            aria-pressed={statusFilter === value}
            className={cn(
              "rounded-full border px-3 py-1 text-sm font-medium transition-colors",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              statusFilter === value
                ? "border-primary bg-primary text-primary-foreground"
                : "border-border bg-card text-muted-foreground hover:border-primary/50 hover:text-foreground"
            )}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Table */}
      {isLoading ? (
        <PageLoading />
      ) : error ? (
        <ErrorState error={error} onRetry={() => void refetch()} />
      ) : !data?.items.length ? (
        <EmptyState
          title="No invoices found"
          description="Upload an invoice to get started."
          action={
            <Link
              href="/upload"
              className="rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:bg-primary/90"
            >
              Upload now
            </Link>
          }
        />
      ) : (
        <>
          <div className="overflow-hidden rounded-lg border border-border bg-card shadow-sm">
            <table className="w-full text-sm" aria-label="Invoice list">
              <thead>
                <tr className="border-b border-border bg-muted/50">
                  <th className="px-4 py-3 text-left font-medium text-muted-foreground">
                    Invoice
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-muted-foreground">
                    Vendor
                  </th>
                  <th className="px-4 py-3 text-right font-medium text-muted-foreground">
                    Amount
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-muted-foreground">
                    Status
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-muted-foreground">
                    Submitted
                  </th>
                  <th className="px-4 py-3 text-left font-medium text-muted-foreground sr-only">
                    Actions
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((inv) => (
                  <tr
                    key={inv.invoice_id}
                    className="border-b border-border last:border-0 hover:bg-muted/30 transition-colors"
                  >
                    <td className="px-4 py-3">
                      <div className="font-medium">
                        {inv.invoice_number ?? "—"}
                      </div>
                      <div className="text-xs text-muted-foreground truncate max-w-48">
                        {inv.original_filename}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-muted-foreground">
                      {inv.vendor_name ?? "—"}
                    </td>
                    <td className="px-4 py-3 text-right font-medium tabular-nums">
                      {formatCurrency(inv.total_amount, inv.currency)}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={inv.status} />
                    </td>
                    <td className="px-4 py-3 text-muted-foreground text-xs">
                      {formatDateTime(inv.submitted_at)}
                    </td>
                    <td className="px-4 py-3">
                      <Link
                        href={`/invoices/${inv.invoice_id}`}
                        aria-label={`View invoice ${inv.invoice_number ?? inv.invoice_id}`}
                        className="inline-flex items-center gap-1 rounded text-primary text-xs hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      >
                        View <ChevronRight className="h-3 w-3" aria-hidden="true" />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          <div className="flex items-center justify-between text-sm text-muted-foreground">
            <span>{data.count} invoice{data.count !== 1 ? "s" : ""}</span>
            <div className="flex gap-2">
              {cursor && (
                <button
                  type="button"
                  onClick={() => setCursor(undefined)}
                  className="rounded border border-border px-3 py-1 text-xs hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  First page
                </button>
              )}
              {data.next_cursor && (
                <button
                  type="button"
                  onClick={() => setCursor(data.next_cursor!)}
                  className="rounded border border-border px-3 py-1 text-xs hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  Next page
                </button>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
