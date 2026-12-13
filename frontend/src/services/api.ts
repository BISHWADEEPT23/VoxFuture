import { API_BASE_URL } from "../config/env";
import { getFreshIdToken } from "../config/firebase";
import type { HealthResponse } from "../types/health";

async function buildAuthHeaders(devToken?: string): Promise<Record<string, string>> {
  const token = await getFreshIdToken();
  if (token) {
    return { Authorization: `Bearer ${token}` };
  }
  if (devToken) {
    return { "X-Dev-Token": devToken };
  }
  return {};
}
import type {
  CreateSessionRequest,
  IntakeDraftPatch,
  IntakeSession,
  LiveStatusResponse,
} from "../types/intake";
import type { DocumentEvidenceRecord } from "../types/documents";
import type {
  CommittedCaseRecord,
  OfficerDecisionRecord,
  OfficerDecisionType,
  ReviewDetailResponse,
  ReviewSummary,
  SessionEvaluationResponse,
} from "../types/validation";

export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const response = await fetch(`${API_BASE_URL}/api/v1/health`, {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) {
    throw new Error(`Health check failed with HTTP ${response.status}`);
  }
  return (await response.json()) as HealthResponse;
}

export async function fetchLiveStatus(
  signal?: AbortSignal,
): Promise<LiveStatusResponse> {
  const response = await fetch(`${API_BASE_URL}/api/v1/live/status`, {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) {
    throw new Error(`Live status check failed with HTTP ${response.status}`);
  }
  return (await response.json()) as LiveStatusResponse;
}

export async function createIntakeSession(
  payload: CreateSessionRequest,
): Promise<IntakeSession> {
  const authHeaders = await buildAuthHeaders();
  const response = await fetch(`${API_BASE_URL}/api/v1/sessions`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
      ...authHeaders,
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(`Failed to create session (HTTP ${response.status})`);
  }
  return (await response.json()) as IntakeSession;
}

export async function updateIntakeDraft(
  sessionId: string,
  patch: IntakeDraftPatch,
): Promise<IntakeSession> {
  const authHeaders = await buildAuthHeaders();
  const response = await fetch(
    `${API_BASE_URL}/api/v1/sessions/${encodeURIComponent(sessionId)}/draft`,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        ...authHeaders,
      },
      body: JSON.stringify(patch),
    },
  );
  if (!response.ok) {
    throw new Error(`Failed to update draft (HTTP ${response.status})`);
  }
  return (await response.json()) as IntakeSession;
}

export async function endIntakeSession(
  sessionId: string,
): Promise<IntakeSession> {
  const authHeaders = await buildAuthHeaders();
  const response = await fetch(
    `${API_BASE_URL}/api/v1/sessions/${encodeURIComponent(sessionId)}/end`,
    {
      method: "POST",
      headers: { Accept: "application/json", ...authHeaders },
    },
  );
  if (!response.ok) {
    throw new Error(`Failed to end session (HTTP ${response.status})`);
  }
  return (await response.json()) as IntakeSession;
}

export async function evaluateSession(
  sessionId: string,
): Promise<SessionEvaluationResponse> {
  const authHeaders = await buildAuthHeaders();
  const response = await fetch(
    `${API_BASE_URL}/api/v1/sessions/${encodeURIComponent(sessionId)}/evaluate`,
    {
      method: "GET",
      headers: { Accept: "application/json", ...authHeaders },
    },
  );
  if (!response.ok) {
    throw new Error(`Evaluation failed (HTTP ${response.status})`);
  }
  return (await response.json()) as SessionEvaluationResponse;
}

export async function confirmCandidateDraft(
  sessionId: string,
  confirmed = true,
  expectedRevision?: number,
): Promise<SessionEvaluationResponse> {
  const authHeaders = await buildAuthHeaders();
  const response = await fetch(
    `${API_BASE_URL}/api/v1/sessions/${encodeURIComponent(sessionId)}/confirm`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        ...authHeaders,
      },
      body: JSON.stringify({ confirmed, expected_revision: expectedRevision }),
    },
  );
  if (!response.ok) {
    throw new Error(`Confirmation rejected (HTTP ${response.status})`);
  }
  return (await response.json()) as SessionEvaluationResponse;
}

export async function requestOfficerReview(
  sessionId: string,
): Promise<SessionEvaluationResponse> {
  const authHeaders = await buildAuthHeaders();
  const response = await fetch(
    `${API_BASE_URL}/api/v1/sessions/${encodeURIComponent(sessionId)}/request-review`,
    {
      method: "POST",
      headers: { Accept: "application/json", ...authHeaders },
    },
  );
  if (!response.ok) {
    throw new Error(`Review request failed (HTTP ${response.status})`);
  }
  return (await response.json()) as SessionEvaluationResponse;
}

export async function fetchPendingReviews(
  devOfficerToken: string,
): Promise<ReviewSummary[]> {
  const authHeaders = await buildAuthHeaders(devOfficerToken);
  const response = await fetch(`${API_BASE_URL}/api/v1/officer/reviews/pending`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      ...authHeaders,
    },
  });
  if (!response.ok) {
    throw new Error(`Failed to load pending reviews (HTTP ${response.status})`);
  }
  return (await response.json()) as ReviewSummary[];
}

export async function fetchReviewDetail(
  sessionId: string,
  devOfficerToken: string,
): Promise<ReviewDetailResponse> {
  const authHeaders = await buildAuthHeaders(devOfficerToken);
  const response = await fetch(
    `${API_BASE_URL}/api/v1/officer/reviews/${encodeURIComponent(sessionId)}`,
    {
      method: "GET",
      headers: {
        Accept: "application/json",
        ...authHeaders,
      },
    },
  );
  if (!response.ok) {
    throw new Error(`Failed to load review details (HTTP ${response.status})`);
  }
  return (await response.json()) as ReviewDetailResponse;
}

export async function submitOfficerDecision(
  sessionId: string,
  devOfficerToken: string,
  payload: {
    decision: OfficerDecisionType;
    expected_revision: number;
    policy_version: string;
    reason?: string;
  },
): Promise<OfficerDecisionRecord> {
  const authHeaders = await buildAuthHeaders(devOfficerToken);
  const response = await fetch(
    `${API_BASE_URL}/api/v1/officer/reviews/${encodeURIComponent(sessionId)}/decision`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        ...authHeaders,
      },
      body: JSON.stringify(payload),
    },
  );
  if (!response.ok) {
    throw new Error(`Officer decision rejected (HTTP ${response.status})`);
  }
  return (await response.json()) as OfficerDecisionRecord;
}

export async function commitApprovedCase(
  sessionId: string,
  devOfficerToken: string,
): Promise<CommittedCaseRecord> {
  const authHeaders = await buildAuthHeaders(devOfficerToken);
  const response = await fetch(
    `${API_BASE_URL}/api/v1/officer/reviews/${encodeURIComponent(sessionId)}/commit`,
    {
      method: "POST",
      headers: {
        Accept: "application/json",
        ...authHeaders,
      },
    },
  );
  if (!response.ok) {
    throw new Error(`Case commitment failed (HTTP ${response.status})`);
  }
  return (await response.json()) as CommittedCaseRecord;
}

export async function uploadSessionDocument(
  sessionId: string,
  file: File,
): Promise<DocumentEvidenceRecord> {
  const authHeaders = await buildAuthHeaders();
  const formData = new FormData();
  formData.append("file", file);
  const response = await fetch(
    `${API_BASE_URL}/api/v1/sessions/${encodeURIComponent(sessionId)}/documents`,
    {
      method: "POST",
      headers: { ...authHeaders },
      body: formData,
    },
  );
  if (!response.ok) {
    const errText = await response.text();
    throw new Error(`Upload failed (HTTP ${response.status}): ${errText}`);
  }
  return (await response.json()) as DocumentEvidenceRecord;
}

export async function listSessionDocuments(
  sessionId: string,
): Promise<DocumentEvidenceRecord[]> {
  const authHeaders = await buildAuthHeaders();
  const response = await fetch(
    `${API_BASE_URL}/api/v1/sessions/${encodeURIComponent(sessionId)}/documents`,
    {
      method: "GET",
      headers: { Accept: "application/json", ...authHeaders },
    },
  );
  if (!response.ok) {
    throw new Error(`Failed to list documents (HTTP ${response.status})`);
  }
  return (await response.json()) as DocumentEvidenceRecord[];
}

export async function updateDocumentEvidence(
  sessionId: string,
  docId: string,
  payload: Record<string, string | undefined>,
): Promise<DocumentEvidenceRecord> {
  const authHeaders = await buildAuthHeaders();
  const response = await fetch(
    `${API_BASE_URL}/api/v1/sessions/${encodeURIComponent(sessionId)}/documents/${encodeURIComponent(docId)}/evidence`,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        ...authHeaders,
      },
      body: JSON.stringify(payload),
    },
  );
  if (!response.ok) {
    throw new Error(`Evidence update failed (HTTP ${response.status})`);
  }
  return (await response.json()) as DocumentEvidenceRecord;
}

export async function deleteSessionDocument(
  sessionId: string,
  docId: string,
): Promise<void> {
  const authHeaders = await buildAuthHeaders();
  const response = await fetch(
    `${API_BASE_URL}/api/v1/sessions/${encodeURIComponent(sessionId)}/documents/${encodeURIComponent(docId)}`,
    { method: "DELETE", headers: { ...authHeaders } },
  );
  if (!response.ok) {
    throw new Error(`Document removal failed (HTTP ${response.status})`);
  }
}

export function buildLiveWebSocketUrl(sessionId: string): string {
  const base =
    API_BASE_URL ||
    `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}`;
  const wsBase = base.replace(/^http:/i, "ws:").replace(/^https:/i, "wss:");
  return `${wsBase}/api/v1/live/ws/${encodeURIComponent(sessionId)}`;
}
