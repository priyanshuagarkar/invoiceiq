import { z } from "zod";

export const InvoiceStatusSchema = z.enum([
  "SUBMITTED",
  "OCR_IN_PROGRESS",
  "EXTRACTING",
  "VALIDATING",
  "PENDING_APPROVAL",
  "APPROVED",
  "REJECTED",
  "PROCESSED",
  "FAILED",
  "OCR_FAILED",
  "DUPLICATE_DETECTED",
]);
export type InvoiceStatus = z.infer<typeof InvoiceStatusSchema>;

export const LineItemSchema = z.object({
  description: z.string().nullable(),
  quantity: z.number().nullable(),
  unit_price: z.number().nullable(),
  subtotal: z.number().nullable(),
  po_line_number: z.string().nullable(),
});

export const ValidationRuleSchema = z.object({
  rule: z.string(),
  passed: z.boolean(),
  severity: z.enum(["FAILURE", "WARNING"]),
  message: z.string().nullable(),
});

export const ValidationResultSchema = z.object({
  passed: z.boolean(),
  rules: z.array(ValidationRuleSchema),
  explanation: z.string().nullable(),
});

export const InvoiceResponseSchema = z.object({
  invoice_id: z.string(),
  tenant_id: z.string(),
  status: InvoiceStatusSchema,
  submitted_at: z.string(),
  updated_at: z.string(),
  original_filename: z.string(),
  file_size_bytes: z.number().nullable(),
  ocr_confidence: z.number().nullable(),
  vendor_name: z.string().nullable(),
  vendor_id: z.string().nullable(),
  invoice_number: z.string().nullable(),
  invoice_date: z.string().nullable(),
  due_date: z.string().nullable(),
  total_amount: z.number().nullable(),
  currency: z.string().nullable(),
  po_number: z.string().nullable(),
  line_items: z.array(LineItemSchema).nullable(),
  validation_result: ValidationResultSchema.nullable(),
  failed_rules: z.array(z.string()).nullable(),
  duplicate_result: z.record(z.unknown()).nullable(),
  po_match_result: z.record(z.unknown()).nullable(),
  approval_decision: z.string().nullable(),
  processing_summary: z.string().nullable(),
  error_message: z.string().nullable(),
});
export type InvoiceResponse = z.infer<typeof InvoiceResponseSchema>;

export const InvoiceListItemSchema = z.object({
  invoice_id: z.string(),
  tenant_id: z.string(),
  status: InvoiceStatusSchema,
  submitted_at: z.string(),
  updated_at: z.string(),
  original_filename: z.string(),
  vendor_name: z.string().nullable(),
  invoice_number: z.string().nullable(),
  total_amount: z.number().nullable(),
  currency: z.string().nullable(),
  approval_decision: z.string().nullable(),
});
export type InvoiceListItem = z.infer<typeof InvoiceListItemSchema>;

export const InvoiceListResponseSchema = z.object({
  items: z.array(InvoiceListItemSchema),
  count: z.number(),
  next_cursor: z.string().nullable(),
});
export type InvoiceListResponse = z.infer<typeof InvoiceListResponseSchema>;

export const InvoiceUploadResponseSchema = z.object({
  invoice_id: z.string(),
  status: InvoiceStatusSchema,
  submitted_at: z.string(),
  status_url: z.string(),
  message: z.string().optional(),
});
export type InvoiceUploadResponse = z.infer<typeof InvoiceUploadResponseSchema>;
