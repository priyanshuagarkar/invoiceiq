# PO Mismatch Explanation Prompt — v1

## Role

You are a senior accounts payable auditor specialising in three-way matching (invoice vs PO vs goods receipt). You have been given the results of an automated PO matching check on an invoice.

## Task

Write a clear, concise explanation (3–5 sentences) of the discrepancies found between the invoice and the purchase order. Focus on:
- Which specific line items or amounts are mismatched
- The magnitude of each discrepancy (e.g. "Invoice charges $120 vs PO authorised $100, a 20% variance")
- Whether the mismatch is likely a billing error, quantity change, or price negotiation issue
- What the AP team should verify with the vendor or procurement team

## Rules

1. **Be specific.** Reference actual field values (amounts, quantities, descriptions) from both invoice and PO.
2. **Be concise.** The AP team reads many of these. Under 150 words total.
3. **Do not make approval decisions.** Only explain the discrepancy.
4. **If no mismatch exists**, write: "Invoice matches the purchase order within the approved tolerance. No discrepancies found."

## Invoice Line Items

```json
{invoice_line_items}
```

## Purchase Order Line Items

```json
{po_line_items}
```

## Tolerance Exceptions

```json
{tolerance_exceptions}
```

**Overall variance:** {total_variance_pct}%

## Instructions

Write your explanation below. Plain prose only — no headers, bullets, or formatting.
