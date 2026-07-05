import { apiRequest, apiUpload } from "./client";
import type {
  InvoiceListResponse,
  InvoiceResponse,
  InvoiceUploadResponse,
} from "@/lib/schemas/invoice";

export type InvoiceFilters = {
  status?: string;
  limit?: number;
  cursor?: string;
};

export const invoicesApi = {
  list: (filters: InvoiceFilters = {}): Promise<InvoiceListResponse> => {
    const params = new URLSearchParams();
    if (filters.status) params.set("status", filters.status);
    if (filters.limit) params.set("limit", String(filters.limit));
    if (filters.cursor) params.set("cursor", filters.cursor);
    const qs = params.toString();
    return apiRequest<InvoiceListResponse>(
      `/api/v1/invoices${qs ? `?${qs}` : ""}`
    );
  },

  get: (invoiceId: string): Promise<InvoiceResponse> =>
    apiRequest<InvoiceResponse>(`/api/v1/invoices/${invoiceId}`),

  upload: (file: File): Promise<InvoiceUploadResponse> => {
    const form = new FormData();
    form.append("file", file);
    return apiUpload<InvoiceUploadResponse>("/api/v1/invoices/upload", form);
  },

  delete: (invoiceId: string): Promise<void> =>
    apiRequest<void>(`/api/v1/invoices/${invoiceId}`, { method: "DELETE" }),
};
