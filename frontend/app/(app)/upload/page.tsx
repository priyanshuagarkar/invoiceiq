"use client";

import { useCallback, useState } from "react";
import { useDropzone } from "react-dropzone";
import { CheckCircle, FileUp, Loader2, Upload, XCircle } from "lucide-react";
import Link from "next/link";
import { useUploadInvoice } from "@/lib/hooks/useInvoices";
import { useInvoice } from "@/lib/hooks/useInvoices";
import { cn, formatDate } from "@/lib/utils";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { ApiError } from "@/lib/api/client";

const ACCEPTED = {
  "application/pdf": [".pdf"],
  "image/jpeg": [".jpg", ".jpeg"],
  "image/png": [".png"],
  "image/tiff": [".tif", ".tiff"],
};
const MAX_SIZE = 10 * 1024 * 1024; // 10 MB

const TERMINAL_STATUSES = new Set([
  "PROCESSED",
  "FAILED",
  "REJECTED",
  "OCR_FAILED",
  "DUPLICATE_DETECTED",
]);

function UploadedInvoiceStatus({ invoiceId }: { invoiceId: string }) {
  const isTerminal = (status: string) => TERMINAL_STATUSES.has(status);

  const [polling, setPolling] = useState(true);
  const { data: invoice } = useInvoice(invoiceId, {
    refetchInterval: polling ? 3000 : false,
  });

  // Stop polling once terminal status reached
  if (invoice && isTerminal(invoice.status) && polling) {
    setPolling(false);
  }

  if (!invoice)
    return (
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
        Fetching status…
      </div>
    );

  const done = isTerminal(invoice.status);
  const success = invoice.status === "PROCESSED";

  return (
    <div className="mt-4 rounded-lg border border-border bg-card p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-2">
          {done ? (
            success ? (
              <CheckCircle className="h-5 w-5 text-green-500" aria-hidden="true" />
            ) : (
              <XCircle className="h-5 w-5 text-destructive" aria-hidden="true" />
            )
          ) : (
            <Loader2 className="h-5 w-5 animate-spin text-primary" aria-hidden="true" />
          )}
          <span className="text-sm font-medium">{invoice.original_filename}</span>
        </div>
        <StatusBadge status={invoice.status} />
      </div>

      {invoice.vendor_name && (
        <p className="mt-2 text-xs text-muted-foreground">
          Vendor: <span className="font-medium text-foreground">{invoice.vendor_name}</span>
          {invoice.total_amount != null && (
            <>
              {" · "}
              <span className="font-medium text-foreground">
                {invoice.currency ?? "USD"} {invoice.total_amount.toFixed(2)}
              </span>
            </>
          )}
        </p>
      )}

      {invoice.error_message && (
        <p className="mt-2 text-xs text-destructive">{invoice.error_message}</p>
      )}

      <Link
        href={`/invoices/${invoice.invoice_id}`}
        className="mt-3 inline-text text-xs text-primary underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        View details →
      </Link>
    </div>
  );
}

export default function UploadPage() {
  const [uploadedId, setUploadedId] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const { mutateAsync: upload, isPending } = useUploadInvoice();

  const onDrop = useCallback(
    async (accepted: File[]) => {
      const file = accepted[0];
      if (!file) return;
      setUploadError(null);
      setUploadedId(null);
      try {
        const result = await upload(file);
        setUploadedId(result.invoice_id);
      } catch (err) {
        setUploadError(
          err instanceof ApiError ? err.message : "Upload failed. Please try again."
        );
      }
    },
    [upload]
  );

  const { getRootProps, getInputProps, isDragActive, fileRejections } =
    useDropzone({
      onDrop,
      accept: ACCEPTED,
      maxSize: MAX_SIZE,
      maxFiles: 1,
      disabled: isPending,
    });

  const rejectionMessage = fileRejections[0]?.errors[0]?.message;

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <h2 className="text-2xl font-bold tracking-tight">Upload Invoice</h2>
      <p className="text-sm text-muted-foreground">
        Upload a PDF or image. The AI pipeline will extract fields, validate,
        and route for approval automatically.
      </p>

      {/* Drop zone */}
      <div
        {...getRootProps()}
        className={cn(
          "flex cursor-pointer flex-col items-center gap-4 rounded-xl border-2 border-dashed p-12 text-center transition-colors",
          "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
          isDragActive
            ? "border-primary bg-primary/5"
            : "border-border hover:border-primary/50 hover:bg-muted/30",
          isPending && "pointer-events-none opacity-60"
        )}
        role="button"
        aria-label="Drop zone for invoice files"
        tabIndex={0}
      >
        <input {...getInputProps()} aria-label="Invoice file input" />
        {isPending ? (
          <Loader2 className="h-10 w-10 animate-spin text-primary" aria-hidden="true" />
        ) : (
          <FileUp className="h-10 w-10 text-muted-foreground" aria-hidden="true" />
        )}
        <div>
          <p className="font-medium">
            {isPending
              ? "Uploading…"
              : isDragActive
              ? "Drop the invoice here"
              : "Drag & drop or click to select"}
          </p>
          <p className="mt-1 text-sm text-muted-foreground">
            PDF, JPEG, PNG, TIFF · Max 10 MB
          </p>
        </div>
      </div>

      {/* Rejection / error messages */}
      {(rejectionMessage || uploadError) && (
        <p
          role="alert"
          className="rounded-md border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm text-destructive"
        >
          {rejectionMessage ?? uploadError}
        </p>
      )}

      {/* Status tracker */}
      {uploadedId && <UploadedInvoiceStatus invoiceId={uploadedId} />}

      {/* Accepted formats */}
      <div className="rounded-lg border border-border bg-muted/20 p-4">
        <p className="text-xs font-medium text-muted-foreground">Supported formats</p>
        <ul className="mt-2 space-y-1 text-xs text-muted-foreground">
          <li>· PDF (multi-page supported)</li>
          <li>· JPEG / PNG (scanned invoices)</li>
          <li>· TIFF (high-resolution scans)</li>
        </ul>
      </div>
    </div>
  );
}
