"use client";

import { useQuery } from "@tanstack/react-query";
import { reportsApi } from "@/lib/api/reports";

export const reportKeys = {
  dashboard: () => ["reports", "dashboard"] as const,
  accuracy: () => ["reports", "accuracy"] as const,
};

export function useDashboard() {
  return useQuery({
    queryKey: reportKeys.dashboard(),
    queryFn: () => reportsApi.dashboard(),
    staleTime: 60_000,
    refetchInterval: 120_000,
  });
}

export function useAccuracyReport() {
  return useQuery({
    queryKey: reportKeys.accuracy(),
    queryFn: () => reportsApi.accuracy(),
    staleTime: 300_000,
  });
}
