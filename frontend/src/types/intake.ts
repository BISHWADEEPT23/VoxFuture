export type SupportedLanguage = "en" | "hi";
export type CertificateAvailability = "yes" | "no" | "pending" | "unknown";
export type EmploymentServiceType =
  | "job_placement"
  | "apprenticeship"
  | "skill_upgrade"
  | "self_employment"
  | "career_counseling"
  | "undecided";
export type TransportMode = "gemini_live" | "mock";
export type VoiceProvider = "vertex_ai" | "developer_api" | "mock";
export type FieldSource = "voice_agent" | "user_edit" | "system";
export type AgentVisualState =
  | "idle"
  | "listening"
  | "processing"
  | "speaking"
  | "interrupted";

export interface ConsentStatus {
  granted: boolean;
  timestamp: string | null;
  language: SupportedLanguage;
  privacy_notice_version: string;
  microphone_permission_granted: boolean;
}

export interface CandidateIntakeDraft {
  candidate_name: string | null;
  preferred_language: SupportedLanguage;
  qualification: string | null;
  trade_or_specialization: string | null;
  completion_year: number | null;
  certificate_availability: CertificateAvailability;
  requested_employment_service: EmploymentServiceType;
  consent_status: ConsentStatus;
  candidate_confirmed: boolean;
  field_sources: Record<string, FieldSource>;
  revision: number;
  updated_at: string;
}

export interface IntakeDraftPatch {
  candidate_name?: string | null;
  preferred_language?: SupportedLanguage;
  qualification?: string | null;
  trade_or_specialization?: string | null;
  completion_year?: number | null;
  certificate_availability?: CertificateAvailability;
  requested_employment_service?: EmploymentServiceType;
  candidate_confirmed?: boolean;
  correction_note?: string;
  client_event_id?: string;
}

export interface TranscriptEntry {
  id: string;
  speaker: "agent" | "candidate" | "system";
  text: string;
  language: SupportedLanguage;
  timestamp: string;
  is_partial?: boolean;
}

export interface IntakeSession {
  session_id: string;
  status: "pending_consent" | "active" | "completed" | "ended";
  transport_mode: TransportMode;
  model_id: string;
  draft: CandidateIntakeDraft;
  transcript: TranscriptEntry[];
  created_at: string;
  ended_at: string | null;
}

export interface LiveStatusResponse {
  transport_mode: TransportMode;
  provider?: VoiceProvider;
  is_live_gemini_authenticated: boolean;
  configured_model: string;
  input_sample_rate_hz: number;
  output_sample_rate_hz: number;
  audio_format: string;
  detail: string;
}

export interface CreateSessionRequest {
  consent_granted: boolean;
  preferred_language: SupportedLanguage;
  microphone_permission_granted: boolean;
  privacy_notice_version?: string;
}
