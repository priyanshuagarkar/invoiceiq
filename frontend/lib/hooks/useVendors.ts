"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { vendorsApi } from "@/lib/api/vendors";
import type { CreateVendorInput } from "@/lib/schemas/vendor";

export const vendorKeys = {
  all: ["vendors"] as const,
  list: () => ["vendors", "list"] as const,
  detail: (id: string) => ["vendors", "detail", id] as const,
};

export function useVendors() {
  return useQuery({
    queryKey: vendorKeys.list(),
    queryFn: () => vendorsApi.list(),
    staleTime: 60_000,
  });
}

export function useCreateVendor() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (data: CreateVendorInput) => vendorsApi.create(data),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: vendorKeys.all });
    },
  });
}
