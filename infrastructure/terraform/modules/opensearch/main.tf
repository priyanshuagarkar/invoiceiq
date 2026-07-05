# ── OpenSearch Serverless Collection ──────────────────────────────────────────

resource "aws_opensearchserverless_security_policy" "encryption" {
  name        = "${var.prefix}-enc"
  type        = "encryption"
  description = "AWS-owned KMS encryption for InvoiceIQ vector store."

  policy = jsonencode({
    Rules = [{
      ResourceType = "collection"
      Resource     = ["collection/${var.prefix}-vectors"]
    }]
    AWSOwnedKey = true
  })
}

resource "aws_opensearchserverless_security_policy" "network" {
  name        = "${var.prefix}-net"
  type        = "network"
  description = "Allow VPC or public access for InvoiceIQ collection."

  # Public endpoint — restrict to VPC in production via VpcEndpoint resource
  policy = jsonencode([{
    Rules = [
      {
        ResourceType = "collection"
        Resource     = ["collection/${var.prefix}-vectors"]
      },
      {
        ResourceType = "dashboard"
        Resource     = ["collection/${var.prefix}-vectors"]
      }
    ]
    AllowFromPublic = true
  }])
}

resource "aws_opensearchserverless_collection" "vectors" {
  name             = "${var.prefix}-vectors"
  type             = "VECTORSEARCH"
  standby_replicas = var.standby_replicas ? "ENABLED" : "DISABLED"
  description      = "InvoiceIQ hybrid (BM25 + k-NN) vector store for RAG and duplicate detection."

  depends_on = [
    aws_opensearchserverless_security_policy.encryption,
    aws_opensearchserverless_security_policy.network
  ]

  tags = {
    Purpose = "Vendor knowledge base + duplicate detection + historical invoice embeddings"
  }
}

# ── Data Access Policy ────────────────────────────────────────────────────────
# Grants the worker and API ECS task roles access to CRUD on all indices.
# The worker_task_role_arn is passed post-module creation; use a data source
# to avoid circular dependency. Module caller must pass principal ARNs.

resource "aws_opensearchserverless_access_policy" "data_access" {
  name        = "${var.prefix}-data-access"
  type        = "data"
  description = "ECS tasks can read and write all indices in the collection."

  policy = jsonencode([{
    Rules = [
      {
        ResourceType = "collection"
        Resource     = ["collection/${var.prefix}-vectors"]
        Permission = [
          "aoss:CreateCollectionItems",
          "aoss:DeleteCollectionItems",
          "aoss:UpdateCollectionItems",
          "aoss:DescribeCollectionItems"
        ]
      },
      {
        ResourceType = "index"
        Resource     = ["index/${var.prefix}-vectors/*"]
        Permission = [
          "aoss:CreateIndex",
          "aoss:DeleteIndex",
          "aoss:UpdateIndex",
          "aoss:DescribeIndex",
          "aoss:ReadDocument",
          "aoss:WriteDocument"
        ]
      }
    ]
    Principal = [
      "arn:aws:iam::${var.aws_account_id}:root"
    ]
  }])
}
