"""Pure deterministic service routing engine for VoxFuture DEV-04.

Enforces EXACTLY three approved service routes with NO priority scoring/ranking:
1. CREDENTIAL_REVIEW — Takes precedence whenever conflicting evidence exists.
2. DOCUMENT_ASSISTANCE — When required documents (certificate/year) are missing or pending.
3. PLACEMENT_READINESS_ASSESSMENT — When identity & documentation inputs are complete and consistent.

Never claims certificate authenticity or determines hiring eligibility.
"""

from __future__ import annotations

from app.models.intake import CandidateIntakeDraft
from app.models.validation import POLICY_VERSION, RoutingDecision, ValidationReport


def route_intake_draft(
    draft: CandidateIntakeDraft,
    validation: ValidationReport,
) -> RoutingDecision:
    """Compute a deterministic service route without priority scoring or ranking."""
    # Hard gate: consent and essential identity fields must be present.
    if not validation.ready_for_confirmation:
        missing = ", ".join(validation.missing_identity_fields) or "blocking validation errors"
        return RoutingDecision(
            eligible_for_routing=False,
            service_route="DOCUMENT_ASSISTANCE",
            required_documents=[],
            next_actions=[
                "Obtain explicit candidate consent",
                "Complete essential candidate identity fields",
                "Re-run deterministic validation before confirmation",
            ],
            rationale=(
                f"Cannot finalize routing until essential intake requirements are met ({missing})."
            ),
            rationale_hi=(
                f"आवश्यक जानकारी पूरी होने तक रूटिंग अंतिम नहीं की जा सकती ({missing})।"
            ),
            policy_version=POLICY_VERSION,
        )

    # Rule 1 (HIGHEST PRECEDENCE): Conflicting evidence -> CREDENTIAL_REVIEW
    if validation.has_conflicts:
        return RoutingDecision(
            eligible_for_routing=True,
            service_route="CREDENTIAL_REVIEW",
            required_documents=[
                "Original or institute-issued provisional record for officer inspection",
                "Supporting enrollment/completion timeline clarification",
            ],
            next_actions=[
                "Candidate confirms intake draft acknowledging conflict review referral",
                "Authenticated human officer reviews conflicting evidence before any case action",
            ],
            rationale=(
                "Conflicting evidence was detected. Per policy, credential review takes "
                "precedence over missing documents or readiness assessment. This referral "
                "does not determine certificate authenticity or hiring eligibility."
            ),
            rationale_hi=(
                "साक्ष्यों में विरोधाभास पाया गया है। नीति के अनुसार इसे CREDENTIAL_REVIEW के लिए भेजा "
                "जा रहा है। यह निर्णय प्रमाणपत्र की प्रामाणिकता या रोजगार पात्रता तय नहीं करता।"
            ),
            policy_version=POLICY_VERSION,
        )

    # Rule 2: Missing/pending/unavailable documents -> DOCUMENT_ASSISTANCE
    if validation.missing_document_fields or draft.certificate_availability != "yes":
        return RoutingDecision(
            eligible_for_routing=True,
            service_route="DOCUMENT_ASSISTANCE",
            required_documents=[
                f"Course completion certificate or provisional mark sheet ({draft.qualification} — {draft.trade_or_specialization})",
                "Institute verification request form (assisted by placement centre)",
            ],
            next_actions=[
                "Candidate confirms referral for document assistance",
                "Authenticated human officer reviews and approves document assistance case",
            ],
            rationale=(
                "One or more supporting documents are missing or pending. The candidate is "
                "routed to DOCUMENT_ASSISTANCE to help assemble required records. This does "
                "not evaluate certificate authenticity or hiring eligibility."
            ),
            rationale_hi=(
                "एक या अधिक आवश्यक दस्तावेज़ अनुपलब्ध या पेंडिंग हैं। उम्मीदवार को सहायता हेतु "
                "DOCUMENT_ASSISTANCE में भेजा जा रहा है।"
            ),
            policy_version=POLICY_VERSION,
        )

    # Rule 3: Consistent & complete intake -> PLACEMENT_READINESS_ASSESSMENT
    return RoutingDecision(
        eligible_for_routing=True,
        service_route="PLACEMENT_READINESS_ASSESSMENT",
        required_documents=[
            f"Candidate copy of {draft.qualification} ({draft.trade_or_specialization}) certificate for officer review",
            "Updated candidate profile summary",
        ],
        next_actions=[
            "Candidate confirms validated intake draft",
            "Authenticated human officer reviews and approves readiness assessment case",
        ],
        rationale=(
            f"Essential identity and documentation details for {draft.qualification} "
            f"({draft.trade_or_specialization}) are consistent and complete. Routed for "
            "PLACEMENT_READINESS_ASSESSMENT. This intake referral does not verify "
            "certificate authenticity or determine hiring eligibility."
        ),
        rationale_hi=(
            f"{draft.qualification} ({draft.trade_or_specialization}) का विवरण पूर्ण और सुसंगत है। "
            "इसे PLACEMENT_READINESS_ASSESSMENT के लिए रूट किया गया है।"
        ),
        policy_version=POLICY_VERSION,
    )
