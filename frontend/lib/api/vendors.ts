import { apiRequest } from "./client";
import type {
  CreateVendorInput,
  Vendor,
  VendorListResponse,
} from "@/lib/schemas/vendor";

export const vendorsApi = {
  list: (limit = 50): Promise<VendorListResponse> =>
    apiRequest<VendorListResponse>(`/api/v1/vendors?limit=${limit}`),

  get: (vendorId: string): Promise<Vendor> =>
    apiRequest<Vendor>(`/api/v1/vendors/${vendorId}`),

  create: (data: CreateVendorInput): Promise<Vendor> =>
    apiRequest<Vendor>("/api/v1/vendors", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  search: (query: string): Promise<VendorListResponse> =>
    apiRequest<VendorListResponse>(
      `/api/v1/vendors/search?q=${encodeURIComponent(query)}`
    ),
};
