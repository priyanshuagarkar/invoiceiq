"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { approvalsApi } from "@/lib/api/approvals";
import type { ApprovalAction } from "@/lib/schemas/approval";

export const approvalKeys = {
  all: ["approvals"] as const,
  queue: () => ["approvals", "queue"] as const,
};

export function useApprovalQueue() {
  return useQuery({
    queryKey: approvalKeys.queue(),
    queryFn: () => approvalsApi.queue(),
    staleTime: 15_000,
    refetchInterval: 60_000,
  });
}

export function useApprovalAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      approvalId,
      payload,
    }: {
      approvalId: string;
      payload: ApprovalAction;
    }) => approvalsApi.action(approvalId, payload),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: approvalKeys.all });
    },
  });
}

export function useEscalateApproval() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      approvalId,
      reason,
    }: {
      approvalId: string;
      reason: string;
    }) => approvalsApi.escalate(approvalId, reason),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: approvalKeys.all });
    },
  });
}
