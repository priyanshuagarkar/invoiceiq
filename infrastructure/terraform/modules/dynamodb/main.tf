# ── Invoices Table ─────────────────────────────────────────────────────────────
# PK: tenant_id#invoice_id  |  SK: INVOICE

resource "aws_dynamodb_table" "invoices" {
  name         = "${var.prefix}-invoices"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "PK"
  range_key    = "SK"

  attribute {
    name = "PK"
    type = "S"
  }
  attribute {
    name = "SK"
    type = "S"
  }
  # GSI1: StatusIndex — tenant_id#status / submitted_at
  attribute {
    name = "GSI1PK"
    type = "S"
  }
  attribute {
    name = "GSI1SK"
    type = "S"
  }
  # GSI2: VendorIndex — tenant_id#vendor_id / submitted_at
  attribute {
    name = "GSI2PK"
    type = "S"
  }
  attribute {
    name = "GSI2SK"
    type = "S"
  }
  # GSI3: PendingApprovalIndex — tenant_id#approver_id / priority#submitted_at
  attribute {
    name = "GSI3PK"
    type = "S"
  }
  attribute {
    name = "GSI3SK"
    type = "S"
  }

  global_secondary_index {
    name            = "StatusIndex"
    hash_key        = "GSI1PK"
    range_key       = "GSI1SK"
    projection_type = "ALL"
  }

  global_secondary_index {
    name            = "VendorIndex"
    hash_key        = "GSI2PK"
    range_key       = "GSI2SK"
    projection_type = "KEYS_ONLY"
  }

  global_secondary_index {
    name            = "PendingApprovalIndex"
    hash_key        = "GSI3PK"
    range_key       = "GSI3SK"
    projection_type = "ALL"
  }

  ttl {
    attribute_name = "ttl"
    enabled        = true
  }

  server_side_encryption {
    enabled = true
  }

  point_in_time_recovery {
    enabled = true
  }

  tags = {
    Table = "invoices"
  }
}

# ── Approvals Table ────────────────────────────────────────────────────────────
# PK: tenant_id#approval_id  |  SK: APPROVAL

resource "aws_dynamodb_table" "approvals" {
  name         = "${var.prefix}-approvals"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "PK"
  range_key    = "SK"

  attribute {
    name = "PK"
    type = "S"
  }
  attribute {
    name = "SK"
    type = "S"
  }
  # GSI1: InvoiceApprovalIndex — tenant_id#invoice_id / created_at
  attribute {
    name = "GSI1PK"
    type = "S"
  }
  attribute {
    name = "GSI1SK"
    type = "S"
  }
  # GSI2: ApproverQueueIndex — tenant_id#approver_id#status / priority#created_at
  attribute {
    name = "GSI2PK"
    type = "S"
  }
  attribute {
    name = "GSI2SK"
    type = "S"
  }

  global_secondary_index {
    name            = "InvoiceApprovalIndex"
    hash_key        = "GSI1PK"
    range_key       = "GSI1SK"
    projection_type = "ALL"
  }

  global_secondary_index {
    name            = "ApproverQueueIndex"
    hash_key        = "GSI2PK"
    range_key       = "GSI2SK"
    projection_type = "ALL"
  }

  ttl {
    attribute_name = "ttl"
    enabled        = true
  }

  server_side_encryption {
    enabled = true
  }

  point_in_time_recovery {
    enabled = true
  }

  tags = {
    Table = "approvals"
  }
}

# ── Vendors Table ──────────────────────────────────────────────────────────────
# PK: tenant_id#vendor_id  |  SK: VENDOR

resource "aws_dynamodb_table" "vendors" {
  name         = "${var.prefix}-vendors"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "PK"
  range_key    = "SK"

  attribute {
    name = "PK"
    type = "S"
  }
  attribute {
    name = "SK"
    type = "S"
  }
  # GSI1: TaxIdIndex — tenant_id#tax_id
  attribute {
    name = "GSI1PK"
    type = "S"
  }
  # GSI2: NameIndex — tenant_id#name_normalized
  attribute {
    name = "GSI2PK"
    type = "S"
  }

  global_secondary_index {
    name            = "TaxIdIndex"
    hash_key        = "GSI1PK"
    projection_type = "KEYS_ONLY"
  }

  global_secondary_index {
    name            = "NameIndex"
    hash_key        = "GSI2PK"
    projection_type = "KEYS_ONLY"
  }

  ttl {
    attribute_name = "ttl"
    enabled        = true
  }

  server_side_encryption {
    enabled = true
  }

  point_in_time_recovery {
    enabled = true
  }

  tags = {
    Table = "vendors"
  }
}

# ── Purchase Orders Table ──────────────────────────────────────────────────────
# PK: tenant_id#po_number  |  SK: PO

resource "aws_dynamodb_table" "pos" {
  name         = "${var.prefix}-pos"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "PK"
  range_key    = "SK"

  attribute {
    name = "PK"
    type = "S"
  }
  attribute {
    name = "SK"
    type = "S"
  }
  # GSI1: StatusIndex — tenant_id#status / created_at
  attribute {
    name = "GSI1PK"
    type = "S"
  }
  attribute {
    name = "GSI1SK"
    type = "S"
  }

  global_secondary_index {
    name            = "StatusIndex"
    hash_key        = "GSI1PK"
    range_key       = "GSI1SK"
    projection_type = "ALL"
  }

  ttl {
    attribute_name = "ttl"
    enabled        = true
  }

  server_side_encryption {
    enabled = true
  }

  point_in_time_recovery {
    enabled = true
  }

  tags = {
    Table = "pos"
  }
}

# ── Processing Events Table (append-only audit trail) ─────────────────────────
# PK: tenant_id#invoice_id  |  SK: timestamp#event_type

resource "aws_dynamodb_table" "events" {
  name         = "${var.prefix}-events"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "PK"
  range_key    = "SK"

  attribute {
    name = "PK"
    type = "S"
  }
  attribute {
    name = "SK"
    type = "S"
  }

  ttl {
    attribute_name = "ttl"
    enabled        = true
  }

  server_side_encryption {
    enabled = true
  }

  tags = {
    Table = "events"
  }
}
