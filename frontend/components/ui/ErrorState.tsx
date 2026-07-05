"use client";

import { AlertCircle } from "lucide-react";
import { ApiError } from "@/lib/api/client";

interface ErrorStateProps {
  error: unknown;
  onRetry?: () => void;
}

export function ErrorState({ error, onRetry }: ErrorStateProps) {
  const message =
    error instanceof ApiError
      ? error.message
      : error instanceof Error
      ? error.message
      : "An unexpected error occurred.";

  const isAuth = error instanceof ApiError && error.status === 401;
  const isForbidden = error instanceof ApiError && error.status === 403;

  return (
    <div
      role="alert"
      className="flex flex-col items-center gap-4 rounded-lg border border-destructive/30 bg-destructive/5 p-8 text-center"
    >
      <AlertCircle className="h-10 w-10 text-destructive" aria-hidden="true" />
      <div>
        <p className="font-semibold text-destructive">
          {isAuth
            ? "Authentication required"
            : isForbidden
            ? "Access denied"
            : "Something went wrong"}
        </p>
        <p className="mt-1 text-sm text-muted-foreground">{message}</p>
      </div>
      {onRetry && !isAuth && !isForbidden && (
        <button
          type="button"
          onClick={onRetry}
          className="rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          Try again
        </button>
      )}
    </div>
  );
}
