"""Pure deterministic validation engine for VoxFuture DEV-04.

Zero LLM calls. Enforces:
- Consent & essential identity fields block progression.
- Evidence conflicts take precedence over missing information.
- Missing/pending documents do NOT block confirmation for DOCUMENT_ASSISTANCE.
- Never claims certificate authenticity or determines hiring eligibility.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from app.models.intake import CandidateIntakeDraft
from app.models.validation import (
    POLICY_VERSION,
    EvidenceConflict,
    ValidationIssue,
    ValidationReport,
)

_PLACEHOLDER_NAMES = {
    "unknown",
    "test",
    "na",
    "n/a",
    "none",
    "null",
    "anonymous",
}


def detect_evidence_conflicts(
    draft: CandidateIntakeDraft,
    declared_conflicts: list[dict[str, object]] | None = None,
    current_year: int | None = None,
) -> list[EvidenceConflict]:
    """Detect deterministic contradictions in candidate intake evidence."""
    if current_year is None:
        current_year = datetime.now(timezone.utc).year

    conflicts: list[EvidenceConflict] = []

    # 1. Explicit upstream conflict flags (e.g., voice vs document mismatch).
    if declared_conflicts:
        for item in declared_conflicts:
            conflicts.append(
                EvidenceConflict(
                    field=str(item.get("field", "evidence")),
                    code=str(item.get("code", "EVIDENCE_MISMATCH")),
                    description=str(
                        item.get(
                            "description",
                            "Conflicting information detected across submitted evidence.",
                        )
                    ),
                    sources=[str(s) for s in item.get("sources", ["voice_agent", "document"])],  # type: ignore[union-attr]
                )
            )

    # 2. Future completion year while claiming certificate is already available.
    if (
        draft.completion_year is not None
        and draft.completion_year > current_year
        and draft.certificate_availability == "yes"
    ):
        conflicts.append(
            EvidenceConflict(
                field="completion_year",
                code="FUTURE_YEAR_WITH_CERTIFICATE",
                description=(
                    f"Completion year {draft.completion_year} is in the future, "
                    "but certificate is marked available."
                ),
                sources=["candidate_intake"],
            )
        )

    # 3. Correction notes indicating unresolved contradiction (if flagged).
    if getattr(draft, "evidence_conflict_flag", False) and not declared_conflicts:
        conflicts.append(
            EvidenceConflict(
                field="credential_evidence",
                code="CONFLICT_FLAGGED",
                description="Unresolved discrepancy flagged for credential review.",
                sources=["intake_review"],
            )
        )

    return conflicts


def validate_intake_draft(
    draft: CandidateIntakeDraft,
    declared_conflicts: list[dict[str, object]] | None = None,
    current_year: int | None = None,
) -> ValidationReport:
    """Validate a candidate intake draft deterministically."""
    if current_year is None:
        current_year = datetime.now(timezone.utc).year

    issues: list[ValidationIssue] = []
    missing_identity_fields: list[str] = []
    missing_document_fields: list[str] = []

    conflicts = detect_evidence_conflicts(
        draft,
        declared_conflicts=declared_conflicts,
        current_year=current_year,
    )

    # 1. Explicit consent is a hard blocking prerequisite.
    if not draft.consent_status.granted:
        missing_identity_fields.append("consent_status")
        issues.append(
            ValidationIssue(
                field="consent_status",
                code="CONSENT_REQUIRED",
                severity="error",
                message="Explicit candidate consent is required before proceeding.",
                message_hi="आगे बढ़ने से पहले उम्मीदवार की स्पष्ट सहमति आवश्यक है।",
            )
        )

    # 2. Essential identity info: candidate_name.
    name = (draft.candidate_name or "").strip()
    if not name:
        missing_identity_fields.append("candidate_name")
        issues.append(
            ValidationIssue(
                field="candidate_name",
                code="NAME_MISSING",
                severity="error",
                message="Candidate name is required.",
                message_hi="उम्मीदवार का नाम आवश्यक है।",
            )
        )
    elif len(name) < 2 or name.lower() in _PLACEHOLDER_NAMES:
        missing_identity_fields.append("candidate_name")
        issues.append(
            ValidationIssue(
                field="candidate_name",
                code="NAME_INVALID",
                severity="error",
                message="Please provide a valid candidate name (at least 2 characters).",
                message_hi="कृपया कम से कम 2 अक्षरों का वैध नाम दर्ज करें।",
            )
        )
    elif re.search(r"\d{4,}", name):
        issues.append(
            ValidationIssue(
                field="candidate_name",
                code="NAME_CONTAINS_LONG_DIGITS",
                severity="warning",
                message="Candidate name contains unexpected digits; avoid entering ID numbers.",
                message_hi="नाम में असामान्य अंक हैं; कृपया पहचान संख्या न डालें।",
            )
        )

    # 3. Qualification (essential intake identity field).
    qualification = (draft.qualification or "").strip()
    if not qualification or len(qualification) < 2:
        missing_identity_fields.append("qualification")
        issues.append(
            ValidationIssue(
                field="qualification",
                code="QUALIFICATION_MISSING",
                severity="error",
                message="Qualification is required (e.g., ITI, Diploma, 12th Pass).",
                message_hi="योग्यता आवश्यक है (जैसे ITI, Diploma, 12th Pass)।",
            )
        )

    # 4. Trade or specialization.
    trade = (draft.trade_or_specialization or "").strip()
    if not trade or len(trade) < 2:
        missing_identity_fields.append("trade_or_specialization")
        issues.append(
            ValidationIssue(
                field="trade_or_specialization",
                code="TRADE_MISSING",
                severity="error",
                message="Trade or specialization is required (e.g., Electrician, Fitter, COPA).",
                message_hi="ट्रेड या स्पेशलाइज़ेशन आवश्यक है (जैसे Electrician, Fitter, COPA)।",
            )
        )

    # 5. Completion year (optional for document assistance if unknown, validated when set).
    if draft.completion_year is None:
        missing_document_fields.append("completion_year")
        issues.append(
            ValidationIssue(
                field="completion_year",
                code="COMPLETION_YEAR_MISSING",
                severity="warning",
                message="Completion year not provided; may be routed for document assistance.",
                message_hi="उत्तीर्ण वर्ष उपलब्ध नहीं है; दस्तावेज़ सहायता हेतु भेजा जा सकता है।",
            )
        )
    elif draft.completion_year < 1970 or draft.completion_year > 2030:
        issues.append(
            ValidationIssue(
                field="completion_year",
                code="COMPLETION_YEAR_OUT_OF_RANGE",
                severity="error",
                message="Completion year must be between 1970 and 2030.",
                message_hi="उत्तीर्ण वर्ष 1970 से 2030 के बीच होना चाहिए।",
            )
        )

    # 6. Certificate availability — missing/pending/no permits DOCUMENT_ASSISTANCE!
    if draft.certificate_availability in {"unknown", "no", "pending"}:
        missing_document_fields.append("certificate_availability")
        issues.append(
            ValidationIssue(
                field="certificate_availability",
                code=f"CERTIFICATE_{draft.certificate_availability.upper()}",
                severity="warning",
                message=(
                    "Course certificate is missing or pending. Candidate may still confirm "
                    "a DOCUMENT_ASSISTANCE referral."
                ),
                message_hi=(
                    "कोर्स प्रमाणपत्र अनुपलब्ध या पेंडिंग है। उम्मीदवार दस्तावेज़ सहायता "
                    "(DOCUMENT_ASSISTANCE) के लिए पुष्टि कर सकते हैं।"
                ),
            )
        )

    # 7. Evidence conflicts — surfaced prominently, non-blocking for referral to CREDENTIAL_REVIEW.
    for conflict in conflicts:
        issues.append(
            ValidationIssue(
                field=conflict.field,
                code=conflict.code,
                severity="warning",
                message=f"Evidence conflict detected: {conflict.description} Routed for CREDENTIAL_REVIEW.",
                message_hi=f"साक्ष्य विरोधाभास पाया गया: {conflict.description} इसे CREDENTIAL_REVIEW के लिए भेजा जाएगा।",
            )
        )

    has_blocking_errors = any(issue.severity == "error" for issue in issues)
    return ValidationReport(
        is_valid=not has_blocking_errors,
        ready_for_confirmation=not has_blocking_errors,
        has_conflicts=len(conflicts) > 0,
        missing_identity_fields=missing_identity_fields,
        missing_document_fields=missing_document_fields,
        conflicts=conflicts,
        issues=issues,
        rules_version=POLICY_VERSION,
    )
