# ── Raw Invoice Documents ──────────────────────────────────────────────────────

resource "aws_s3_bucket" "invoices_raw" {
  bucket = "${var.prefix}-invoices-raw"

  tags = {
    Purpose = "Raw uploaded invoice PDFs and images"
  }
}

resource "aws_s3_bucket_versioning" "invoices_raw" {
  bucket = aws_s3_bucket.invoices_raw.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "invoices_raw" {
  bucket = aws_s3_bucket.invoices_raw.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "invoices_raw" {
  bucket                  = aws_s3_bucket.invoices_raw.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "invoices_raw" {
  bucket = aws_s3_bucket.invoices_raw.id

  rule {
    id     = "transition-to-ia"
    status = "Enabled"
    filter { prefix = "" }

    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }

    transition {
      days          = 365
      storage_class = "GLACIER"
    }
  }
}

# Deny non-TLS requests
resource "aws_s3_bucket_policy" "invoices_raw_deny_http" {
  bucket = aws_s3_bucket.invoices_raw.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyNonTLS"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource = [
        aws_s3_bucket.invoices_raw.arn,
        "${aws_s3_bucket.invoices_raw.arn}/*"
      ]
      Condition = {
        Bool = { "aws:SecureTransport" = "false" }
      }
    }]
  })
}

# ── Processed Invoice Documents ────────────────────────────────────────────────

resource "aws_s3_bucket" "invoices_processed" {
  bucket = "${var.prefix}-invoices-processed"

  tags = {
    Purpose = "Processed invoice data with extraction results"
  }
}

resource "aws_s3_bucket_versioning" "invoices_processed" {
  bucket = aws_s3_bucket.invoices_processed.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "invoices_processed" {
  bucket = aws_s3_bucket.invoices_processed.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "invoices_processed" {
  bucket                  = aws_s3_bucket.invoices_processed.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "invoices_processed" {
  bucket = aws_s3_bucket.invoices_processed.id

  rule {
    id     = "transition-to-ia"
    status = "Enabled"
    filter { prefix = "" }

    transition {
      days          = 90
      storage_class = "STANDARD_IA"
    }

    transition {
      days          = 365
      storage_class = "GLACIER"
    }
  }
}

resource "aws_s3_bucket_policy" "invoices_processed_deny_http" {
  bucket = aws_s3_bucket.invoices_processed.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyNonTLS"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource = [
        aws_s3_bucket.invoices_processed.arn,
        "${aws_s3_bucket.invoices_processed.arn}/*"
      ]
      Condition = {
        Bool = { "aws:SecureTransport" = "false" }
      }
    }]
  })
}

# ── Frontend SPA ───────────────────────────────────────────────────────────────

resource "aws_s3_bucket" "frontend_spa" {
  bucket = "${var.prefix}-frontend-spa"

  tags = {
    Purpose = "React SPA static assets served via CloudFront"
  }
}

resource "aws_s3_bucket_public_access_block" "frontend_spa" {
  bucket                  = aws_s3_bucket.frontend_spa.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "frontend_spa" {
  bucket = aws_s3_bucket.frontend_spa.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}
