import { useCallback, useEffect, useState } from "react";
import { isFirebaseConfigured } from "../config/firebase";
import {
  commitApprovedCase,
  fetchPendingReviews,
  fetchReviewDetail,
  submitOfficerDecision,
} from "../services/api";
import type {
  CommittedCaseRecord,
  OfficerDecisionType,
  ReviewDetailResponse,
  ReviewSummary,
} from "../types/validation";

const DEV_OFFICER_TOKEN = "dev-officer-officer01:ITI-DEMO-01";

const ROUTE_LABELS: Record<string, string> = {
  PLACEMENT_READINESS_ASSESSMENT: "Placement Readiness Assessment",
  DOCUMENT_ASSISTANCE: "Document Assistance",
  CREDENTIAL_REVIEW: "Credential Review",
};

function formatTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

export function OfficerConsoleScreen() {
  const [reviews, setReviews] = useState<ReviewSummary[]>([]);
  const [loadingQueue, setLoadingQueue] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ReviewDetailResponse | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [committedCase, setCommittedCase] = useState<CommittedCaseRecord | null>(null);

  const loadQueue = useCallback(async () => {
    setLoadingQueue(true);
    setError(null);
    try {
      const items = await fetchPendingReviews(DEV_OFFICER_TOKEN);
      setReviews(items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load officer review queue.");
    } finally {
      setLoadingQueue(false);
    }
  }, []);

  const loadDetail = useCallback(async (sessionId: string) => {
    setSelectedId(sessionId);
    setLoadingDetail(true);
    setError(null);
    setReason("");
    try {
      const data = await fetchReviewDetail(sessionId, DEV_OFFICER_TOKEN);
      setDetail(data);
      setCommittedCase(data.committed_case);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load review details.");
    } finally {
      setLoadingDetail(false);
    }
  }, []);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  async function handleDecision(decision: OfficerDecisionType) {
    if (!detail || busy) return;
    if ((decision === "reject" || decision === "return_for_correction") && !reason.trim()) {
      setError("A mandatory reason is required for rejection or return for correction.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await submitOfficerDecision(detail.session.session_id, DEV_OFFICER_TOKEN, {
        decision,
        expected_revision: detail.session.draft.revision,
        policy_version: detail.routing.policy_version,
        reason: reason.trim() || undefined,
      });
      await loadDetail(detail.session.session_id);
      await loadQueue();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Officer decision failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleCommit() {
    if (!detail || committing) return;
    setCommitting(true);
    setError(null);
    try {
      const committed = await commitApprovedCase(
        detail.session.session_id,
        DEV_OFFICER_TOKEN,
      );
      setCommittedCase(committed);
      await loadDetail(detail.session.session_id);
      await loadQueue();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Case commitment failed.");
    } finally {
      setCommitting(false);
    }
  }

  const wfState = detail?.session.workflow_state;
  const canDecide = wfState === "PENDING_OFFICER_APPROVAL";
  const canCommit = wfState === "OFFICER_APPROVED";

  return (
    <div className="vf-officer-layout">
      {/* Pending Review Queue */}
      <section className="card" aria-labelledby="officer-queue-heading">
        {!isFirebaseConfigured && (
          <div className="notice notice-warn" role="status">
            <strong>⚠ DEV TEST AUTH ACTIVE</strong> — Signed in as synthetic officer{" "}
            <code className="vf-mono">officer01</code> (<code className="vf-mono">ITI-DEMO-01</code>).
            Production strictly rejects development tokens.
          </div>
        )}

        <div className="panel-header">
          <div>
            <h2 id="officer-queue-heading" style={{ margin: 0 }}>
              Pending Officer Review Queue
            </h2>
            <p className="muted" style={{ fontSize: "0.8rem", margin: "4px 0 0" }}>
              Authorized records for <code>ITI-DEMO-01</code>
            </p>
          </div>
          <button
            type="button"
            className="btn-ghost vf-focusable"
            onClick={() => void loadQueue()}
            disabled={loadingQueue}
          >
            {loadingQueue ? "Loading..." : "Refresh"}
          </button>
        </div>

        {error && (
          <div className="error-box" role="alert">
            {error}
          </div>
        )}

        {loadingQueue && reviews.length === 0 ? (
          <div className="vf-state-loading">Loading pending reviews...</div>
        ) : reviews.length === 0 ? (
          <div className="vf-state-empty">
            No pending candidate reviews for <code>ITI-DEMO-01</code>. Confirm a draft and submit
            it from the Candidate Intake workspace.
          </div>
        ) : (
          <div className="form-grid" role="list" aria-label="Pending candidate reviews">
            {reviews.map((item) => {
              const isSelected = selectedId === item.session_id;
              return (
                <button
                  key={item.session_id}
                  type="button"
                  aria-pressed={isSelected}
                  className={`vf-queue-row vf-focusable ${isSelected ? "vf-queue-row-selected" : ""}`}
                  onClick={() => void loadDetail(item.session_id)}
                >
                  <div className="vf-queue-top">
                    <strong>{item.candidate_name ?? "Unnamed Candidate"}</strong>
                    <span
                      className={`badge ${
                        item.workflow_state === "OFFICER_APPROVED"
                          ? "ok"
                          : item.has_conflicts
                            ? "not_configured"
                            : ""
                      }`}
                    >
                      {item.workflow_state.replace(/_/g, " ")}
                    </span>
                  </div>
                  <div className="muted" style={{ fontSize: "0.78rem", marginTop: "4px" }}>
                    {item.qualification ?? "—"} · {item.trade_or_specialization ?? "—"} · Rev #
                    {item.draft_revision}
                  </div>
                  <div style={{ marginTop: "6px", display: "flex", gap: "6px", flexWrap: "wrap" }}>
                    {item.service_route && (
                      <span
                        className={`badge ${
                          item.service_route === "CREDENTIAL_REVIEW"
                            ? "not_configured"
                            : item.service_route === "DOCUMENT_ASSISTANCE"
                              ? "ai"
                              : "ok"
                        }`}
                      >
                        {ROUTE_LABELS[item.service_route] ?? item.service_route}
                      </span>
                    )}
                    {item.has_conflicts && <span className="badge error">⚠ Conflict</span>}
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </section>

      {/* Candidate Review, Decision & Case Registration */}
      <section className="card" aria-labelledby="officer-detail-heading">
        <div className="panel-header">
          <h2 id="officer-detail-heading" style={{ margin: 0 }}>
            Candidate Review &amp; Case Registration
          </h2>
          {detail && (
            <span
              className={`badge ${
                wfState === "CASE_VERIFIED" || wfState === "OFFICER_APPROVED"
                  ? "ok"
                  : wfState === "OFFICER_REJECTED"
                    ? "error"
                    : "ai"
              }`}
            >
              {wfState}
            </span>
          )}
        </div>

        {loadingDetail ? (
          <div className="vf-state-loading">Loading candidate review details...</div>
        ) : !detail ? (
          <div className="vf-state-empty">
            Select a pending candidate review from the queue to inspect evidence and submit a
            decision.
          </div>
        ) : (
          <div className="vf-review-sections">
            {/* Candidate Profile & Qualification */}
            <div className="info-box">
              <h3>Candidate Profile</h3>
              <dl className="vf-dl">
                <div>
                  <dt>Name</dt>
                  <dd>{detail.session.draft.candidate_name ?? "—"}</dd>
                </div>
                <div>
                  <dt>Qualification</dt>
                  <dd>{detail.session.draft.qualification ?? "—"}</dd>
                </div>
                <div>
                  <dt>Trade / Specialization</dt>
                  <dd>{detail.session.draft.trade_or_specialization ?? "—"}</dd>
                </div>
                <div>
                  <dt>Completion Year</dt>
                  <dd>{detail.session.draft.completion_year ?? "Missing"}</dd>
                </div>
                <div>
                  <dt>Certificate Availability</dt>
                  <dd>{detail.session.draft.certificate_availability}</dd>
                </div>
                <div>
                  <dt>Requested Service</dt>
                  <dd>{detail.session.draft.requested_employment_service.replace(/_/g, " ")}</dd>
                </div>
              </dl>
            </div>

            {/* Recommended Route & Validation */}
            <div className="info-box">
              <h3>Service Recommendation &amp; Validation</h3>
              <p style={{ marginBottom: "8px" }}>
                <span
                  className={`badge ${
                    detail.routing.service_route === "CREDENTIAL_REVIEW"
                      ? "not_configured"
                      : detail.routing.service_route === "DOCUMENT_ASSISTANCE"
                        ? "ai"
                        : "ok"
                  }`}
                >
                  {ROUTE_LABELS[detail.routing.service_route] ?? detail.routing.service_route}
                </span>{" "}
                <span className="badge">Rev #{detail.session.draft.revision}</span>{" "}
                <span className={`badge ${detail.session.draft.candidate_confirmed ? "ok" : "not_configured"}`}>
                  {detail.session.draft.candidate_confirmed ? "✓ Candidate Confirmed" : "Not Confirmed"}
                </span>
              </p>
              <p style={{ fontSize: "0.84rem" }}>{detail.routing.rationale}</p>
              {detail.validation.issues.length > 0 && (
                <ul className="issue-list" style={{ marginTop: "8px" }}>
                  {detail.validation.issues.map((issue) => (
                    <li key={`${issue.code}-${issue.field}`} className={`issue-${issue.severity}`}>
                      <strong>{issue.severity.toUpperCase()}:</strong> {issue.message}
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {/* Document Evidence & Conflicts */}
            <div className="info-box">
              <h3>Document Evidence ({detail.documents?.length ?? 0})</h3>
              <p className="muted" style={{ fontSize: "0.76rem", marginBottom: "6px" }}>
                Extracted evidence is for officer review only and does not verify certificate
                authenticity.
              </p>
              {!detail.documents || detail.documents.length === 0 ? (
                <p className="muted" style={{ fontSize: "0.82rem" }}>
                  No documents uploaded for this session.
                </p>
              ) : (
                <ul className="doc-list">
                  {detail.documents.map((doc, idx) => (
                    <li key={String(doc.doc_id ?? idx)}>
                      <strong>{String(doc.original_filename ?? "document")}</strong> —{" "}
                      <span>{String(doc.extraction_method ?? "none")}</span> /{" "}
                      <span>{String(doc.extraction_status ?? "unknown")}</span>
                      {Array.isArray(doc.detected_conflicts) &&
                        doc.detected_conflicts.length > 0 && (
                          <span className="issue-warning">
                            {" "}
                            (⚠ {doc.detected_conflicts.length} conflict(s))
                          </span>
                        )}
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {/* Human Approval Controls */}
            <div className="info-box">
              <h3>Human Officer Decision</h3>
              <label className="field" style={{ marginBottom: "10px" }}>
                <span className="field-label">
                  Decision Reason (mandatory for Return / Reject)
                </span>
                <input
                  type="text"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  disabled={!canDecide || busy}
                  placeholder="Enter reason for rejection or correction request"
                />
              </label>

              <div className="actions-bar">
                <button
                  type="button"
                  className="btn-primary vf-focusable"
                  disabled={busy || !canDecide}
                  onClick={() => void handleDecision("approve")}
                >
                  {busy ? "Submitting..." : "Approve"}
                </button>
                <button
                  type="button"
                  className="vf-btn-amber-outlined vf-focusable"
                  disabled={busy || !canDecide}
                  onClick={() => void handleDecision("return_for_correction")}
                >
                  Return for Correction
                </button>
                <button
                  type="button"
                  className="vf-btn-red-outlined vf-focusable"
                  disabled={busy || !canDecide}
                  onClick={() => void handleDecision("reject")}
                >
                  Reject
                </button>
              </div>
            </div>

            {/* Separate Case Registration Step */}
            <div className="info-box">
              <h3>Case Registration (Separate Atomic Commit)</h3>
              {committedCase ? (
                <div className="notice notice-ok" style={{ marginBottom: 0 }} role="status">
                  <strong>✓ CASE VERIFIED</strong>
                  <div style={{ marginTop: "6px" }}>
                    Case ID:{" "}
                    <code className="vf-mono" style={{ fontSize: "0.95rem", fontWeight: 600 }}>
                      {committedCase.case_id}
                    </code>
                  </div>
                  <div style={{ fontSize: "0.8rem", marginTop: "4px" }}>
                    Route: {ROUTE_LABELS[committedCase.service_route] ?? committedCase.service_route}{" "}
                    · Revision #{committedCase.draft_revision} · Verified read-back complete.
                  </div>
                </div>
              ) : (
                <div className="actions-bar" style={{ justifyContent: "space-between" }}>
                  <span className="muted" style={{ fontSize: "0.82rem" }}>
                    {canCommit
                      ? "Officer approval recorded. Ready to commit approved case atomically."
                      : "Case commitment is unlocked only after authenticated officer approval."}
                  </span>
                  <button
                    type="button"
                    className="btn-primary vf-focusable"
                    disabled={committing || !canCommit}
                    onClick={() => void handleCommit()}
                  >
                    {committing ? "Committing..." : "Commit Approved Case"}
                  </button>
                </div>
              )}
            </div>

            {/* Chronological Audit Timeline */}
            <div className="info-box">
              <h3>Audit Trail ({detail.audit_events.length})</h3>
              <ol className="vf-timeline">
                {detail.audit_events.map((ev) => (
                  <li key={ev.event_id} className="vf-timeline-item">
                    <span className="vf-timeline-dot" aria-hidden="true" />
                    <div className="vf-timeline-content">
                      <strong>{ev.event_type}</strong>
                      <div className="muted" style={{ fontSize: "0.76rem" }}>
                        {ev.actor_role}: <span className="vf-mono">{ev.actor_id}</span> ·{" "}
                        {formatTime(ev.timestamp)}
                      </div>
                    </div>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
