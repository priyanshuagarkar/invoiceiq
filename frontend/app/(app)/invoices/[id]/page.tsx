"use client";

import Link from "next/link";
import { ArrowLeft, CheckCircle, XCircle } from "lucide-react";
import { useInvoice } from "@/lib/hooks/useInvoices";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { ConfidenceBar } from "@/components/ui/ConfidenceBar";
import { PageLoading } from "@/components/ui/LoadingSpinner";
import { ErrorState } from "@/components/ui/ErrorState";
import {
  formatCurrency,
  formatDate,
  formatDateTime,
  formatFileSize,
} from "@/lib/utils";

function Field({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 text-sm font-medium">{value ?? "—"}</dd>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-lg border border-border bg-card p-5 shadow-sm">
      <h3 className="mb-4 text-sm font-semibold">{title}</h3>
      {children}
    </section>
  );
}

export default function InvoiceDetailPage({
  params,
}: {
  params: { id: string };
}) {
  const { id } = params;
  const { data: invoice, isLoading, error, refetch } = useInvoice(id);

  if (isLoading) return <PageLoading />;
  if (error) return <ErrorState error={error} onRetry={() => void refetch()} />;
  if (!invoice) return null;

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex items-start justify-between gap-4">
        <div>
          <Link
            href="/invoices"
            className="mb-2 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to Invoices
          </Link>
          <h2 className="text-2xl font-bold tracking-tight">
            {invoice.invoice_number ?? invoice.original_filename}
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">
            {invoice.invoice_id}
          </p>
        </div>
        <StatusBadge status={invoice.status} className="text-sm px-3 py-1" />
      </div>

      {/* Submission meta */}
      <Section title="Document Info">
        <dl className="grid gap-4 sm:grid-cols-3">
          <Field label="Filename" value={invoice.original_filename} />
          <Field label="File size" value={formatFileSize(invoice.file_size_bytes)} />
          <Field label="Submitted" value={formatDateTime(invoice.submitted_at)} />
          <Field label="Last updated" value={formatDateTime(invoice.updated_at)} />
          <Field
            label="OCR Confidence"
            value={<ConfidenceBar value={invoice.ocr_confidence} />}
          />
          <Field
            label="Extraction Confidence"
            value={<ConfidenceBar value={invoice.ocr_confidence} />}
          />
        </dl>
      </Section>

      {/* Extracted fields */}
      <Section title="Extracted Fields">
        <dl className="grid gap-4 sm:grid-cols-3">
          <Field label="Vendor" value={invoice.vendor_name} />
          <Field label="Invoice Number" value={invoice.invoice_number} />
          <Field label="Invoice Date" value={formatDate(invoice.invoice_date)} />
          <Field label="Due Date" value={formatDate(invoice.due_date)} />
          <Field
            label="Total Amount"
            value={formatCurrency(invoice.total_amount, invoice.currency)}
          />
          <Field label="Currency" value={invoice.currency} />
          <Field label="PO Number" value={invoice.po_number} />
        </dl>

        {/* Line items */}
        {invoice.line_items && invoice.line_items.length > 0 && (
          <div className="mt-5">
            <h4 className="mb-2 text-xs font-semibold text-muted-foreground uppercase tracking-wide">
              Line Items
            </h4>
            <div className="overflow-auto rounded-md border border-border">
              <table className="w-full text-sm" aria-label="Line items">
                <thead>
                  <tr className="border-b border-border bg-muted/50">
                    <th className="px-3 py-2 text-left font-medium text-muted-foreground">Description</th>
                    <th className="px-3 py-2 text-right font-medium text-muted-foreground">Qty</th>
                    <th className="px-3 py-2 text-right font-medium text-muted-foreground">Unit Price</th>
                    <th className="px-3 py-2 text-right font-medium text-muted-foreground">Subtotal</th>
                  </tr>
                </thead>
                <tbody>
                  {invoice.line_items.map((li, i) => (
                    <tr key={i} className="border-b border-border last:border-0">
                      <td className="px-3 py-2">{li.description ?? "—"}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{li.quantity ?? "—"}</td>
                      <td className="px-3 py-2 text-right tabular-nums">
                        {formatCurrency(li.unit_price, invoice.currency)}
                      </td>
                      <td className="px-3 py-2 text-right font-medium tabular-nums">
                        {formatCurrency(li.subtotal, invoice.currency)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Section>

      {/* Validation */}
      {invoice.validation_result && (
        <Section title="Validation Results">
          <div className="mb-3 flex items-center gap-2">
            {invoice.validation_result.passed ? (
              <CheckCircle className="h-5 w-5 text-green-500" aria-hidden="true" />
            ) : (
              <XCircle className="h-5 w-5 text-destructive" aria-hidden="true" />
            )}
            <span className="text-sm font-medium">
              {invoice.validation_result.passed ? "All rules passed" : "Validation failed"}
            </span>
          </div>

          <ul className="space-y-2" aria-label="Validation rules">
            {invoice.validation_result.rules.map((rule, i) => (
              <li key={i} className="flex items-start gap-2 text-sm">
                {rule.passed ? (
                  <CheckCircle className="mt-0.5 h-4 w-4 shrink-0 text-green-500" aria-hidden="true" />
                ) : (
                  <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-destructive" aria-hidden="true" />
                )}
                <div>
                  <span className="font-medium">{rule.rule}</span>
                  {rule.message && (
                    <span className="ml-1 text-muted-foreground">— {rule.message}</span>
                  )}
                </div>
              </li>
            ))}
          </ul>

          {invoice.validation_result.explanation && (
            <p className="mt-4 rounded-md bg-muted/50 p-3 text-sm text-muted-foreground">
              {invoice.validation_result.explanation}
            </p>
          )}
        </Section>
      )}

      {/* Approval */}
      {invoice.approval_decision && (
        <Section title="Approval">
          <dl className="grid gap-4 sm:grid-cols-2">
            <Field label="Routing Decision" value={invoice.approval_decision} />
          </dl>
        </Section>
      )}

      {/* Processing summary */}
      {invoice.processing_summary && (
        <Section title="Processing Summary">
          <p className="text-sm text-muted-foreground leading-relaxed">
            {invoice.processing_summary}
          </p>
        </Section>
      )}

      {/* Error */}
      {invoice.error_message && (
        <div
          role="alert"
          className="rounded-lg border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive"
        >
          <strong>Error: </strong>
          {invoice.error_message}
        </div>
      )}
    </div>
  );
}
