export type ComponentState = "ok" | "degraded" | "not_configured";

export interface ComponentStatus {
  status: ComponentState;
  detail: string;
}

export interface HealthResponse {
  service: string;
  version: string;
  environment: string;
  status: "ok" | "degraded";
  timestamp: string;
  workflow_stages: string[];
  gemini: ComponentStatus;
  firestore: ComponentStatus;
  configured_live_model: string;
}
