"use client";

import { useState } from "react";
import { CheckCircle, Clock, XCircle } from "lucide-react";
import { useApprovalQueue, useApprovalAction } from "@/lib/hooks/useApprovals";
import { PageLoading } from "@/components/ui/LoadingSpinner";
import { ErrorState } from "@/components/ui/ErrorState";
import { EmptyState } from "@/components/ui/EmptyState";
import { formatCurrency, formatDateTime } from "@/lib/utils";
import { cn } from "@/lib/utils";
import type { ApprovalRecord } from "@/lib/schemas/approval";

type ActionType = "approved" | "rejected";

function ApprovalActionModal({
  approval,
  action,
  onClose,
  onConfirm,
  isPending,
}: {
  approval: ApprovalRecord;
  action: ActionType;
  onClose: () => void;
  onConfirm: (notes: string, reason: string) => void;
  isPending: boolean;
}) {
  const [notes, setNotes] = useState("");
  const [reason, setReason] = useState("");

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="modal-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
    >
      <div className="w-full max-w-md rounded-xl border border-border bg-card p-6 shadow-xl">
        <h2 id="modal-title" className="text-lg font-semibold">
          {action === "approved" ? "Approve Invoice" : "Reject Invoice"}
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Vendor: <strong>{approval.vendor_name ?? "—"}</strong> ·{" "}
          Amount:{" "}
          <strong>{formatCurrency(approval.amount)}</strong>
        </p>

        {action === "rejected" && (
          <div className="mt-4">
            <label
              htmlFor="rejection-reason"
              className="block text-sm font-medium"
            >
              Rejection reason <span aria-hidden="true">*</span>
            </label>
            <textarea
              id="rejection-reason"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              rows={3}
              required
              placeholder="Explain why this invoice is being rejected…"
              className="mt-1 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            />
          </div>
        )}

        <div className="mt-4">
          <label htmlFor="notes" className="block text-sm font-medium">
            Notes (optional)
          </label>
          <textarea
            id="notes"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            rows={2}
            placeholder="Any additional notes…"
            className="mt-1 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          />
        </div>

        <div className="mt-6 flex justify-end gap-3">
          <button
            type="button"
            onClick={onClose}
            disabled={isPending}
            className="rounded-md border border-border px-4 py-2 text-sm font-medium hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={() => onConfirm(notes, reason)}
            disabled={isPending || (action === "rejected" && !reason.trim())}
            className={cn(
              "rounded-md px-4 py-2 text-sm font-medium text-white transition-colors",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60",
              action === "approved"
                ? "bg-green-600 hover:bg-green-700"
                : "bg-destructive hover:bg-destructive/90"
            )}
          >
            {isPending
              ? "Processing…"
              : action === "approved"
              ? "Confirm Approval"
              : "Confirm Rejection"}
          </button>
        </div>
      </div>
    </div>
  );
}

export default function ApprovalsPage() {
  const { data, isLoading, error, refetch } = useApprovalQueue();
  const { mutateAsync: takeAction, isPending } = useApprovalAction();

  const [modal, setModal] = useState<{
    approval: ApprovalRecord;
    action: ActionType;
  } | null>(null);

  const handleAction = async (notes: string, reason: string) => {
    if (!modal) return;
    try {
      await takeAction({
        approvalId: modal.approval.approval_id,
        payload: {
          action: modal.action,
          notes: notes || undefined,
          rejection_reason: reason || undefined,
        },
      });
      setModal(null);
    } catch {
      // Error surfaces via TanStack Query — modal stays open so user can retry
    }
  };

  return (
    <div className="space-y-5">
      <h2 className="text-2xl font-bold tracking-tight">Approval Queue</h2>

      {isLoading ? (
        <PageLoading />
      ) : error ? (
        <ErrorState error={error} onRetry={() => void refetch()} />
      ) : !data?.items.length ? (
        <EmptyState
          icon={CheckCircle}
          title="All caught up!"
          description="No invoices are waiting for your approval."
        />
      ) : (
        <div className="space-y-3">
          {data.items.map((approval) => {
            const isOverdue =
              approval.deadline_at && new Date(approval.deadline_at) < new Date();

            return (
              <div
                key={approval.approval_id}
                className={cn(
                  "rounded-lg border bg-card p-5 shadow-sm transition-colors",
                  isOverdue ? "border-destructive/50" : "border-border"
                )}
              >
                <div className="flex items-start justify-between gap-4">
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <p className="font-semibold">
                        {approval.vendor_name ?? "Unknown Vendor"}
                      </p>
                      <span className="rounded-full bg-secondary px-2 py-0.5 text-xs font-medium">
                        {approval.assigned_role}
                      </span>
                      {isOverdue && (
                        <span className="rounded-full bg-destructive/10 px-2 py-0.5 text-xs font-medium text-destructive">
                          Overdue
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-sm text-muted-foreground">
                      {formatCurrency(approval.amount)} ·{" "}
                      {approval.routing_reason ?? "Pending review"}
                    </p>
                    <div className="mt-2 flex items-center gap-1 text-xs text-muted-foreground">
                      <Clock className="h-3 w-3" aria-hidden="true" />
                      <span>Received {formatDateTime(approval.created_at)}</span>
                      {approval.deadline_at && (
                        <span className={cn("ml-2", isOverdue && "text-destructive font-medium")}>
                          · Due {formatDateTime(approval.deadline_at)}
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="flex shrink-0 gap-2">
                    <button
                      type="button"
                      onClick={() =>
                        setModal({ approval, action: "rejected" })
                      }
                      className="flex items-center gap-1.5 rounded-md border border-destructive/30 bg-destructive/5 px-3 py-1.5 text-sm font-medium text-destructive transition-colors hover:bg-destructive/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <XCircle className="h-4 w-4" aria-hidden="true" />
                      Reject
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setModal({ approval, action: "approved" })
                      }
                      className="flex items-center gap-1.5 rounded-md bg-green-600 px-3 py-1.5 text-sm font-medium text-white transition-colors hover:bg-green-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <CheckCircle className="h-4 w-4" aria-hidden="true" />
                      Approve
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {modal && (
        <ApprovalActionModal
          approval={modal.approval}
          action={modal.action}
          onClose={() => setModal(null)}
          onConfirm={(notes, reason) => void handleAction(notes, reason)}
          isPending={isPending}
        />
      )}
    </div>
  );
}
