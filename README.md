# InvoiceIQ

**Autonomous Accounts Payable Invoice Processing Agent**

> Transform invoice processing from $35/invoice (manual) to $0.05/invoice (AI-powered) with 94%+ extraction accuracy and full audit trail.

[![CI](https://github.com/priyanshuagarkar/invoiceiq/actions/workflows/ci.yml/badge.svg)](https://github.com/priyanshuagarkar/invoiceiq/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688.svg)](https://fastapi.tiangolo.com)
[![LangGraph](https://img.shields.io/badge/LangGraph-0.2-orange.svg)](https://langchain-ai.github.io/langgraph/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## What It Does

InvoiceIQ is a production-grade AI agent that automates the full accounts payable invoice lifecycle:

1. **Ingest** — Upload PDF/image invoices via drag-and-drop or email
2. **Extract** — AWS Textract OCR + Claude 3.5 Sonnet extracts 12+ structured fields
3. **Validate** — Business rules + vendor master + PO 3-way match
4. **Route** — Deterministic approval routing ($0–$500 auto, $500–$5K manager, $5K+ CFO)
5. **Approve** — Human-in-loop via Step Functions (72h SLA with escalation)
6. **Process** — ERP webhook write + complete audit trail

---

## Architecture

```
Invoice PDF → S3 → EventBridge → SQS → LangGraph Pipeline
                                           │
              ┌──────────────────────────────┤
              ↓                              ↓
         Auto-Approve                  Human Review
         (≤$500)                    (Step Functions)
              │                              │
              └──────────┬───────────────────┘
                         ↓
                    ERP Writer → DynamoDB (PROCESSED)
```

**Full system design:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend API | FastAPI 0.115, Python 3.12 |
| AI Orchestration | LangGraph 0.2, LangChain 0.3 |
| LLM | Amazon Bedrock (Claude 3.5 Sonnet) |
| OCR | AWS Textract AnalyzeExpense |
| Embeddings | Amazon Bedrock Titan Embeddings V2 |
| Vector Search | OpenSearch Serverless (hybrid BM25 + k-NN) |
| Database | Amazon DynamoDB (5 tables, PAY_PER_REQUEST) |
| Storage | Amazon S3 |
| Queue | Amazon SQS + DLQ |
| Approval Workflow | AWS Step Functions (wait-for-task-token) |
| Notifications | Amazon SNS |
| Infrastructure | Terraform |
| Frontend | Next.js 14, TypeScript, Tailwind CSS, shadcn/ui |
| Auth | Amazon Cognito + JWT |

---

## Quick Start (Local Development)

**Prerequisites:** Docker Desktop, Python 3.12, AWS CLI (optional)

```bash
# 1. Clone and configure
git clone https://github.com/your-username/invoiceiq.git
cd invoiceiq
cp .env.example .env          # Edit if needed (defaults work out of the box)

# 2. Start all services (API + Worker + LocalStack)
docker-compose up --build

# 3. Verify
curl http://localhost:8000/health
# {"status":"healthy","version":"1.0.0","environment":"development"}

# 4. Open API docs
open http://localhost:8000/docs
```

**Run tests:**

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest tests/unit/ -v
```

---

## AWS Deployment

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for the complete Terraform deployment guide.

```bash
cd infrastructure/terraform
terraform workspace new dev
terraform init
terraform plan -var="environment=dev"
terraform apply -var="environment=dev"
```

---

## Project Structure

```
invoiceiq/
├── app/                    # FastAPI application (API → Service → Repository)
│   ├── api/v1/             # Route handlers (thin — no business logic)
│   ├── core/               # Config, exceptions, logging, DI
│   ├── middleware/         # Correlation ID, auth, request logging
│   ├── services/           # Business logic
│   ├── repositories/       # Data access (DynamoDB, S3)
│   └── workers/            # SQS consumer, LangGraph trigger
├── ai/                     # AI pipeline (LangGraph, agents, RAG)
│   ├── graph/              # LangGraph graph definition and state
│   ├── nodes/              # Individual agent nodes
│   ├── clients/            # Bedrock, Textract, OpenSearch singletons
│   ├── rag/                # Retriever, embedder, re-ranker
│   └── prompts/            # Versioned prompt files (*.md)
├── infrastructure/         # Terraform modules
│   └── terraform/
├── tests/
│   ├── unit/               # Unit tests (mocked AWS)
│   ├── integration/        # Integration tests (LocalStack)
│   └── evaluation/         # AI extraction accuracy evaluation
└── docs/                   # Architecture, setup, deployment, API reference
```

---

## Milestones

| # | Milestone | Status |
|---|-----------|--------|
| 0 | Project Foundation & Infrastructure | ✅ Complete |
| 1 | Document Ingestion Pipeline | ✅ Complete |
| 2 | AI Extraction Core | ✅ Complete |
| 3 | RAG & Intelligence Layer | ✅ Complete |
| 4 | Approval Workflow & Human-in-Loop | ✅ Complete |
| 5 | Complete FastAPI Backend | ✅ Complete |
| 6 | React Frontend | ✅ Complete |
| 7 | Observability, Security & Hardening | ✅ Complete |
| 8 | Testing, Evaluation & OSS Launch | 🔄 In Progress |

---

## License

MIT License — see [LICENSE](LICENSE) for details.

---

## Author

**Priyanshu Agarkar** — AI/ML Engineer

[GitHub](https://github.com/priyanshuagarkar) · [LinkedIn](https://linkedin.com/in/priyanshuagarkar)
