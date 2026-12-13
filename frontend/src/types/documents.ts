export type ExtractionMethod =
  | "local_deterministic_pdf"
  | "gemini_multimodal"
  | "human_entry"
  | "none";

export type ExtractionStatus =
  | "extracted"
  | "partial"
  | "extraction_unavailable"
  | "failed";

export type HumanReviewStatus =
  | "pending"
  | "reviewed"
  | "corrected"
  | "flagged_conflict";

export interface ExtractedFieldValue {
  value: string | null;
  evidence_source: string;
  page_ref: number | null;
  extraction_method: ExtractionMethod;
  uncertainty: string | null;
  human_review_status: HumanReviewStatus;
}

export interface DocumentExtractedData {
  candidate_name: ExtractedFieldValue;
  qualification: ExtractedFieldValue;
  trade_or_specialization: ExtractedFieldValue;
  completion_year: ExtractedFieldValue;
  issuing_institution: ExtractedFieldValue;
  certificate_reference: ExtractedFieldValue;
}

export interface EvidenceComparisonItem {
  field: string;
  candidate_value: string | null;
  document_value: string | null;
  status:
    | "match"
    | "conflict"
    | "missing_in_document"
    | "missing_in_candidate"
    | "both_missing";
  note: string | null;
}

export interface DocumentEvidenceRecord {
  doc_id: string;
  session_id: string;
  original_filename: string;
  safe_filename: string;
  mime_type: string;
  size_bytes: number;
  sha256_hash: string;
  page_count: number | null;
  storage_mode: "local" | "gcs";
  extraction_method: ExtractionMethod;
  extraction_status: ExtractionStatus;
  extraction_note: string | null;
  extracted: DocumentExtractedData;
  comparisons: EvidenceComparisonItem[];
  detected_conflicts: Array<Record<string, unknown>>;
  prompt_injection_detected: boolean;
  human_review_status: HumanReviewStatus;
  disclaimer: string;
  created_at: string;
}
