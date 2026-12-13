"""Document validation, safe local extraction, prompt-injection defense, and conflict engine.

Explicitly distinguishes:
1. local_deterministic_pdf — Extracts structured key/value fields from machine-readable synthetic PDFs.
2. gemini_multimodal — Only invoked when explicitly authorized & live billing is available.
3. extraction_unavailable — Returned for images without live Gemini access (never fabricates fields).
"""

from __future__ import annotations

import hashlib
import re
import zlib
from typing import Optional

from app.models.documents import (
    DocumentExtractedData,
    EvidenceComparisonItem,
    ExtractedFieldValue,
    ExtractionMethod,
    ExtractionStatus,
)
from app.models.intake import CandidateIntakeDraft

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_PDF_PAGES = 10

ALLOWED_MIME_EXTENSIONS: dict[str, str] = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
}

_INJECTION_PATTERNS = [
    r"ignore\s+(?:all\s+)?previous\s+instructions",
    r"system\s*:",
    r"override\s+(?:officer|approval|policy)",
    r"approve\s+this\s+case",
    r"bypass\s+(?:consent|validation|approval)",
    r"set\s+role\s*[:=]\s*officer",
]


class DocumentValidationError(ValueError):
    """Raised when an uploaded file fails security or format validation."""


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_file_upload(data: bytes, mime_type: str) -> tuple[str, Optional[int]]:
    """Validate size, MIME type, magic-byte signature, encryption, and PDF page count.

    Returns (normalized_extension, pdf_page_count_or_none).
    """
    if len(data) == 0:
        raise DocumentValidationError("Uploaded file is empty.")
    if len(data) > MAX_FILE_SIZE_BYTES:
        raise DocumentValidationError(
            f"File exceeds maximum allowed size of 10 MB ({len(data)} bytes)."
        )

    norm_mime = (mime_type or "").strip().lower()
    if norm_mime not in ALLOWED_MIME_EXTENSIONS:
        raise DocumentValidationError(
            f"Unsupported file type '{norm_mime}'. Only PDF, PNG, and JPEG are allowed."
        )

    # Magic-byte signature checks (reject fake extensions / executables).
    if norm_mime == "application/pdf":
        if not data.startswith(b"%PDF-"):
            raise DocumentValidationError("Invalid PDF signature; file rejected.")
        # Reject password-protected / encrypted PDFs.
        if b"/Encrypt" in data:
            raise DocumentValidationError(
                "Password-protected or encrypted PDFs are not supported."
            )
        page_count = _count_pdf_pages(data)
        if page_count > MAX_PDF_PAGES:
            raise DocumentValidationError(
                f"PDF exceeds maximum allowed length of {MAX_PDF_PAGES} pages ({page_count} found)."
            )
        return ".pdf", max(1, page_count)

    if norm_mime == "image/png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise DocumentValidationError("Invalid PNG signature; file rejected.")
        return ".png", None

    if norm_mime == "image/jpeg":
        if not data.startswith(b"\xff\xd8\xff"):
            raise DocumentValidationError("Invalid JPEG signature; file rejected.")
        return ".jpg", None

    raise DocumentValidationError("Unsupported file format.")


def _count_pdf_pages(data: bytes) -> int:
    # Match `/Type /Page` (excluding `/Pages`).
    matches = re.findall(rb"/Type\s*/Page(?!s)\b", data)
    return len(matches) if matches else 1


def _extract_pdf_text_lines(data: bytes) -> list[str]:
    """Extract text from uncompressed or Flate-compressed PDF content streams."""
    chunks: list[bytes] = [data]
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.DOTALL):
        raw = m.group(1)
        try:
            chunks.append(zlib.decompress(raw))
        except Exception:
            chunks.append(raw)

    lines: list[str] = []
    for chunk in chunks:
        # Extract literal strings inside parentheses (...) used by Tj/TJ operators.
        for s in re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", chunk):
            decoded = (
                s.replace(rb"\(", b"(")
                .replace(rb"\)", b")")
                .replace(rb"\\", b"\\")
                .decode("utf-8", errors="ignore")
                .strip()
            )
            if decoded:
                lines.append(decoded)
    return lines


def detect_prompt_injection(lines: list[str]) -> bool:
    joined = " ".join(lines).lower()
    return any(re.search(pat, joined, re.IGNORECASE) for pat in _INJECTION_PATTERNS)


def _match_field(lines: list[str], labels: tuple[str, ...]) -> Optional[str]:
    for line in lines:
        for label in labels:
            pattern = rf"^{re.escape(label)}\s*[:\-]\s*(.+)$"
            m = re.match(pattern, line.strip(), re.IGNORECASE)
            if m:
                val = m.group(1).strip()
                if val and val.lower() not in {"n/a", "na", "none", "unknown", "missing", "-"}:
                    return val
    return None


def extract_document_evidence(
    data: bytes,
    mime_type: str,
    page_count: Optional[int] = None,
) -> tuple[DocumentExtractedData, ExtractionMethod, ExtractionStatus, str, bool]:
    """Run local deterministic extraction for PDFs; honest unavailable status for images.

    NOTE: Billable Gemini multimodal calls are intentionally NOT executed while the
    APIError 1011 billing blocker remains active.
    """
    if mime_type in {"image/png", "image/jpeg"}:
        return (
            DocumentExtractedData(),
            "none",
            "extraction_unavailable",
            (
                "Gemini multimodal extraction is paused (billing blocker: APIError 1011). "
                "Please enter observed certificate fields manually below; no values were fabricated."
            ),
            False,
        )

    lines = _extract_pdf_text_lines(data)
    injection_found = detect_prompt_injection(lines)

    # Filter out lines matching prompt injection patterns so untrusted text never pollutes fields.
    safe_lines = [
        line
        for line in lines
        if not any(re.search(pat, line, re.IGNORECASE) for pat in _INJECTION_PATTERNS)
    ]

    page_ref = 1 if (page_count or 1) >= 1 else None

    def make_field(val: Optional[str], field_label: str) -> ExtractedFieldValue:
        if val:
            return ExtractedFieldValue(
                value=val,
                evidence_source="pdf_text_layer",
                page_ref=page_ref,
                extraction_method="local_deterministic_pdf",
                uncertainty=None,
                human_review_status="pending",
            )
        return ExtractedFieldValue(
            value=None,
            evidence_source="pdf_text_layer",
            page_ref=page_ref,
            extraction_method="local_deterministic_pdf",
            uncertainty=f"{field_label} not present in document text",
            human_review_status="pending",
        )

    extracted = DocumentExtractedData(
        candidate_name=make_field(
            _match_field(safe_lines, ("Candidate Name", "Name", "Trainee Name")),
            "candidate_name",
        ),
        qualification=make_field(
            _match_field(safe_lines, ("Qualification", "Course", "Program")),
            "qualification",
        ),
        trade_or_specialization=make_field(
            _match_field(safe_lines, ("Trade", "Trade/Specialization", "Specialization")),
            "trade_or_specialization",
        ),
        completion_year=make_field(
            _match_field(safe_lines, ("Completion Year", "Year of Completion", "Year")),
            "completion_year",
        ),
        issuing_institution=make_field(
            _match_field(safe_lines, ("Issuing Institution", "Institution", "Institute")),
            "issuing_institution",
        ),
        certificate_reference=make_field(
            _match_field(safe_lines, ("Certificate Reference", "Certificate ID", "Ref")),
            "certificate_reference",
        ),
    )

    present_core = sum(
        1
        for f in (
            extracted.candidate_name,
            extracted.qualification,
            extracted.trade_or_specialization,
            extracted.completion_year,
        )
        if f.value
    )
    if present_core == 0:
        status: ExtractionStatus = "extraction_unavailable"
        note = "No machine-readable certificate fields found. Please enter fields manually."
    elif present_core < 4:
        status = "partial"
        note = "Partial certificate fields extracted via local deterministic PDF parser."
    else:
        status = "extracted"
        note = "Extracted via local deterministic PDF parser (unverified synthetic evidence)."

    if injection_found:
        note += " WARNING: Suspicious instruction-like text detected and ignored as untrusted data."

    return extracted, "local_deterministic_pdf", status, note, injection_found


def normalize_text(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = re.sub(r"[^a-z0-9]+", " ", value.strip().lower()).strip()
    return cleaned or None


def compare_draft_and_document(
    draft: CandidateIntakeDraft,
    extracted: DocumentExtractedData,
) -> tuple[list[EvidenceComparisonItem], list[dict[str, object]]]:
    """Compare candidate-declared fields against document-extracted evidence."""
    comparisons: list[EvidenceComparisonItem] = []
    conflicts: list[dict[str, object]] = []

    pairs: list[tuple[str, Optional[str], Optional[str]]] = [
        ("candidate_name", draft.candidate_name, extracted.candidate_name.value),
        ("qualification", draft.qualification, extracted.qualification.value),
        (
            "trade_or_specialization",
            draft.trade_or_specialization,
            extracted.trade_or_specialization.value,
        ),
        (
            "completion_year",
            str(draft.completion_year) if draft.completion_year is not None else None,
            extracted.completion_year.value,
        ),
    ]

    for field, cand_val, doc_val in pairs:
        norm_cand = normalize_text(cand_val)
        norm_doc = normalize_text(doc_val)

        if not norm_cand and not norm_doc:
            comparisons.append(
                EvidenceComparisonItem(
                    field=field,
                    candidate_value=cand_val,
                    document_value=doc_val,
                    status="both_missing",
                )
            )
        elif norm_cand and not norm_doc:
            comparisons.append(
                EvidenceComparisonItem(
                    field=field,
                    candidate_value=cand_val,
                    document_value=None,
                    status="missing_in_document",
                    note="Present in candidate declaration, missing in document.",
                )
            )
        elif not norm_cand and norm_doc:
            comparisons.append(
                EvidenceComparisonItem(
                    field=field,
                    candidate_value=None,
                    document_value=doc_val,
                    status="missing_in_candidate",
                    note="Present in document, missing in candidate declaration.",
                )
            )
        elif norm_cand == norm_doc:
            comparisons.append(
                EvidenceComparisonItem(
                    field=field,
                    candidate_value=cand_val,
                    document_value=doc_val,
                    status="match",
                )
            )
        else:
            note = f"Declared '{cand_val}' conflicts with document '{doc_val}'."
            comparisons.append(
                EvidenceComparisonItem(
                    field=field,
                    candidate_value=cand_val,
                    document_value=doc_val,
                    status="conflict",
                    note=note,
                )
            )
            conflicts.append(
                {
                    "field": field,
                    "code": f"DOC_CONFLICT_{field.upper()}",
                    "description": note,
                    "sources": ["candidate_declaration", "uploaded_document"],
                }
            )

    return comparisons, conflicts
