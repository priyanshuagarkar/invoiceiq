import { cn } from "@/lib/utils";
import type { InvoiceStatus } from "@/lib/schemas/invoice";

const STATUS_CONFIG: Record<
  string,
  { label: string; className: string }
> = {
  SUBMITTED: { label: "Submitted", className: "bg-blue-100 text-blue-700" },
  OCR_IN_PROGRESS: { label: "OCR", className: "bg-yellow-100 text-yellow-700" },
  EXTRACTING: { label: "Extracting", className: "bg-yellow-100 text-yellow-700" },
  VALIDATING: { label: "Validating", className: "bg-yellow-100 text-yellow-700" },
  PENDING_APPROVAL: { label: "Pending Approval", className: "bg-orange-100 text-orange-700" },
  APPROVED: { label: "Approved", className: "bg-green-100 text-green-700" },
  PROCESSED: { label: "Processed", className: "bg-green-100 text-green-800 font-semibold" },
  REJECTED: { label: "Rejected", className: "bg-red-100 text-red-700" },
  FAILED: { label: "Failed", className: "bg-red-100 text-red-700" },
  OCR_FAILED: { label: "OCR Failed", className: "bg-red-100 text-red-700" },
  DUPLICATE_DETECTED: { label: "Duplicate", className: "bg-purple-100 text-purple-700" },
};

interface StatusBadgeProps {
  status: string;
  className?: string;
}

export function StatusBadge({ status, className }: StatusBadgeProps) {
  const config = STATUS_CONFIG[status] ?? {
    label: status,
    className: "bg-gray-100 text-gray-700",
  };

  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2.5 py-0.5 text-xs",
        config.className,
        className
      )}
    >
      {config.label}
    </span>
  );
}
