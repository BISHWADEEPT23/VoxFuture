import { useCallback, useEffect, useState } from "react";
import {
  deleteSessionDocument,
  listSessionDocuments,
  updateDocumentEvidence,
  uploadSessionDocument,
} from "../services/api";
import type { DocumentEvidenceRecord } from "../types/documents";
import type { SupportedLanguage } from "../types/intake";

interface DocumentEvidencePanelProps {
  sessionId: string;
  language: SupportedLanguage;
  disabled: boolean;
  onEvidenceChanged: () => void;
}

const FIELD_LABELS: Record<string, string> = {
  candidate_name: "Candidate Name",
  qualification: "Qualification",
  trade_or_specialization: "Trade / Specialization",
  completion_year: "Completion Year",
};

export function DocumentEvidencePanel({
  sessionId,
  language,
  disabled,
  onEvidenceChanged,
}: DocumentEvidencePanelProps) {
  const isHindi = language === "hi";
  const [docs, setDocs] = useState<DocumentEvidenceRecord[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editingDocId, setEditingDocId] = useState<string | null>(null);
  const [manualYear, setManualYear] = useState("");
  const [manualQual, setManualQual] = useState("");
  const [manualTrade, setManualTrade] = useState("");
  const [manualName, setManualName] = useState("");

  const refresh = useCallback(async () => {
    try {
      const list = await listSessionDocuments(sessionId);
      setDocs(list);
    } catch {
      // Keep UI responsive on transient load errors.
    }
  }, [sessionId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      await uploadSessionDocument(sessionId, file);
      await refresh();
      onEvidenceChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Document upload failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(docId: string) {
    setBusy(true);
    setError(null);
    try {
      await deleteSessionDocument(sessionId, docId);
      await refresh();
      onEvidenceChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove document.");
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveManual(docId: string) {
    setBusy(true);
    setError(null);
    try {
      await updateDocumentEvidence(sessionId, docId, {
        candidate_name: manualName || undefined,
        qualification: manualQual || undefined,
        trade_or_specialization: manualTrade || undefined,
        completion_year: manualYear || undefined,
        note: "Human evidence entry/correction via Candidate UI",
      });
      setEditingDocId(null);
      await refresh();
      onEvidenceChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update evidence.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="doc-evidence-heading">
      <div className="panel-header">
        <div>
          <h2 id="doc-evidence-heading" style={{ margin: 0 }}>
            {isHindi
              ? "दस्तावेज़ साक्ष्य एवं तुलना (PDF / PNG / JPEG)"
              : "Document Evidence & Comparison"}
          </h2>
          <p className="muted" style={{ fontSize: "0.78rem", margin: "0.2rem 0 0" }}>
            {isHindi
              ? "केवल सिंथेटिक प्रमाणपत्र (अधिकतम 10 MB, 10 पृष्ठ)। प्रामाणिकता की पुष्टि नहीं करता।"
              : "Synthetic demo certificates only (max 10 MB, 10 pages). Does not determine authenticity."}
          </p>
        </div>

        <label
          className="vf-upload-surface vf-focusable"
          style={{ cursor: disabled || busy ? "not-allowed" : "pointer" }}
        >
          <span className="vf-upload-icon" aria-hidden="true">↑</span>
          <span>
            <strong>
              {busy
                ? isHindi ? "अपलोड हो रहा है..." : "Uploading..."
                : isHindi ? "प्रमाणपत्र अपलोड करें" : "Upload Certificate"}
            </strong>
            <span className="vf-upload-meta">
              PDF · PNG · JPEG · max 10 MB · 10 pages
            </span>
          </span>
          <input
            type="file"
            accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
            style={{ display: "none" }}
            disabled={disabled || busy}
            onChange={(e) => void handleFileChange(e)}
          />
        </label>
      </div>

      {error && (
        <div className="error-box" role="alert">
          {error}
        </div>
      )}

      {docs.length === 0 ? (
        <p className="muted" style={{ fontSize: "0.86rem", margin: 0 }}>
          {isHindi
            ? "अभी कोई प्रमाणपत्र अपलोड नहीं किया गया है। दस्तावेज़ के बिना भी आप DOCUMENT_ASSISTANCE के लिए आगे बढ़ सकते हैं।"
            : "No certificate uploaded yet. Missing documents still permit a DOCUMENT_ASSISTANCE referral after confirmation."}
        </p>
      ) : (
        <div className="form-grid">
          {docs.map((doc) => (
            <div key={doc.doc_id} className="info-box">
              <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
                <div>
                  <strong>{doc.original_filename}</strong>{" "}
                  <span className="badge">{doc.extraction_method}</span>{" "}
                  <span
                    className={`badge ${
                      doc.detected_conflicts.length > 0
                        ? "degraded"
                        : doc.extraction_status === "extracted"
                          ? "ok"
                          : "not_configured"
                    }`}
                  >
                    {doc.detected_conflicts.length > 0
                      ? "conflict detected"
                      : doc.extraction_status}
                  </span>
                </div>
                <div className="actions-bar">
                  <button
                    type="button"
                    className="btn-ghost"
                    disabled={disabled || busy}
                    onClick={() => {
                      setEditingDocId(editingDocId === doc.doc_id ? null : doc.doc_id);
                      setManualName(doc.extracted.candidate_name.value ?? "");
                      setManualQual(doc.extracted.qualification.value ?? "");
                      setManualTrade(doc.extracted.trade_or_specialization.value ?? "");
                      setManualYear(doc.extracted.completion_year.value ?? "");
                    }}
                  >
                    {isHindi ? "सुधारें / दर्ज करें" : "Edit / Enter Evidence"}
                  </button>
                  <button
                    type="button"
                    className="btn-danger-ghost"
                    disabled={disabled || busy}
                    onClick={() => void handleDelete(doc.doc_id)}
                  >
                    {isHindi ? "हटाएँ" : "Remove"}
                  </button>
                </div>
              </div>

              {doc.extraction_note && (
                <p className="muted" style={{ fontSize: "0.8rem", marginTop: "0.4rem" }}>
                  {doc.extraction_note}
                </p>
              )}

              {doc.prompt_injection_detected && (
                <div className="notice notice-warn" style={{ marginTop: "0.45rem" }}>
                  Suspicious instruction-like text was detected in this document and ignored as untrusted data.
                </div>
              )}

              <div className="eval-grid" style={{ marginTop: "0.6rem" }}>
                {doc.comparisons.map((c) => (
                  <div
                    key={c.field}
                    className={`vf-compare-tile vf-compare-${c.status}`}
                  >
                    <div className="vf-compare-head">
                      <span>{FIELD_LABELS[c.field] ?? c.field}</span>
                      <span className="vf-compare-tag">
                        {c.status === "conflict" ? "⚠ conflict" : c.status === "match" ? "✓ match" : c.status.replace(/_/g, " ")}
                      </span>
                    </div>
                    <div className="muted" style={{ marginTop: "4px", fontSize: "0.8rem" }}>
                      Declared: <strong>{c.candidate_value ?? "—"}</strong> | Document:{" "}
                      <strong>{c.document_value ?? "—"}</strong>
                    </div>
                  </div>
                ))}
              </div>

              {editingDocId === doc.doc_id && (
                <div className="eval-grid" style={{ marginTop: "0.75rem" }}>
                  <input
                    placeholder="Candidate Name"
                    value={manualName}
                    onChange={(e) => setManualName(e.target.value)}
                  />
                  <input
                    placeholder="Qualification"
                    value={manualQual}
                    onChange={(e) => setManualQual(e.target.value)}
                  />
                  <input
                    placeholder="Trade / Specialization"
                    value={manualTrade}
                    onChange={(e) => setManualTrade(e.target.value)}
                  />
                  <input
                    placeholder="Completion Year"
                    value={manualYear}
                    onChange={(e) => setManualYear(e.target.value)}
                  />
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={busy}
                    onClick={() => void handleSaveManual(doc.doc_id)}
                  >
                    Save Human Evidence
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
