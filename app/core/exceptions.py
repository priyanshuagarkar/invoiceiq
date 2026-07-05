from __future__ import annotations

from http import HTTPStatus


class ApplicationError(Exception):
    """Root exception for all InvoiceIQ domain errors."""

    status_code: int = HTTPStatus.INTERNAL_SERVER_ERROR
    error_code: str = "INTERNAL_ERROR"

    def __init__(self, message: str, *, details: list[str] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or []

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(message={self.message!r})"


# ── Validation Errors (400) ────────────────────────────────────────────────────


class ValidationError(ApplicationError):
    status_code = HTTPStatus.UNPROCESSABLE_ENTITY
    error_code = "VALIDATION_ERROR"


class InvoiceSchemaError(ValidationError):
    error_code = "INVOICE_SCHEMA_ERROR"


class BusinessRuleError(ValidationError):
    status_code = HTTPStatus.BAD_REQUEST
    error_code = "BUSINESS_RULE_ERROR"


class UnsupportedFileTypeError(ValidationError):
    status_code = HTTPStatus.BAD_REQUEST
    error_code = "UNSUPPORTED_FILE_TYPE"


class FileTooLargeError(ValidationError):
    status_code = HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    error_code = "FILE_TOO_LARGE"


# ── Resource Errors (404 / 409) ────────────────────────────────────────────────


class ResourceError(ApplicationError):
    status_code = HTTPStatus.NOT_FOUND
    error_code = "RESOURCE_NOT_FOUND"


class InvoiceNotFoundError(ResourceError):
    error_code = "INVOICE_NOT_FOUND"


class VendorNotFoundError(ResourceError):
    error_code = "VENDOR_NOT_FOUND"


class PONotFoundError(ResourceError):
    error_code = "PO_NOT_FOUND"


class ApprovalNotFoundError(ResourceError):
    error_code = "APPROVAL_NOT_FOUND"


class ConflictError(ApplicationError):
    status_code = HTTPStatus.CONFLICT
    error_code = "CONFLICT"


class DuplicateInvoiceError(ConflictError):
    error_code = "DUPLICATE_INVOICE"


class InvalidStateTransitionError(ConflictError):
    error_code = "INVALID_STATE_TRANSITION"


# ── Authorization Errors (401 / 403) ─────────────────────────────────────────


class AuthenticationError(ApplicationError):
    status_code = HTTPStatus.UNAUTHORIZED
    error_code = "AUTHENTICATION_REQUIRED"


class AuthorizationError(ApplicationError):
    status_code = HTTPStatus.FORBIDDEN
    error_code = "ACCESS_DENIED"


class InsufficientApprovalPermissionError(AuthorizationError):
    error_code = "INSUFFICIENT_APPROVAL_PERMISSION"


class TenantIsolationError(AuthorizationError):
    error_code = "TENANT_ISOLATION_VIOLATION"


# ── Processing Errors (500 / 502) ─────────────────────────────────────────────


class ProcessingError(ApplicationError):
    status_code = HTTPStatus.INTERNAL_SERVER_ERROR
    error_code = "PROCESSING_ERROR"


class OCRExtractionError(ProcessingError):
    error_code = "OCR_EXTRACTION_FAILED"


class LLMExtractionError(ProcessingError):
    error_code = "LLM_EXTRACTION_FAILED"


class DuplicateDetectionError(ProcessingError):
    error_code = "DUPLICATE_DETECTION_FAILED"


class POMatchingError(ProcessingError):
    error_code = "PO_MATCHING_FAILED"


class ERPWriteError(ProcessingError):
    error_code = "ERP_WRITE_FAILED"


# ── External Service Errors (502 / 503) ───────────────────────────────────────


class ExternalServiceError(ApplicationError):
    status_code = HTTPStatus.BAD_GATEWAY
    error_code = "EXTERNAL_SERVICE_ERROR"


class BedrockError(ExternalServiceError):
    error_code = "BEDROCK_ERROR"


class TextractError(ExternalServiceError):
    error_code = "TEXTRACT_ERROR"


class OpenSearchError(ExternalServiceError):
    error_code = "OPENSEARCH_ERROR"


class ServiceUnavailableError(ApplicationError):
    status_code = HTTPStatus.SERVICE_UNAVAILABLE
    error_code = "SERVICE_UNAVAILABLE"
