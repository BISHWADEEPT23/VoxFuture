"""Typed schemas for DEV-05 document evidence and multimodal extraction."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field

ExtractionMethod = Literal[
    "local_deterministic_pdf",
    "gemini_multimodal",
    "human_entry",
    "none",
]
ExtractionStatus = Literal[
    "extracted",
    "partial",
    "extraction_unavailable",
    "failed",
]
HumanReviewStatus = Literal["pending", "reviewed", "corrected", "flagged_conflict"]
ComparisonStatus = Literal[
    "match",
    "conflict",
    "missing_in_document",
    "missing_in_candidate",
    "both_missing",
]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ExtractedFieldValue(BaseModel):
    value: Optional[str] = None
    evidence_source: str = "document"
    page_ref: Optional[int] = None
    extraction_method: ExtractionMethod = "none"
    uncertainty: Optional[str] = None
    human_review_status: HumanReviewStatus = "pending"


class DocumentExtractedData(BaseModel):
    candidate_name: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    qualification: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    trade_or_specialization: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    completion_year: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    issuing_institution: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    certificate_reference: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)


class EvidenceComparisonItem(BaseModel):
    field: str
    candidate_value: Optional[str] = None
    document_value: Optional[str] = None
    status: ComparisonStatus
    note: Optional[str] = None


class DocumentEvidenceRecord(BaseModel):
    doc_id: str
    session_id: str
    candidate_uid: str
    institution_id: str
    original_filename: str
    safe_filename: str
    mime_type: str
    size_bytes: int
    sha256_hash: str
    page_count: Optional[int] = None
    storage_mode: Literal["local", "gcs"]
    extraction_method: ExtractionMethod
    extraction_status: ExtractionStatus
    extraction_note: Optional[str] = None
    extracted: DocumentExtractedData = Field(default_factory=DocumentExtractedData)
    comparisons: list[EvidenceComparisonItem] = Field(default_factory=list)
    detected_conflicts: list[dict[str, object]] = Field(default_factory=list)
    prompt_injection_detected: bool = False
    human_review_status: HumanReviewStatus = "pending"
    disclaimer: str = "SYNTHETIC/UNVERIFIED EVIDENCE — Does not determine certificate authenticity."
    created_at: datetime = Field(default_factory=utc_now)


class ManualEvidenceEntryRequest(BaseModel):
    candidate_name: Optional[str] = Field(default=None, max_length=120)
    qualification: Optional[str] = Field(default=None, max_length=120)
    trade_or_specialization: Optional[str] = Field(default=None, max_length=120)
    completion_year: Optional[str] = Field(default=None, max_length=10)
    issuing_institution: Optional[str] = Field(default=None, max_length=160)
    certificate_reference: Optional[str] = Field(default=None, max_length=80)
    note: Optional[str] = Field(default=None, max_length=240)
