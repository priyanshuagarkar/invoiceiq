import { z } from "zod";

export const StatusCountSchema = z.object({
  status: z.string(),
  count: z.number(),
});

export const DashboardKPIsSchema = z.object({
  total_invoices: z.number(),
  pending_approval: z.number(),
  processed_count: z.number(),
  failed_count: z.number(),
  auto_approve_rate_pct: z.number(),
  status_breakdown: z.array(StatusCountSchema),
  avg_processing_time_seconds: z.number().nullable(),
  estimated_cost_savings_usd: z.number().nullable(),
});
export type DashboardKPIs = z.infer<typeof DashboardKPIsSchema>;

export const FieldAccuracyMetricSchema = z.object({
  field: z.string(),
  accuracy_pct: z.number(),
  sample_size: z.number(),
  note: z.string().nullable(),
});

export const AccuracyReportSchema = z.object({
  overall_accuracy_pct: z.number(),
  sample_size: z.number(),
  fields: z.array(FieldAccuracyMetricSchema),
  note: z.string().nullable(),
});
export type AccuracyReport = z.infer<typeof AccuracyReportSchema>;
