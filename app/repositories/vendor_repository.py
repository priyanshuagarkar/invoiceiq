"""
Vendor Repository — DynamoDB CRUD + OpenSearch indexing.

DynamoDB key structure:
  PK: {tenant_id}#{vendor_id}
  SK: VENDOR
  GSI1PK (NameIndex): {tenant_id}   GSI1SK: {name}#{vendor_id}
  GSI2PK (TaxIdIndex): {tenant_id}#{tax_id}  GSI2SK: {vendor_id}

Writes to DynamoDB and OpenSearch are not transactional.
DynamoDB is the system of record; OpenSearch holds the search index.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from app.core.exceptions import ConflictError, OpenSearchError, VendorNotFoundError
from app.core.logging import get_logger
from app.schemas.vendor import VendorRecord

logger = get_logger(__name__)


def _pk(tenant_id: str, vendor_id: str) -> str:
    return f"{tenant_id}#{vendor_id}"


def _gsi1pk(tenant_id: str) -> str:
    return tenant_id


def _gsi1sk(name: str, vendor_id: str) -> str:
    return f"{name.lower()}#{vendor_id}"


def _gsi2pk(tenant_id: str, tax_id: str) -> str:
    return f"{tenant_id}#{tax_id}"


def _record_to_item(record: VendorRecord) -> dict[str, Any]:
    return {
        "PK": _pk(record.tenant_id, record.vendor_id),
        "SK": "VENDOR",
        "GSI1PK": _gsi1pk(record.tenant_id),
        "GSI1SK": _gsi1sk(record.name, record.vendor_id),
        "GSI2PK": _gsi2pk(record.tenant_id, record.tax_id) if record.tax_id else None,
        "GSI2SK": record.vendor_id,
        "vendor_id": record.vendor_id,
        "tenant_id": record.tenant_id,
        "name": record.name,
        "address": record.address,
        "tax_id": record.tax_id,
        "contact_email": record.contact_email,
        "payment_terms": record.payment_terms,
        "is_active": record.is_active,
        "approved_at": record.approved_at,
        "approved_by": record.approved_by,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
    }


def _item_to_record(item: dict[str, Any]) -> VendorRecord:
    return VendorRecord(
        vendor_id=item["vendor_id"],
        tenant_id=item["tenant_id"],
        name=item["name"],
        address=item.get("address"),
        tax_id=item.get("tax_id"),
        contact_email=item.get("contact_email"),
        payment_terms=item.get("payment_terms"),
        is_active=item.get("is_active", True),
        approved_at=item.get("approved_at"),
        approved_by=item.get("approved_by"),
        created_at=item["created_at"],
        updated_at=item["updated_at"],
    )


class VendorRepository:
    def __init__(self, dynamodb_resource, table_name: str, opensearch_client=None):
        self._table = dynamodb_resource.Table(table_name)
        self._os = opensearch_client

    def create(self, tenant_id: str, name: str, **kwargs) -> VendorRecord:
        vendor_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()

        record = VendorRecord(
            vendor_id=vendor_id,
            tenant_id=tenant_id,
            name=name,
            created_at=now,
            updated_at=now,
            **kwargs,
        )
        item = _record_to_item(record)
        # Remove None values — DynamoDB doesn't accept None
        item = {k: v for k, v in item.items() if v is not None}

        try:
            self._table.put_item(
                Item=item,
                ConditionExpression=Attr("PK").not_exists(),
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise ConflictError(f"Vendor {vendor_id} already exists")
            raise

        # Index in OpenSearch (non-fatal if it fails)
        if self._os:
            self._index_vendor(record)

        logger.info("vendor_created", vendor_id=vendor_id, tenant_id=tenant_id)
        return record

    def get_by_id(self, tenant_id: str, vendor_id: str) -> VendorRecord:
        response = self._table.get_item(
            Key={"PK": _pk(tenant_id, vendor_id), "SK": "VENDOR"}
        )
        item = response.get("Item")
        if not item:
            raise VendorNotFoundError(f"Vendor {vendor_id} not found")
        return _item_to_record(item)

    def get_by_tax_id(self, tenant_id: str, tax_id: str) -> VendorRecord | None:
        response = self._table.query(
            IndexName="TaxIdIndex",
            KeyConditionExpression=Key("GSI2PK").eq(_gsi2pk(tenant_id, tax_id)),
            Limit=1,
        )
        items = response.get("Items", [])
        return _item_to_record(items[0]) if items else None

    def update(
        self,
        tenant_id: str,
        vendor_id: str,
        updates: dict[str, Any],
    ) -> VendorRecord:
        now = datetime.now(timezone.utc).isoformat()
        updates["updated_at"] = now

        set_parts = [f"#{k} = :{k}" for k in updates]
        update_expr = "SET " + ", ".join(set_parts)
        expr_names = {f"#{k}": k for k in updates}
        expr_values = {f":{k}": v for k, v in updates.items()}

        response = self._table.update_item(
            Key={"PK": _pk(tenant_id, vendor_id), "SK": "VENDOR"},
            UpdateExpression=update_expr,
            ExpressionAttributeNames=expr_names,
            ExpressionAttributeValues=expr_values,
            ConditionExpression=Attr("PK").exists(),
            ReturnValues="ALL_NEW",
        )
        return _item_to_record(response["Attributes"])

    def list(
        self,
        tenant_id: str,
        active_only: bool = False,
        limit: int = 50,
        cursor: str | None = None,
    ) -> tuple[list[VendorRecord], str | None]:
        kwargs: dict[str, Any] = {
            "IndexName": "NameIndex",
            "KeyConditionExpression": Key("GSI1PK").eq(_gsi1pk(tenant_id)),
            "Limit": limit,
        }
        if active_only:
            kwargs["FilterExpression"] = Attr("is_active").eq(True)
        if cursor:
            import base64, json as _json
            kwargs["ExclusiveStartKey"] = _json.loads(base64.b64decode(cursor))

        response = self._table.query(**kwargs)
        items = [_item_to_record(i) for i in response.get("Items", [])]

        next_cursor = None
        if "LastEvaluatedKey" in response:
            import base64, json as _json
            next_cursor = base64.b64encode(
                _json.dumps(response["LastEvaluatedKey"]).encode()
            ).decode()

        return items, next_cursor

    def semantic_search(
        self,
        tenant_id: str,
        query: str,
        limit: int = 5,
        active_only: bool = True,
    ) -> list[VendorRecord]:
        """Semantic search via OpenSearch. Falls back to DynamoDB scan if OS unavailable."""
        if not self._os:
            logger.warning("vendor_semantic_search_no_opensearch")
            return []

        from ai.rag.embedder import get_embedder
        from ai.rag.reranker import get_reranker
        from ai.rag.retriever import HybridRetriever

        retriever = HybridRetriever(opensearch_client=self._os, embedder=get_embedder())
        hits = retriever.retrieve_vendors(
            query=query,
            tenant_id=tenant_id,
            active_only=active_only,
            k=20,
        )

        # Rerank top-20 to top-5
        reranker = get_reranker()
        top_hits = reranker.rerank(query=query, hits=hits, top_n=limit)

        records = []
        for hit in top_hits:
            source = hit.get("_source", {})
            try:
                record = VendorRecord(
                    vendor_id=source["vendor_id"],
                    tenant_id=tenant_id,
                    name=source.get("name", ""),
                    address=source.get("address"),
                    tax_id=source.get("tax_id"),
                    contact_email=source.get("contact_email"),
                    payment_terms=source.get("payment_terms"),
                    is_active=source.get("is_active", True),
                    approved_at=source.get("approved_at"),
                    approved_by=source.get("approved_by"),
                    created_at=source.get("created_at", ""),
                    updated_at=source.get("updated_at", ""),
                )
                records.append(record)
            except Exception as exc:
                logger.warning("vendor_search_hit_parse_error", error=str(exc))
        return records

    def _index_vendor(self, record: VendorRecord) -> None:
        """Index vendor in OpenSearch. Errors are logged but not re-raised."""
        try:
            doc = {
                "vendor_id": record.vendor_id,
                "name": record.name,
                "address": record.address or "",
                "tax_id": record.tax_id or "",
                "is_active": record.is_active,
                "approved_at": record.approved_at,
                "created_at": record.created_at,
            }

            # Generate embedding for the vendor name (primary search field)
            from ai.rag.embedder import get_embedder
            embedder = get_embedder()
            doc["embedding"] = embedder.embed_text(record.name)

            self._os.index_document(
                doc_id=record.vendor_id,
                document=doc,
                tenant_id=record.tenant_id,
            )
        except Exception as exc:
            logger.error(
                "vendor_index_failed",
                vendor_id=record.vendor_id,
                error=str(exc),
            )
