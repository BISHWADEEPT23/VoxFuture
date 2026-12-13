import { useCallback, useEffect, useRef, useState } from "react";
import { getFreshIdToken } from "../config/firebase";
import {
  buildLiveWebSocketUrl,
  confirmCandidateDraft,
  endIntakeSession,
  evaluateSession,
  requestOfficerReview,
  updateIntakeDraft,
} from "../services/api";
import type {
  AgentVisualState,
  CandidateIntakeDraft,
  IntakeDraftPatch,
  IntakeSession,
  SupportedLanguage,
  TranscriptEntry,
} from "../types/intake";
import type { SessionEvaluationResponse } from "../types/validation";
import { MicCaptureController, Pcm24kPlayer } from "../utils/audio";
import { DocumentEvidencePanel } from "./DocumentEvidencePanel";
import { IntakePanel } from "./IntakePanel";
import { ValidationRoutingPanel } from "./ValidationRoutingPanel";
import { WorkflowStepper } from "./WorkflowStepper";

interface VoiceInterviewScreenProps {
  initialSession: IntakeSession;
  onSessionClosed: () => void;
}

type ConnectionState = "connecting" | "connected" | "disconnected" | "error";

export function VoiceInterviewScreen({
  initialSession,
  onSessionClosed,
}: VoiceInterviewScreenProps) {
  const [draft, setDraft] = useState<CandidateIntakeDraft>(initialSession.draft);
  const [transcript, setTranscript] = useState<TranscriptEntry[]>(
    initialSession.transcript,
  );
  const [connection, setConnection] = useState<ConnectionState>("connecting");
  const [agentState, setAgentState] = useState<AgentVisualState>("idle");
  const [transportMode, setTransportMode] = useState(initialSession.transport_mode);
  const [provider, setProvider] = useState<"vertex_ai" | "developer_api" | "mock">(
    initialSession.transport_mode === "mock" ? "mock" : "vertex_ai",
  );
  const [modelId, setModelId] = useState(initialSession.model_id);
  const [micActive, setMicActive] = useState(false);
  const [vadLevel, setVadLevel] = useState(0);
  const [textInput, setTextInput] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [latencyMs, setLatencyMs] = useState<number | null>(null);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [ended, setEnded] = useState(false);
  const [evaluation, setEvaluation] = useState<SessionEvaluationResponse | null>(
    null,
  );
  const [confirming, setConfirming] = useState(false);
  const [requestingReview, setRequestingReview] = useState(false);

  const wsRef = useRef<WebSocket | null>(null);
  const playerRef = useRef<Pcm24kPlayer | null>(null);
  const micRef = useRef<MicCaptureController | null>(null);
  const transcriptEndRef = useRef<HTMLDivElement | null>(null);

  const language: SupportedLanguage = draft.preferred_language;
  const isHindi = language === "hi";

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [transcript]);

  useEffect(() => {
    if (ended) return;
    const timer = window.setInterval(() => {
      setElapsedSec((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [ended]);

  const cleanupMedia = useCallback(async () => {
    setMicActive(false);
    setVadLevel(0);
    if (micRef.current) {
      await micRef.current.stop();
    }
    if (playerRef.current) {
      await playerRef.current.close();
    }
  }, []);

  const connectWebSocket = useCallback(() => {
    if (ended) return;
    setConnection("connecting");
    setError(null);

    if (!playerRef.current) {
      playerRef.current = new Pcm24kPlayer();
    }

    const ws = new WebSocket(buildLiveWebSocketUrl(initialSession.session_id));
    wsRef.current = ws;

    ws.onopen = () => {
      setConnection("connected");
      // Send Firebase ID token securely in first JSON frame (NEVER in URL query params).
      void getFreshIdToken().then((token) => {
        if (token && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "auth", token }));
        }
      });
    };

    ws.onmessage = (event: MessageEvent) => {
      try {
        const msg = JSON.parse(event.data as string) as Record<string, unknown>;
        const type = msg.type as string;

        if (type === "ready") {
          setTransportMode(msg.transport_mode as "gemini_live" | "mock");
          if (msg.provider) {
            setProvider(msg.provider as "vertex_ai" | "developer_api" | "mock");
          }
          setModelId(String(msg.model_id ?? initialSession.model_id));
          if (msg.draft) {
            setDraft(msg.draft as CandidateIntakeDraft);
          }
        } else if (type === "state") {
          setAgentState((msg.state as AgentVisualState) ?? "idle");
        } else if (type === "transcript" && msg.entry) {
          const entry = msg.entry as TranscriptEntry;
          setTranscript((prev) => [...prev, entry]);
        } else if (type === "audio_chunk" && typeof msg.data === "string") {
          playerRef.current?.enqueueBase64Pcm16(
            msg.data,
            typeof msg.sample_rate === "number" ? msg.sample_rate : 24000,
          );
        } else if (type === "interrupted") {
          playerRef.current?.stopAndFlush();
          setAgentState("interrupted");
        } else if (type === "draft_updated" && msg.draft) {
          setDraft(msg.draft as CandidateIntakeDraft);
        } else if (type === "metrics") {
          if (typeof msg.first_audio_latency_ms === "number") {
            setLatencyMs(msg.first_audio_latency_ms);
          }
        } else if (type === "error") {
          setError(String(msg.message ?? "Unknown voice engine error"));
        } else if (type === "session_ended") {
          setEnded(true);
          setConnection("disconnected");
        }
      } catch {
        setError("Received malformed event from backend WebSocket.");
      }
    };

    ws.onerror = () => {
      setConnection("error");
      setError("WebSocket connection error. Verify FastAPI backend is running.");
    };

    ws.onclose = () => {
      if (!ended) {
        setConnection("disconnected");
      }
    };
  }, [ended, initialSession.model_id, initialSession.session_id]);

  useEffect(() => {
    connectWebSocket();
    return () => {
      wsRef.current?.close();
      wsRef.current = null;
      void cleanupMedia();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function toggleMic() {
    setError(null);
    if (micActive) {
      await micRef.current?.stop();
      setMicActive(false);
      setVadLevel(0);
      return;
    }

    if (!micRef.current) {
      micRef.current = new MicCaptureController();
    }
    try {
      await micRef.current.start({
        onPcmChunk: (base64Pcm16, rms) => {
          setVadLevel(Math.min(1, rms * 6));
          const ws = wsRef.current;
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "audio_chunk", data: base64Pcm16 }));
          }
        },
        onError: (msg) => setError(msg),
      });
      setMicActive(true);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to access microphone. Use text fallback below.",
      );
    }
  }

  function sendInterrupt() {
    playerRef.current?.stopAndFlush();
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "interrupt" }));
    }
    setAgentState("listening");
  }

  function sendTextFallback(e?: React.FormEvent) {
    e?.preventDefault();
    const trimmed = textInput.trim();
    if (!trimmed) return;
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      setError("WebSocket is not connected. Reconnect first.");
      return;
    }
    ws.send(
      JSON.stringify({
        type: "text_input",
        text: trimmed,
        client_event_id: `txt-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      }),
    );
    setTextInput("");
  }

  function switchLanguage(lang: SupportedLanguage) {
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(
        JSON.stringify({
          type: "set_language",
          language: lang,
          client_event_id: `lang-${lang}-${Date.now()}`,
        }),
      );
    }
  }

  async function handleDraftPatch(patch: IntakeDraftPatch) {
    try {
      const updated = await updateIntakeDraft(initialSession.session_id, patch);
      setDraft(updated.draft);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save field edit");
    }
  }

  useEffect(() => {
    let active = true;
    void evaluateSession(initialSession.session_id)
      .then((res) => {
        if (active) setEvaluation(res);
      })
      .catch(() => {
        // Keep interview usable even if transient evaluation fetch fails.
      });
    return () => {
      active = false;
    };
  }, [draft.revision, initialSession.session_id]);

  async function handleConfirmDraft() {
    setConfirming(true);
    setError(null);
    try {
      const res = await confirmCandidateDraft(
        initialSession.session_id,
        true,
        evaluation?.revision ?? draft.revision,
      );
      setEvaluation(res);
      setDraft(res.draft);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Draft failed deterministic validation.",
      );
    } finally {
      setConfirming(false);
    }
  }

  async function handleRequestReview() {
    setRequestingReview(true);
    setError(null);
    try {
      const res = await requestOfficerReview(initialSession.session_id);
      setEvaluation(res);
      setDraft(res.draft);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to submit for officer review.",
      );
    } finally {
      setRequestingReview(false);
    }
  }

  async function handleEndInterview() {
    setEnded(true);
    const ws = wsRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(
        JSON.stringify({
          type: "end_session",
          client_event_id: `end-${Date.now()}`,
        }),
      );
      ws.close();
    }
    await cleanupMedia();
    try {
      await endIntakeSession(initialSession.session_id);
    } catch {
      // Session may already have been ended via WebSocket.
    }
    onSessionClosed();
  }

  const mm = String(Math.floor(elapsedSec / 60)).padStart(2, "0");
  const ss = String(elapsedSec % 60).padStart(2, "0");

  return (
    <div className="interview-layout">
      <div className="eval-full-width">
        <WorkflowStepper
          consentGranted={draft.consent_status.granted}
          workflowState={evaluation?.workflow_state ?? "INTAKE_IN_PROGRESS"}
          language={language}
        />
      </div>
      <section className="card interview-main" aria-labelledby="voice-heading">
        <div
          className={`notice ${transportMode === "mock" ? "notice-warn" : "notice-ok"}`}
          role="status"
        >
          <strong>
            {transportMode === "mock"
              ? "SIMULATED MOCK TRANSPORT"
              : provider === "vertex_ai"
                ? `VERTEX AI LIVE (${modelId})`
                : `GEMINI API LIVE (${modelId})`}
          </strong>
          <span>
            {transportMode === "mock"
              ? " — Local credential-free test mode. Do not represent as live Gemini integration."
              : provider === "vertex_ai"
                ? " — Authenticated via Application Default Credentials (ADC) bidirectional audio stream."
                : " — Server-side API key bidirectional audio stream."}
          </span>
        </div>

        <div className="voice-header">
          <div>
            <h2 id="voice-heading" style={{ margin: 0 }}>
              {isHindi ? "वॉइस साक्षात्कार" : "Voice Interview"}
            </h2>
            <p className="muted" style={{ fontSize: "0.8rem", margin: "0.2rem 0 0" }}>
              Session <code>{initialSession.session_id}</code> • {mm}:{ss}
              {latencyMs !== null ? ` • First response: ${latencyMs} ms` : ""}
            </p>
          </div>

          <div className="voice-meta">
            <span className={`badge ${connection === "connected" ? "ok" : connection === "error" ? "error" : "not_configured"}`}>
              {connection}
            </span>
            <div className="lang-toggle">
              <button
                type="button"
                className={language === "en" ? "btn-active" : "btn-ghost"}
                onClick={() => switchLanguage("en")}
              >
                EN
              </button>
              <button
                type="button"
                className={language === "hi" ? "btn-active" : "btn-ghost"}
                onClick={() => switchLanguage("hi")}
              >
                हिन्दी
              </button>
            </div>
          </div>
        </div>

        {/* Flagship Human Teal Voice Orb + 80px Primary Mic Control */}
        <div className={`vf-voice-stage state-${connection === "disconnected" || connection === "error" ? "disconnected" : agentState}`}>
          <button
            type="button"
            className={`vf-mic-orb vf-focusable ${micActive ? "vf-mic-orb-active" : ""}`}
            aria-label={
              micActive
                ? isHindi ? "माइक्रोफ़ोन बंद करें" : "Mute microphone"
                : isHindi ? "माइक्रोफ़ोन शुरू करें" : "Start microphone"
            }
            onClick={() => void toggleMic()}
            disabled={ended}
          >
            <svg width="32" height="32" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path
                d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3Z"
                stroke="currentColor"
                strokeWidth="2.1"
                strokeLinecap="round"
              />
              <path
                d="M6 11v1a6 6 0 0 0 12 0v-1M12 18v3M9 21h6"
                stroke="currentColor"
                strokeWidth="2.1"
                strokeLinecap="round"
              />
            </svg>
          </button>

          <div className="vf-voice-stage-meta">
            <strong className="state-label">
              {connection === "disconnected" || connection === "error"
                ? isHindi ? "कनेक्शन टूटा" : "Disconnected"
                : agentState === "listening"
                  ? isHindi ? "सुन रहा है..." : "Ready to listen"
                  : agentState === "processing"
                    ? isHindi ? "प्रक्रिया जारी..." : "Processing..."
                    : agentState === "speaking"
                      ? isHindi ? "बोल रहा है..." : "Speaking..."
                      : agentState === "interrupted"
                        ? isHindi ? "रोका गया" : "Interrupted"
                        : isHindi ? "तैयार" : "Ready"}
            </strong>
            <span className="muted" style={{ fontSize: "0.82rem" }}>
              {micActive
                ? isHindi ? "माइक चालू है — रोकने के लिए फिर टैप करें" : "Microphone live — tap to mute"
                : isHindi ? "बोलने के लिए माइक बटन टैप करें" : "Tap microphone to speak"}
            </span>
            {micActive && (
              <div className="vad-meter" aria-label="Microphone activity level">
                <div className="vad-fill" style={{ width: `${Math.round(vadLevel * 100)}%` }} />
              </div>
            )}
          </div>
        </div>

        <div className="controls-row">
          <button
            type="button"
            className="btn-ghost"
            onClick={sendInterrupt}
            disabled={ended}
          >
            {isHindi ? "रोकें (Interrupt)" : "Interrupt / Stop Audio"}
          </button>
          {connection !== "connected" && !ended && (
            <button type="button" className="btn-ghost" onClick={connectWebSocket}>
              {isHindi ? "पुनः जोड़ें" : "Reconnect"}
            </button>
          )}
          <button
            type="button"
            className="btn-danger-ghost"
            onClick={() => void handleEndInterview()}
          >
            {isHindi ? "साक्षात्कार समाप्त करें" : "End Interview"}
          </button>
        </div>

        {error && (
          <div className="error-box" role="alert">
            {error}
          </div>
        )}

        <div className="transcript-box" aria-live="polite" aria-label="Live conversation transcript">
          {transcript.length === 0 && (
            <p className="muted" style={{ textAlign: "center", margin: "1.5rem 0" }}>
              {isHindi
                ? "वार्तालाप शुरू होने की प्रतीक्षा..."
                : "Waiting for conversation to begin..."}
            </p>
          )}
          {transcript.map((item) => (
            <div key={item.id} className={`bubble ${item.speaker}`}>
              <div className="bubble-speaker">
                {item.speaker === "agent"
                  ? "VoxFuture Agent"
                  : item.speaker === "candidate"
                    ? isHindi ? "उम्मीदवार" : "Candidate"
                    : "System"}
              </div>
              <div>{item.text}</div>
            </div>
          ))}
          <div ref={transcriptEndRef} />
        </div>

        <form className="text-fallback" onSubmit={sendTextFallback}>
          <input
            type="text"
            value={textInput}
            onChange={(e) => setTextInput(e.target.value)}
            disabled={ended}
            placeholder={
              isHindi
                ? "टेक्स्ट फ़ॉलबैक: उदा. Maine ITI Electrician course complete kiya hai"
                : "Text fallback: e.g., Maine ITI Electrician course complete kiya hai"
            }
          />
          <button type="submit" className="btn-primary" disabled={ended || !textInput.trim()}>
            {isHindi ? "भेजें" : "Send"}
          </button>
        </form>
      </section>

      <IntakePanel
        draft={draft}
        language={language}
        disabled={ended}
        onPatch={handleDraftPatch}
      />

      <div className="eval-full-width">
        <DocumentEvidencePanel
          sessionId={initialSession.session_id}
          language={language}
          disabled={ended}
          onEvidenceChanged={() => {
            void evaluateSession(initialSession.session_id)
              .then((res) => {
                setEvaluation(res);
                setDraft(res.draft);
              })
              .catch(() => {});
          }}
        />
      </div>

      <div className="eval-full-width">
        <ValidationRoutingPanel
          evaluation={evaluation}
          language={language}
          candidateConfirmed={draft.candidate_confirmed}
          confirming={confirming}
          requestingReview={requestingReview}
          disabled={ended}
          onConfirm={handleConfirmDraft}
          onRequestReview={handleRequestReview}
        />
      </div>
    </div>
  );
}
