import type { CandidateIntakeDraft } from "./intake";

export type ValidationSeverity = "error" | "warning" | "info";
export type ServiceRoute =
  | "PLACEMENT_READINESS_ASSESSMENT"
  | "DOCUMENT_ASSISTANCE"
  | "CREDENTIAL_REVIEW";

export type WorkflowState =
  | "CONSENT_REQUIRED"
  | "INTAKE_IN_PROGRESS"
  | "VALIDATED"
  | "SERVICE_ROUTED"
  | "CANDIDATE_CONFIRMED"
  | "PENDING_OFFICER_APPROVAL"
  | "OFFICER_APPROVED"
  | "CASE_COMMITTED"
  | "CASE_VERIFIED"
  | "CORRECTION_REQUIRED"
  | "OFFICER_REJECTED"
  | "CANCELLED"
  | "COMMIT_FAILED";

export type OfficerDecisionType = "approve" | "reject" | "return_for_correction";

export interface ValidationIssue {
  field: string;
  code: string;
  severity: ValidationSeverity;
  message: string;
  message_hi: string;
}

export interface EvidenceConflict {
  field: string;
  code: string;
  description: string;
  sources: string[];
}

export interface ValidationReport {
  is_valid: boolean;
  ready_for_confirmation: boolean;
  has_conflicts: boolean;
  missing_identity_fields: string[];
  missing_document_fields: string[];
  conflicts: EvidenceConflict[];
  issues: ValidationIssue[];
  rules_version: string;
  checked_at: string;
}

export interface RoutingDecision {
  eligible_for_routing: boolean;
  service_route: ServiceRoute;
  required_documents: string[];
  next_actions: string[];
  rationale: string;
  rationale_hi: string;
  policy_version: string;
  routed_at: string;
}

export interface SessionEvaluationResponse {
  session_id: string;
  workflow_state: WorkflowState;
  revision: number;
  draft: CandidateIntakeDraft;
  validation: ValidationReport;
  routing: RoutingDecision;
}

export interface ReviewSummary {
  session_id: string;
  workflow_state: WorkflowState;
  institution_id: string;
  candidate_uid: string;
  candidate_name: string | null;
  qualification: string | null;
  trade_or_specialization: string | null;
  service_route: ServiceRoute | null;
  draft_revision: number;
  has_conflicts: boolean;
  candidate_confirmed: boolean;
  updated_at: string;
}

export interface OfficerDecisionRecord {
  decision_id: string;
  session_id: string;
  officer_id: string;
  institution_id: string;
  decision: OfficerDecisionType;
  draft_revision: number;
  policy_version: string;
  reason: string | null;
  decided_at: string;
}

export interface CommittedCaseRecord {
  case_id: string;
  session_id: string;
  candidate_uid: string;
  institution_id: string;
  service_route: ServiceRoute;
  draft_revision: number;
  policy_version: string;
  officer_id: string;
  officer_decision_id: string;
  consent_timestamp: string;
  candidate_confirmed_at: string;
  status: "CASE_COMMITTED" | "CASE_VERIFIED";
  idempotency_key: string;
  committed_at: string;
  verified_at: string | null;
}

export interface AuditEventRecord {
  event_id: string;
  session_id: string;
  event_type: string;
  actor_id: string;
  actor_role: string;
  detail: Record<string, unknown>;
  timestamp: string;
}

export interface ReviewDetailResponse {
  session: {
    session_id: string;
    workflow_state: WorkflowState;
    institution_id: string;
    candidate_uid: string;
    draft: CandidateIntakeDraft;
  };
  validation: ValidationReport;
  routing: RoutingDecision;
  decisions: OfficerDecisionRecord[];
  documents?: Array<Record<string, unknown>>;
  committed_case: CommittedCaseRecord | null;
  audit_events: AuditEventRecord[];
}
