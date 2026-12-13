import type {
  CandidateIntakeDraft,
  CertificateAvailability,
  EmploymentServiceType,
  IntakeDraftPatch,
  SupportedLanguage,
} from "../types/intake";

interface IntakePanelProps {
  draft: CandidateIntakeDraft;
  language: SupportedLanguage;
  disabled: boolean;
  onPatch: (patch: IntakeDraftPatch) => Promise<void>;
}

const SERVICE_OPTIONS: { value: EmploymentServiceType; label: string }[] = [
  { value: "undecided", label: "Not selected yet" },
  { value: "job_placement", label: "Job Placement" },
  { value: "apprenticeship", label: "Apprenticeship" },
  { value: "skill_upgrade", label: "Skill Upgrade" },
  { value: "self_employment", label: "Self-Employment" },
  { value: "career_counseling", label: "Career Counseling" },
];

const CERT_OPTIONS: { value: CertificateAvailability; label: string }[] = [
  { value: "unknown", label: "Unknown" },
  { value: "yes", label: "Yes — Available" },
  { value: "pending", label: "Pending" },
  { value: "no", label: "No" },
];

export function IntakePanel({
  draft,
  language,
  disabled,
  onPatch,
}: IntakePanelProps) {
  const isHindi = language === "hi";
  const completedCount = [
    draft.candidate_name,
    draft.qualification,
    draft.trade_or_specialization,
    draft.completion_year,
    draft.certificate_availability !== "unknown" ? draft.certificate_availability : null,
    draft.requested_employment_service !== "undecided"
      ? draft.requested_employment_service
      : null,
  ].filter(Boolean).length;

  const sourceTag = (field: string) => {
    const src = draft.field_sources[field];
    if (!src) return null;
    return <span className={`source-tag ${src}`}>{src.replace("_", " ")}</span>;
  };

  return (
    <aside className="card intake-panel" aria-labelledby="intake-heading">
      <div className="panel-header">
        <div>
          <h2 id="intake-heading" style={{ margin: 0 }}>
            {isHindi ? "उम्मीदवार विवरण (ड्राफ्ट)" : "Candidate Intake Profile"}
          </h2>
          <p className="muted" style={{ fontSize: "0.8rem", margin: "4px 0 0" }}>
            {isHindi
              ? "स्व-घोषित एवं निकाली गई जानकारी (स्वतंत्र रूप से सत्यापित नहीं)"
              : "Self-declared & extracted data — not independently verified"}
          </p>
        </div>
        <span className={`badge ${completedCount === 6 ? "ok" : "not_configured"}`}>
          {completedCount}/6 {isHindi ? "पूर्ण" : "fields"}
        </span>
      </div>

      <div className="vf-progress" style={{ marginBottom: "14px" }} aria-label={`Profile completeness ${completedCount} of 6`}>
        <div
          className="vf-progress-bar"
          style={{ width: `${Math.round((completedCount / 6) * 100)}%` }}
        />
      </div>

      <div className="form-grid">
        <label className="field">
          <span className="field-label">
            {isHindi ? "उम्मीदवार का नाम" : "Candidate Name"} {sourceTag("candidate_name")}
          </span>
          <input
            type="text"
            value={draft.candidate_name ?? ""}
            disabled={disabled}
            placeholder="e.g., Priya Sharma"
            onChange={(e) => void onPatch({ candidate_name: e.target.value || null })}
          />
        </label>

        <label className="field">
          <span className="field-label">
            {isHindi ? "पसंदीदा भाषा" : "Preferred Language"}{" "}
            {sourceTag("preferred_language")}
          </span>
          <select
            value={draft.preferred_language}
            disabled={disabled}
            onChange={(e) =>
              void onPatch({ preferred_language: e.target.value as SupportedLanguage })
            }
          >
            <option value="en">English</option>
            <option value="hi">हिन्दी (Hindi)</option>
          </select>
        </label>

        <label className="field">
          <span className="field-label">
            {isHindi ? "योग्यता" : "Qualification"} {sourceTag("qualification")}
          </span>
          <input
            type="text"
            value={draft.qualification ?? ""}
            disabled={disabled}
            placeholder="e.g., ITI, Diploma, 12th Pass"
            onChange={(e) => void onPatch({ qualification: e.target.value || null })}
          />
        </label>

        <label className="field">
          <span className="field-label">
            {isHindi ? "ट्रेड / स्पेशलाइज़ेशन" : "Trade or Specialization"}{" "}
            {sourceTag("trade_or_specialization")}
          </span>
          <input
            type="text"
            value={draft.trade_or_specialization ?? ""}
            disabled={disabled}
            placeholder="e.g., Electrician, Fitter, COPA"
            onChange={(e) =>
              void onPatch({ trade_or_specialization: e.target.value || null })
            }
          />
        </label>

        <label className="field">
          <span className="field-label">
            {isHindi ? "उत्तीर्ण वर्ष" : "Completion Year"} {sourceTag("completion_year")}
          </span>
          <input
            type="number"
            min={1970}
            max={2030}
            value={draft.completion_year ?? ""}
            disabled={disabled}
            placeholder="e.g., 2024"
            onChange={(e) => {
              const raw = e.target.value.trim();
              if (!raw) {
                void onPatch({ completion_year: null });
                return;
              }
              const parsed = Number(raw);
              if (Number.isInteger(parsed) && parsed >= 1970 && parsed <= 2030) {
                void onPatch({ completion_year: parsed });
              }
            }}
          />
        </label>

        <label className="field">
          <span className="field-label">
            {isHindi ? "प्रमाणपत्र उपलब्धता" : "Certificate Availability"}{" "}
            {sourceTag("certificate_availability")}
          </span>
          <select
            value={draft.certificate_availability}
            disabled={disabled}
            onChange={(e) =>
              void onPatch({
                certificate_availability: e.target.value as CertificateAvailability,
              })
            }
          >
            {CERT_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </label>

        <label className="field">
          <span className="field-label">
            {isHindi ? "अपेक्षित रोजगार सेवा" : "Requested Employment Service"}{" "}
            {sourceTag("requested_employment_service")}
          </span>
          <select
            value={draft.requested_employment_service}
            disabled={disabled}
            onChange={(e) =>
              void onPatch({
                requested_employment_service: e.target.value as EmploymentServiceType,
              })
            }
          >
            {SERVICE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="status-strip">
        <div>
          <strong>Consent:</strong>{" "}
          <span className={`badge ${draft.consent_status.granted ? "ok" : "error"}`}>
            {draft.consent_status.granted ? "Granted" : "Missing"}
          </span>
        </div>
        <div>
          <strong>Confirmed:</strong>{" "}
          <span className={`badge ${draft.candidate_confirmed ? "ok" : "not_configured"}`}>
            {draft.candidate_confirmed ? "Yes" : "Pending"}
          </span>
        </div>
      </div>

      <p className="muted" style={{ fontSize: "0.76rem", margin: "0.75rem 0 0" }}>
        Revision #{draft.revision} • Case registration and human officer approval are
        intentionally gated in later phases (DEV-04 / DEV-05).
      </p>
    </aside>
  );
}
