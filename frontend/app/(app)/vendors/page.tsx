"use client";

import Link from "next/link";
import { Plus } from "lucide-react";
import { useVendors } from "@/lib/hooks/useVendors";
import { PageLoading } from "@/components/ui/LoadingSpinner";
import { ErrorState } from "@/components/ui/ErrorState";
import { EmptyState } from "@/components/ui/EmptyState";
import { formatDateTime } from "@/lib/utils";
import { cn } from "@/lib/utils";

const STATUS_CLASSES: Record<string, string> = {
  ACTIVE: "bg-green-100 text-green-700",
  INACTIVE: "bg-gray-100 text-gray-700",
  PENDING: "bg-yellow-100 text-yellow-700",
};

export default function VendorsPage() {
  const { data, isLoading, error, refetch } = useVendors();

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <h2 className="text-2xl font-bold tracking-tight">Vendors</h2>
        <Link
          href="/vendors/new"
          className="flex items-center gap-2 rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          Add Vendor
        </Link>
      </div>

      {isLoading ? (
        <PageLoading />
      ) : error ? (
        <ErrorState error={error} onRetry={() => void refetch()} />
      ) : !data?.items.length ? (
        <EmptyState
          title="No vendors yet"
          description="Add your first vendor to the master list."
          action={
            <Link
              href="/vendors/new"
              className="rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:bg-primary/90"
            >
              Add Vendor
            </Link>
          }
        />
      ) : (
        <div className="overflow-hidden rounded-lg border border-border bg-card shadow-sm">
          <table className="w-full text-sm" aria-label="Vendor list">
            <thead>
              <tr className="border-b border-border bg-muted/50">
                <th className="px-4 py-3 text-left font-medium text-muted-foreground">
                  Vendor
                </th>
                <th className="px-4 py-3 text-left font-medium text-muted-foreground">
                  Tax ID
                </th>
                <th className="px-4 py-3 text-left font-medium text-muted-foreground">
                  Email
                </th>
                <th className="px-4 py-3 text-left font-medium text-muted-foreground">
                  Payment Terms
                </th>
                <th className="px-4 py-3 text-left font-medium text-muted-foreground">
                  Status
                </th>
                <th className="px-4 py-3 text-left font-medium text-muted-foreground">
                  Created
                </th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((vendor) => (
                <tr
                  key={vendor.vendor_id}
                  className="border-b border-border last:border-0 hover:bg-muted/30 transition-colors"
                >
                  <td className="px-4 py-3">
                    <p className="font-medium">{vendor.vendor_name}</p>
                    <p className="text-xs text-muted-foreground truncate max-w-48">
                      {vendor.vendor_id}
                    </p>
                  </td>
                  <td className="px-4 py-3 text-muted-foreground">
                    {vendor.tax_id ?? "—"}
                  </td>
                  <td className="px-4 py-3 text-muted-foreground">
                    {vendor.email ?? "—"}
                  </td>
                  <td className="px-4 py-3 text-muted-foreground">
                    {vendor.payment_terms ?? "—"}
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={cn(
                        "inline-flex rounded-full px-2.5 py-0.5 text-xs font-medium",
                        STATUS_CLASSES[vendor.status] ?? "bg-gray-100 text-gray-700"
                      )}
                    >
                      {vendor.status}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-xs text-muted-foreground">
                    {formatDateTime(vendor.created_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
