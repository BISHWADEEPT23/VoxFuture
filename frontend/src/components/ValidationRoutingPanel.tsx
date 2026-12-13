import type { SupportedLanguage } from "../types/intake";
import type { SessionEvaluationResponse } from "../types/validation";

interface ValidationRoutingPanelProps {
  evaluation: SessionEvaluationResponse | null;
  language: SupportedLanguage;
  candidateConfirmed: boolean;
  confirming: boolean;
  requestingReview: boolean;
  disabled: boolean;
  onConfirm: () => Promise<void>;
  onRequestReview: () => Promise<void>;
}

const ROUTE_LABELS: Record<string, string> = {
  PLACEMENT_READINESS_ASSESSMENT: "Placement Readiness Assessment",
  DOCUMENT_ASSISTANCE: "Document Assistance",
  CREDENTIAL_REVIEW: "Credential Review",
};

export function ValidationRoutingPanel({
  evaluation,
  language,
  candidateConfirmed,
  confirming,
  requestingReview,
  disabled,
  onConfirm,
  onRequestReview,
}: ValidationRoutingPanelProps) {
  const isHindi = language === "hi";
  if (!evaluation) return null;

  const { validation, routing, workflow_state } = evaluation;
  const submitted =
    workflow_state === "PENDING_OFFICER_APPROVAL" ||
    workflow_state === "OFFICER_APPROVED" ||
    workflow_state === "CASE_COMMITTED" ||
    workflow_state === "CASE_VERIFIED";

  return (
    <section
      className="card eval-panel"
      aria-labelledby="validation-routing-heading"
    >
      <div className="panel-header">
        <div>
          <h2 id="validation-routing-heading" style={{ margin: 0 }}>
            {isHindi
              ? "सत्यापन एवं सेवा रूटिंग"
              : "Deterministic Validation & Service Routing"}
          </h2>
          <p className="muted" style={{ fontSize: "0.78rem", margin: "0.2rem 0 0" }}>
            Policy {routing.policy_version} • Revision #{evaluation.revision} • State:{" "}
            <code>{workflow_state}</code>
          </p>
        </div>
        <span className={`badge ${validation.ready_for_confirmation ? "ok" : "not_configured"}`}>
          {validation.ready_for_confirmation
            ? isHindi ? "पुष्टि के लिए तैयार" : "Ready to Confirm"
            : isHindi ? "पहचान आवश्यक" : "Needs Identity Info"}
        </span>
      </div>

      <div className="eval-grid">
        <div className="info-box">
          <h3>{isHindi ? "सत्यापन परिणाम" : "Validation Issues"}</h3>
          {validation.issues.length === 0 ? (
            <p className="ok-text">
              {isHindi
                ? "सभी आवश्यक विवरण वैध और सुसंगत हैं।"
                : "All required intake fields are valid and consistent."}
            </p>
          ) : (
            <ul className="issue-list">
              {validation.issues.map((issue) => (
                <li key={`${issue.code}-${issue.field}`} className={`issue-${issue.severity}`}>
                  <strong>{issue.severity.toUpperCase()}:</strong>{" "}
                  {isHindi ? issue.message_hi : issue.message}
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="info-box">
          <h3>{isHindi ? "सेवा रूटिंग अनुशंसा" : "Recommended Service Route"}</h3>
          <p style={{ marginBottom: "0.45rem" }}>
            <span
              className={`badge ${
                routing.service_route === "CREDENTIAL_REVIEW"
                  ? "degraded"
                  : routing.service_route === "DOCUMENT_ASSISTANCE"
                    ? "not_configured"
                    : "ok"
              }`}
            >
              {ROUTE_LABELS[routing.service_route] ?? routing.service_route}
            </span>
          </p>
          <p style={{ fontSize: "0.84rem" }}>
            {isHindi ? routing.rationale_hi : routing.rationale}
          </p>
        </div>
      </div>

      {routing.required_documents.length > 0 && (
        <div className="info-box" style={{ marginTop: "0.75rem" }}>
          <h3>{isHindi ? "अधिकारी समीक्षा हेतु आवश्यक दस्तावेज़" : "Documents for Officer Review"}</h3>
          <ul className="doc-list">
            {routing.required_documents.map((doc) => (
              <li key={doc}>{doc}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="confirm-bar">
        <span className="muted" style={{ fontSize: "0.82rem" }}>
          {submitted
            ? isHindi
              ? "ड्राफ्ट मानव प्लेसमेंट अधिकारी की समीक्षा के लिए कतार में है।"
              : "Submitted to the authenticated human officer approval queue."
            : candidateConfirmed
              ? isHindi
                ? "पुष्टि दर्ज हो गई। अब अधिकारी समीक्षा के लिए भेजें।"
                : "Candidate confirmation recorded. Submit for human officer approval."
              : isHindi
                ? "केस पंजीकरण से पहले उम्मीदवार पुष्टि और मानव अधिकारी की स्वीकृति आवश्यक है।"
                : "No priority ranking is performed. Human officer approval is required before case registration."}
        </span>
        <div className="actions-bar">
          <button
            type="button"
            className={candidateConfirmed ? "btn-ghost" : "btn-primary"}
            disabled={
              disabled ||
              confirming ||
              !validation.ready_for_confirmation ||
              candidateConfirmed ||
              submitted
            }
            onClick={() => void onConfirm()}
          >
            {candidateConfirmed
              ? isHindi ? "पुष्टि हो गई ✓" : "Confirmed ✓"
              : confirming
                ? isHindi ? "पुष्टि हो रही है..." : "Confirming..."
                : isHindi ? "ड्राफ्ट की पुष्टि करें" : "Confirm Draft"}
          </button>

          <button
            type="button"
            className="btn-primary"
            disabled={disabled || requestingReview || !candidateConfirmed || submitted}
            onClick={() => void onRequestReview()}
          >
            {submitted
              ? isHindi ? "समीक्षा हेतु भेजा गया" : "Sent to Officer"
              : requestingReview
                ? isHindi ? "भेजा जा रहा है..." : "Submitting..."
                : isHindi ? "अधिकारी समीक्षा हेतु भेजें" : "Submit for Officer Review"}
          </button>
        </div>
      </div>
    </section>
  );
}
