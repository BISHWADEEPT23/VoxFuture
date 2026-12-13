import { useState } from "react";
import type { LiveStatusResponse, SupportedLanguage } from "../types/intake";
import { WorkflowStepper } from "./WorkflowStepper";

interface ConsentScreenProps {
  language: SupportedLanguage;
  onLanguageChange: (lang: SupportedLanguage) => void;
  liveStatus: LiveStatusResponse | null;
  onStartInterview: (options: {
    consentGranted: boolean;
    microphonePermissionGranted: boolean;
  }) => Promise<void>;
  onReset: () => void;
  busy: boolean;
  error: string | null;
}

type MicState = "unknown" | "granted" | "denied" | "unavailable";

export function ConsentScreen({
  language,
  onLanguageChange,
  liveStatus,
  onStartInterview,
  onReset,
  busy,
  error,
}: ConsentScreenProps) {
  const [consentChecked, setConsentChecked] = useState(false);
  const [micState, setMicState] = useState<MicState>("unknown");
  const [micError, setMicError] = useState<string | null>(null);

  const isHindi = language === "hi";

  async function requestMicrophone() {
    setMicError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setMicState("unavailable");
      setMicError(
        isHindi
          ? "इस ब्राउज़र में माइक्रोफ़ोन उपलब्ध नहीं है। आप टेक्स्ट फ़ॉलबैक का उपयोग कर सकते हैं।"
          : "Microphone API is unavailable in this browser. You can still continue with text fallback.",
      );
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      for (const track of stream.getTracks()) {
        track.stop();
      }
      setMicState("granted");
    } catch {
      setMicState("denied");
      setMicError(
        isHindi
          ? "माइक्रोफ़ोन अनुमति अस्वीकृत हुई। आप ब्राउज़र सेटिंग से अनुमति दे सकते हैं या टेक्स्ट फ़ॉलबैक का उपयोग कर सकते हैं।"
          : "Microphone permission was denied. You can enable it in browser settings or continue with text fallback.",
      );
    }
  }

  async function handleStart() {
    if (!consentChecked || busy) return;
    await onStartInterview({
      consentGranted: true,
      microphonePermissionGranted: micState === "granted",
    });
  }

  return (
    <div className="vf-consent-wrapper">
      <WorkflowStepper consentGranted={false} language={language} />
      <section className="card consent-card" aria-labelledby="consent-heading">
      <div className="consent-top">
        <div>
          <p className="eyebrow">
            {isHindi ? "कृपया साक्षात्कार से पहले पढ़ें" : "Before you begin"}
          </p>
          <h2 id="consent-heading" className="consent-title">
            {isHindi
              ? "VoxFuture रोजगार सेवा वॉइस इंटेक"
              : "VoxFuture Employment Service Voice Intake"}
          </h2>
          <p className="muted">
            {isHindi
              ? "व्यावसायिक प्रशिक्षण संस्थानों और प्लेसमेंट केंद्रों के लिए बहुभाषी वॉइस सहायक।"
              : "A multilingual, action-oriented voice assistant for vocational training institutes and placement centres."}
          </p>
        </div>

        <div className="lang-toggle" role="group" aria-label="Language selection">
          <button
            type="button"
            className={language === "en" ? "btn-active" : "btn-ghost"}
            onClick={() => onLanguageChange("en")}
          >
            English
          </button>
          <button
            type="button"
            className={language === "hi" ? "btn-active" : "btn-ghost"}
            onClick={() => onLanguageChange("hi")}
          >
            हिन्दी
          </button>
        </div>
      </div>

      {liveStatus && (
        <div
          className={`notice ${liveStatus.transport_mode === "mock" ? "notice-warn" : "notice-ok"}`}
          role="status"
        >
          <strong>
            {liveStatus.transport_mode === "mock"
              ? "MOCK TRANSPORT ACTIVE"
              : liveStatus.provider === "vertex_ai"
                ? `VERTEX AI LIVE (${liveStatus.configured_model})`
                : `GEMINI API LIVE (${liveStatus.configured_model})`}
          </strong>
          <span> — {liveStatus.detail}</span>
        </div>
      )}

      <div className="info-grid">
        <div className="info-box">
          <h3>{isHindi ? "डेटा संग्रह का उद्देश्य" : "Purpose of Data Collection"}</h3>
          <p>
            {isHindi
              ? "हम केवल आपका नाम, भाषा प्राथमिकता, योग्यता, ट्रेड, उत्तीर्ण वर्ष, प्रमाणपत्र स्थिति और अपेक्षित रोजगार सेवा एकत्र करते हैं ताकि प्लेसमेंट अधिकारी आपकी सहायता कर सकें।"
              : "We collect only your name, preferred language, qualification, trade/specialization, completion year, certificate availability, and requested employment service to prepare your intake draft for human officer review."}
          </p>
        </div>

        <div className="info-box">
          <h3>{isHindi ? "गोपनीयता सूचना" : "Privacy Notice"}</h3>
          <p>
            {isHindi
              ? "यह एक डेमो संस्करण है — कृपया केवल सिंथेटिक/काल्पनिक जानकारी का उपयोग करें। आधार या बैंक विवरण न दें। आपकी सहमति के बिना माइक्रोफ़ोन या साक्षात्कार शुरू नहीं होगा।"
              : "Use synthetic demonstration data only. Do not share Aadhaar, bank, or sensitive IDs. Microphone streaming and interview initiation are strictly blocked until explicit consent is granted. Final case registration requires human officer approval."}
          </p>
        </div>
      </div>

      <div className="mic-row">
        <div>
          <strong>{isHindi ? "माइक्रोफ़ोन अनुमति" : "Microphone Permission"}:</strong>{" "}
          <span className={`badge ${micState === "granted" ? "ok" : micState === "denied" ? "degraded" : "not_configured"}`}>
            {micState === "granted"
              ? isHindi ? "अनुमत" : "Granted"
              : micState === "denied"
                ? isHindi ? "अस्वीकृत" : "Denied"
                : micState === "unavailable"
                  ? isHindi ? "अनुपलब्ध" : "Unavailable"
                  : isHindi ? "जाँची नहीं गई" : "Not requested"}
          </span>
        </div>
        <button
          type="button"
          className="btn-ghost"
          onClick={() => void requestMicrophone()}
          disabled={busy}
        >
          {isHindi ? "माइक्रोफ़ोन अनुमति दें" : "Request Microphone Access"}
        </button>
      </div>

      {micError && (
        <div className="notice notice-warn" role="alert">
          {micError}
        </div>
      )}

      <label className="consent-checkbox">
        <input
          type="checkbox"
          checked={consentChecked}
          onChange={(e) => setConsentChecked(e.target.checked)}
        />
        <span>
          {isHindi
            ? "मैं इस उद्देश्य के लिए अपनी वॉइस/टेक्स्ट जानकारी एकत्र करने की स्पष्ट सहमति देता/देती हूँ और समझता/समझती हूँ कि मानव अधिकारी समीक्षा के बाद ही केस पंजीकृत होगा।"
            : "I explicitly consent to voice/text intake collection for employment service routing and understand that a human placement officer must review and approve any final case."}
        </span>
      </label>

      {error && (
        <div className="error-box" role="alert">
          {error}
        </div>
      )}

      <div className="actions-bar">
        <button
          type="button"
          className="btn-primary"
          disabled={!consentChecked || busy}
          onClick={() => void handleStart()}
        >
          {busy
            ? isHindi ? "शुरू हो रहा है..." : "Starting..."
            : isHindi ? "साक्षात्कार शुरू करें" : "Start Interview"}
        </button>
        <button
          type="button"
          className="btn-danger-ghost"
          onClick={() => {
            setConsentChecked(false);
            setMicError(null);
            onReset();
          }}
          disabled={busy}
        >
          {isHindi ? "सत्र समाप्त / रीसेट" : "End / Reset Session"}
        </button>
      </div>
    </section>
    </div>
  );
}
