import { apiRequest } from "./client";
import type {
  ApprovalAction,
  ApprovalQueueResponse,
  ApprovalRecord,
} from "@/lib/schemas/approval";

export const approvalsApi = {
  queue: (): Promise<ApprovalQueueResponse> =>
    apiRequest<ApprovalQueueResponse>("/api/v1/approvals/queue"),

  action: (
    approvalId: string,
    payload: ApprovalAction
  ): Promise<ApprovalRecord> =>
    apiRequest<ApprovalRecord>(`/api/v1/approvals/${approvalId}/action`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  escalate: (
    approvalId: string,
    reason: string
  ): Promise<ApprovalRecord> =>
    apiRequest<ApprovalRecord>(`/api/v1/approvals/${approvalId}/escalate`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
};
