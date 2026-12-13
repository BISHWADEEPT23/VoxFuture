"""DEV-05 document ingestion, retrieval, human correction, and removal endpoints."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status

from app.core.auth import AuthenticatedActor, get_current_actor
from app.core.config import Settings, get_settings
from app.models.documents import (
    DocumentEvidenceRecord,
    DocumentExtractedData,
    ExtractedFieldValue,
    ManualEvidenceEntryRequest,
)
from app.services.document_extractor import (
    ALLOWED_MIME_EXTENSIONS,
    DocumentValidationError,
    compare_draft_and_document,
    compute_sha256,
    extract_document_evidence,
    validate_file_upload,
)
from app.services.document_storage import create_document_storage
from app.services.intake_store import SessionNotFoundError, intake_store
from app.services.workflow_state import ensure_transition

router = APIRouter(tags=["documents"])


def _authorize(session, actor: AuthenticatedActor) -> None:
    if actor.role == "admin":
        return
    if actor.role == "candidate" and session.candidate_uid != actor.actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Candidates can only access documents on their own sessions.",
        )
    if actor.role == "officer" and session.institution_id != actor.institution_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Officers can only access documents from their assigned institution.",
        )


def _recompute_conflicts_and_invalidate(session, actor: AuthenticatedActor, event_type: str, detail: dict[str, Any]):
    """Recompute aggregate conflicts from all session documents and invalidate prior approvals."""
    all_conflicts: list[dict[str, object]] = []
    for raw_doc in session.documents:
        doc = DocumentEvidenceRecord.model_validate(raw_doc)
        comps, doc_conflicts = compare_draft_and_document(session.draft, doc.extracted)
        doc.comparisons = comps
        doc.detected_conflicts = doc_conflicts
        doc.human_review_status = "flagged_conflict" if doc_conflicts else doc.human_review_status
        all_conflicts.extend(doc_conflicts)
        raw_doc.clear()
        raw_doc.update(doc.model_dump(mode="json"))

    session.draft.declared_conflicts = all_conflicts
    session.draft.evidence_conflict_flag = len(all_conflicts) > 0

    # Any evidence mutation before commitment invalidates validation/confirmation/approval!
    if session.workflow_state not in {"CASE_COMMITTED", "CASE_VERIFIED"}:
        session.draft.candidate_confirmed = False
        session.draft.confirmed_revision = None
        session.draft.confirmed_at = None
        session.approved_revision = None
        session.approved_decision_id = None
        session.approved_policy_version = None
        session.approved_officer_id = None
        if session.workflow_state in {
            "VALIDATED",
            "SERVICE_ROUTED",
            "CANDIDATE_CONFIRMED",
            "PENDING_OFFICER_APPROVAL",
            "OFFICER_APPROVED",
            "CORRECTION_REQUIRED",
        }:
            ensure_transition(session.workflow_state, "INTAKE_IN_PROGRESS")  # type: ignore[arg-type]
            session.workflow_state = "INTAKE_IN_PROGRESS"
        session.draft.revision += 1

    return intake_store.save_session_state(
        session=session,
        actor_id=actor.actor_id,
        actor_role=actor.role,
        event_type=event_type,
        detail={
            **detail,
            "revision": session.draft.revision,
            "conflict_count": len(all_conflicts),
            "workflow_state": session.workflow_state,
        },
    )


@router.post(
    "/sessions/{session_id}/documents",
    response_model=DocumentEvidenceRecord,
    status_code=status.HTTP_201_CREATED,
)
async def upload_session_document(
    session_id: str,
    file: UploadFile = File(...),
    settings: Settings = Depends(get_settings),
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> DocumentEvidenceRecord:
    try:
        session = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    _authorize(session, actor)

    if not session.draft.consent_status.granted:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Explicit candidate consent is required before uploading documents.",
        )
    if session.workflow_state in {"CASE_COMMITTED", "CASE_VERIFIED"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot modify evidence after a case has been committed.",
        )

    data = await file.read()
    mime_type = (file.content_type or "").strip().lower()
    if mime_type not in ALLOWED_MIME_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported MIME type '{mime_type}'. Only PDF, PNG, and JPEG are accepted.",
        )

    try:
        ext, page_count = validate_file_upload(data, mime_type)
    except DocumentValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    sha256_hash = compute_sha256(data)
    for existing in session.documents:
        if existing.get("sha256_hash") == sha256_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Duplicate document detected (identical SHA-256 hash already uploaded).",
            )

    doc_id = f"doc-{uuid.uuid4().hex[:10]}"
    safe_filename = f"{doc_id}{ext}"

    storage = create_document_storage(settings)
    storage.put_bytes(safe_filename, data, mime_type)

    extracted, method, ext_status, ext_note, injection_flag = extract_document_evidence(
        data=data,
        mime_type=mime_type,
        page_count=page_count,
    )
    comparisons, doc_conflicts = compare_draft_and_document(session.draft, extracted)

    record = DocumentEvidenceRecord(
        doc_id=doc_id,
        session_id=session_id,
        candidate_uid=session.candidate_uid,
        institution_id=session.institution_id,
        original_filename=(file.filename or safe_filename)[:120],
        safe_filename=safe_filename,
        mime_type=mime_type,
        size_bytes=len(data),
        sha256_hash=sha256_hash,
        page_count=page_count,
        storage_mode=storage.mode,
        extraction_method=method,
        extraction_status=ext_status,
        extraction_note=ext_note,
        extracted=extracted,
        comparisons=comparisons,
        detected_conflicts=doc_conflicts,
        prompt_injection_detected=injection_flag,
        human_review_status="flagged_conflict" if doc_conflicts else "pending",
    )
    session.documents.append(record.model_dump(mode="json"))

    _recompute_conflicts_and_invalidate(
        session=session,
        actor=actor,
        event_type="DOCUMENT_UPLOADED",
        detail={
            "doc_id": doc_id,
            "sha256_hash": sha256_hash,
            "extraction_method": method,
            "extraction_status": ext_status,
            "prompt_injection_detected": injection_flag,
        },
    )
    return record


@router.get(
    "/sessions/{session_id}/documents",
    response_model=list[DocumentEvidenceRecord],
)
def list_session_documents(
    session_id: str,
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> list[DocumentEvidenceRecord]:
    try:
        session = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    _authorize(session, actor)
    return [DocumentEvidenceRecord.model_validate(d) for d in session.documents]


@router.get("/sessions/{session_id}/documents/{doc_id}/content")
def download_session_document(
    session_id: str,
    doc_id: str,
    settings: Settings = Depends(get_settings),
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> Response:
    try:
        session = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    _authorize(session, actor)

    target = next((d for d in session.documents if d.get("doc_id") == doc_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Document not found")

    storage = create_document_storage(settings)
    try:
        content = storage.get_bytes(str(target["safe_filename"]))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Stored file not found") from exc

    return Response(
        content=content,
        media_type=str(target["mime_type"]),
        headers={"Content-Disposition": f'inline; filename="{target["safe_filename"]}"'},
    )


@router.patch(
    "/sessions/{session_id}/documents/{doc_id}/evidence",
    response_model=DocumentEvidenceRecord,
)
def update_document_evidence_manually(
    session_id: str,
    doc_id: str,
    payload: ManualEvidenceEntryRequest,
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> DocumentEvidenceRecord:
    try:
        session = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    _authorize(session, actor)

    if session.workflow_state in {"CASE_COMMITTED", "CASE_VERIFIED"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot modify evidence after case commitment.",
        )

    raw_doc = next((d for d in session.documents if d.get("doc_id") == doc_id), None)
    if raw_doc is None:
        raise HTTPException(status_code=404, detail="Document not found")

    doc = DocumentEvidenceRecord.model_validate(raw_doc)
    updates = payload.model_dump(exclude_unset=True, exclude={"note"})
    for field_name, val in updates.items():
        if hasattr(doc.extracted, field_name):
            setattr(
                doc.extracted,
                field_name,
                ExtractedFieldValue(
                    value=val.strip() if isinstance(val, str) and val.strip() else None,
                    evidence_source="human_entry",
                    page_ref=1,
                    extraction_method="human_entry",
                    human_review_status="corrected",
                ),
            )
    doc.human_review_status = "corrected"
    doc.extraction_status = "extracted"
    doc.extraction_method = "human_entry"
    doc.extraction_note = payload.note or "Evidence entered/corrected by human user."
    raw_doc.clear()
    raw_doc.update(doc.model_dump(mode="json"))

    _recompute_conflicts_and_invalidate(
        session=session,
        actor=actor,
        event_type="DOCUMENT_EVIDENCE_CORRECTED",
        detail={"doc_id": doc_id, "fields": list(updates.keys()), "note": payload.note},
    )
    return DocumentEvidenceRecord.model_validate(raw_doc)


@router.delete("/sessions/{session_id}/documents/{doc_id}")
def delete_session_document(
    session_id: str,
    doc_id: str,
    settings: Settings = Depends(get_settings),
    actor: AuthenticatedActor = Depends(get_current_actor),
) -> dict[str, str]:
    try:
        session = intake_store.get_session(session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Session not found") from exc
    _authorize(session, actor)

    if session.workflow_state in {"CASE_COMMITTED", "CASE_VERIFIED"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete evidence after case commitment.",
        )

    target = next((d for d in session.documents if d.get("doc_id") == doc_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Document not found")

    storage = create_document_storage(settings)
    storage.delete(str(target["safe_filename"]))

    session.documents = [d for d in session.documents if d.get("doc_id") != doc_id]
    _recompute_conflicts_and_invalidate(
        session=session,
        actor=actor,
        event_type="DOCUMENT_REMOVED",
        detail={"doc_id": doc_id},
    )
    return {"status": "deleted", "doc_id": doc_id}
