"use client";

import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useCreateVendor } from "@/lib/hooks/useVendors";
import { CreateVendorSchema, type CreateVendorInput } from "@/lib/schemas/vendor";
import { ApiError } from "@/lib/api/client";
import { cn } from "@/lib/utils";

function FormField({
  label,
  id,
  required,
  error,
  children,
}: {
  label: string;
  id: string;
  required?: boolean;
  error?: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
        {required && (
          <span className="ml-1 text-destructive" aria-hidden="true">
            *
          </span>
        )}
      </label>
      <div className="mt-1">{children}</div>
      {error && (
        <p role="alert" className="mt-1 text-xs text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

const inputClass =
  "w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-60";

export default function NewVendorPage() {
  const router = useRouter();
  const { mutateAsync: createVendor, isPending } = useCreateVendor();

  const {
    register,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<CreateVendorInput>({
    resolver: zodResolver(CreateVendorSchema),
  });

  const onSubmit = async (data: CreateVendorInput) => {
    try {
      await createVendor(data);
      router.push("/vendors");
    } catch (err) {
      const message =
        err instanceof ApiError ? err.message : "Failed to create vendor.";
      setError("root", { message });
    }
  };

  return (
    <div className="mx-auto max-w-lg space-y-6">
      <div>
        <Link
          href="/vendors"
          className="mb-2 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" /> Back to Vendors
        </Link>
        <h2 className="text-2xl font-bold tracking-tight">Add Vendor</h2>
      </div>

      <form
        onSubmit={(e) => void handleSubmit(onSubmit)(e)}
        className="rounded-lg border border-border bg-card p-6 shadow-sm space-y-5"
        noValidate
        aria-label="Create vendor form"
      >
        <FormField
          label="Vendor Name"
          id="vendor_name"
          required
          error={errors.vendor_name?.message}
        >
          <input
            id="vendor_name"
            type="text"
            autoComplete="organization"
            aria-required="true"
            aria-invalid={Boolean(errors.vendor_name)}
            className={inputClass}
            {...register("vendor_name")}
          />
        </FormField>

        <FormField label="Tax ID (EIN/VAT)" id="tax_id" error={errors.tax_id?.message}>
          <input
            id="tax_id"
            type="text"
            placeholder="12-3456789"
            className={inputClass}
            {...register("tax_id")}
          />
        </FormField>

        <FormField label="Email" id="email" error={errors.email?.message}>
          <input
            id="email"
            type="email"
            autoComplete="email"
            aria-invalid={Boolean(errors.email)}
            className={inputClass}
            {...register("email")}
          />
        </FormField>

        <FormField label="Phone" id="phone" error={errors.phone?.message}>
          <input
            id="phone"
            type="tel"
            autoComplete="tel"
            className={inputClass}
            {...register("phone")}
          />
        </FormField>

        <FormField label="Address" id="address" error={errors.address?.message}>
          <textarea
            id="address"
            rows={2}
            className={inputClass}
            {...register("address")}
          />
        </FormField>

        <FormField
          label="Payment Terms"
          id="payment_terms"
          error={errors.payment_terms?.message}
        >
          <input
            id="payment_terms"
            type="text"
            placeholder="e.g. Net 30"
            className={inputClass}
            {...register("payment_terms")}
          />
        </FormField>

        {errors.root && (
          <p role="alert" className="text-sm text-destructive">
            {errors.root.message}
          </p>
        )}

        <div className="flex justify-end gap-3 pt-2">
          <Link
            href="/vendors"
            className="rounded-md border border-border px-4 py-2 text-sm font-medium hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            Cancel
          </Link>
          <button
            type="submit"
            disabled={isPending}
            className="rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
          >
            {isPending ? "Creating…" : "Create Vendor"}
          </button>
        </div>
      </form>
    </div>
  );
}
