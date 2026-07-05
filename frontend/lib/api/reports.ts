import { apiRequest } from "./client";
import type { AccuracyReport, DashboardKPIs } from "@/lib/schemas/report";

export const reportsApi = {
  dashboard: (): Promise<DashboardKPIs> =>
    apiRequest<DashboardKPIs>("/api/v1/reports/dashboard"),

  accuracy: (): Promise<AccuracyReport> =>
    apiRequest<AccuracyReport>("/api/v1/reports/accuracy"),

  exportUrl: (status?: string): string => {
    const base =
      process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
    const qs = status ? `?status=${status}&format=csv` : "?format=csv";
    return `${base}/api/v1/reports/export${qs}`;
  },
};
