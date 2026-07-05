import { z } from "zod";

export const VendorSchema = z.object({
  vendor_id: z.string(),
  tenant_id: z.string(),
  vendor_name: z.string(),
  tax_id: z.string().nullable(),
  email: z.string().nullable(),
  phone: z.string().nullable(),
  address: z.string().nullable(),
  payment_terms: z.string().nullable(),
  status: z.enum(["ACTIVE", "INACTIVE", "PENDING"]),
  created_at: z.string(),
  updated_at: z.string(),
});
export type Vendor = z.infer<typeof VendorSchema>;

export const VendorListResponseSchema = z.object({
  items: z.array(VendorSchema),
  count: z.number(),
  next_cursor: z.string().nullable(),
});
export type VendorListResponse = z.infer<typeof VendorListResponseSchema>;

export const CreateVendorSchema = z.object({
  vendor_name: z.string().min(2, "Vendor name must be at least 2 characters"),
  tax_id: z.string().optional(),
  email: z.string().email("Invalid email address").optional().or(z.literal("")),
  phone: z.string().optional(),
  address: z.string().optional(),
  payment_terms: z.string().optional(),
});
export type CreateVendorInput = z.infer<typeof CreateVendorSchema>;
