import { z } from "zod";

export const ApprovalRecordSchema = z.object({
  approval_id: z.string(),
  tenant_id: z.string(),
  invoice_id: z.string(),
  assigned_role: z.string(),
  assigned_user_id: z.string().nullable(),
  status: z.enum(["PENDING", "APPROVED", "REJECTED", "ESCALATED", "EXPIRED"]),
  routing_reason: z.string().nullable(),
  amount: z.number().nullable(),
  vendor_name: z.string().nullable(),
  created_at: z.string(),
  updated_at: z.string(),
  action_by: z.string().nullable(),
  action_at: z.string().nullable(),
  rejection_reason: z.string().nullable(),
  escalated_to: z.string().nullable(),
  deadline_at: z.string().nullable(),
});
export type ApprovalRecord = z.infer<typeof ApprovalRecordSchema>;

export const ApprovalQueueResponseSchema = z.object({
  items: z.array(ApprovalRecordSchema),
  count: z.number(),
});
export type ApprovalQueueResponse = z.infer<typeof ApprovalQueueResponseSchema>;

export const ApprovalActionSchema = z.object({
  action: z.enum(["approved", "rejected"]),
  notes: z.string().optional(),
  rejection_reason: z.string().optional(),
});
export type ApprovalAction = z.infer<typeof ApprovalActionSchema>;
