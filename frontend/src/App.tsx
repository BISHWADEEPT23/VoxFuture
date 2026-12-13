import { useCallback, useEffect, useState } from "react";
import { onAuthStateChanged, type User } from "firebase/auth";
import { AuthSignInCard } from "./components/AuthSignInCard";
import { ConsentScreen } from "./components/ConsentScreen";
import { OfficerConsoleScreen } from "./components/OfficerConsoleScreen";
import { VoiceInterviewScreen } from "./components/VoiceInterviewScreen";
import {
  getFirebaseAuth,
  isFirebaseConfigured,
  signOutFirebase,
} from "./config/firebase";
import {
  createIntakeSession,
  fetchHealth,
  fetchLiveStatus,
} from "./services/api";
import type { HealthResponse } from "./types/health";
import type {
  IntakeSession,
  LiveStatusResponse,
  SupportedLanguage,
} from "./types/intake";

type UserRole = "candidate" | "officer" | "admin" | null;

export function App() {
  const [view, setView] = useState<"candidate" | "officer">("candidate");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [liveStatus, setLiveStatus] = useState<LiveStatusResponse | null>(null);
  const [language, setLanguage] = useState<SupportedLanguage>("en");
  const [session, setSession] = useState<IntakeSession | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Firebase Auth state (mandatory when Firebase web config is present)
  const [authReady, setAuthReady] = useState(!isFirebaseConfigured);
  const [user, setUser] = useState<User | null>(null);
  const [role, setRole] = useState<UserRole>(null);

  useEffect(() => {
    if (!isFirebaseConfigured) return;
    const auth = getFirebaseAuth();
    if (!auth) {
      setAuthReady(true);
      return;
    }
    return onAuthStateChanged(auth, (fbUser) => {
      setUser(fbUser);
      if (!fbUser) {
        setRole(null);
        setSession(null);
        setView("candidate");
        setAuthReady(true);
        return;
      }
      void fbUser
        .getIdTokenResult()
        .then((res) => {
          const claimRole = res.claims.role;
          if (claimRole === "officer" || claimRole === "admin" || claimRole === "candidate") {
            setRole(claimRole);
            if (claimRole === "officer" || claimRole === "admin") {
              setView("officer");
            }
          } else {
            setRole(null);
          }
        })
        .catch(() => setRole(null))
        .finally(() => setAuthReady(true));
    });
  }, []);

  const loadStatus = useCallback(async () => {
    try {
      const [h, l] = await Promise.all([fetchHealth(), fetchLiveStatus()]);
      setHealth(h);
      setLiveStatus(l);
      setError(null);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Backend API is currently unreachable.",
      );
    }
  }, []);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  async function handleStartInterview(options: {
    consentGranted: boolean;
    microphonePermissionGranted: boolean;
  }) {
    setBusy(true);
    setError(null);
    try {
      const created = await createIntakeSession({
        consent_granted: options.consentGranted,
        preferred_language: language,
        microphone_permission_granted: options.microphonePermissionGranted,
      });
      setSession(created);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to start intake session.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleSignOut() {
    await signOutFirebase();
    setSession(null);
    setView("candidate");
  }

  const canAccessOfficer = !isFirebaseConfigured || role === "officer" || role === "admin";
  const needsSignIn = isFirebaseConfigured && authReady && !user;

  return (
    <div className="app-shell">
      {/* Elevated Level 1 Top App Bar */}
      <header className="app-topbar" role="banner">
        <div className="brand-group">
          <div className="brand-mark" aria-hidden="true">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none">
              <path
                d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3Z"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
              />
              <path
                d="M6 11v1a6 6 0 0 0 12 0v-1M12 18v3M9 21h6"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
              />
            </svg>
          </div>
          <div>
            <h1 className="brand-title">VoxFuture</h1>
            <p className="brand-subtitle">
              {language === "hi"
                ? "रोजगार सेवा बहुभाषी वॉइस इंटेक"
                : "Multilingual Employment Service Voice Intake"}
            </p>
          </div>
        </div>

        <div className="topbar-controls">
          <div className="lang-toggle" role="group" aria-label="Language selection">
            <button
              type="button"
              className={`vf-focusable ${language === "en" ? "btn-active" : "btn-ghost"}`}
              onClick={() => setLanguage("en")}
            >
              EN
            </button>
            <button
              type="button"
              className={`vf-focusable ${language === "hi" ? "btn-active" : "btn-ghost"}`}
              onClick={() => setLanguage("hi")}
            >
              हिन्दी
            </button>
          </div>

          {liveStatus && (
            <span
              className={`badge ${liveStatus.transport_mode === "mock" ? "not_configured" : "ai"}`}
              title={liveStatus.detail}
            >
              {liveStatus.transport_mode === "mock"
                ? "● MOCK MODE"
                : liveStatus.provider === "vertex_ai"
                  ? `✦ VERTEX AI • ${liveStatus.configured_model}`
                  : `✦ GEMINI API • ${liveStatus.configured_model}`}
            </span>
          )}

          <span
            className={`badge ${health ? (health.status === "ok" ? "ok" : "degraded") : "error"}`}
          >
            {health ? `✓ API v${health.version}` : "✕ API Offline"}
          </span>

          {user && (
            <>
              <span className="badge ok" title={user.email ?? undefined}>
                {role ?? "authenticated"}
              </span>
              <button
                type="button"
                className="btn-ghost vf-focusable"
                onClick={() => void handleSignOut()}
              >
                Sign Out
              </button>
            </>
          )}
        </div>
      </header>

      <div className="shell-body">
        {/* Material Navigation Rail (respects authenticated role claims) */}
        <nav className="nav-rail" aria-label="Workspace navigation">
          <button
            type="button"
            className={`nav-item vf-focusable ${view === "candidate" ? "nav-item-active" : ""}`}
            aria-current={view === "candidate" ? "page" : undefined}
            onClick={() => setView("candidate")}
          >
            <span className="nav-icon" aria-hidden="true">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none">
                <path
                  d="M12 12a4 4 0 1 0-4-4 4 4 0 0 0 4 4Zm0 2c-4 0-7 2-7 4.5V20h14v-1.5c0-2.5-3-4.5-7-4.5Z"
                  stroke="currentColor"
                  strokeWidth="1.9"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </span>
            <span className="nav-label">
              {language === "hi" ? "उम्मीदवार" : "Candidate Intake"}
            </span>
          </button>

          {canAccessOfficer && (
            <button
              type="button"
              className={`nav-item vf-focusable ${view === "officer" ? "nav-item-active" : ""}`}
              aria-current={view === "officer" ? "page" : undefined}
              onClick={() => setView("officer")}
            >
              <span className="nav-icon" aria-hidden="true">
                <svg width="22" height="22" viewBox="0 0 24 24" fill="none">
                  <path
                    d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0 1 12 2.944a11.955 11.955 0 0 1-8.618 3.04A12.02 12.02 0 0 0 3 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016Z"
                    stroke="currentColor"
                    strokeWidth="1.9"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
              </span>
              <span className="nav-label">
                {language === "hi" ? "अधिकारी कंसोल" : "Officer Console"}
              </span>
            </button>
          )}
        </nav>

        {/* Main Cloud White Workspace */}
        <main className="workspace-main" id="main-content" lang={language}>
          {!authReady ? (
            <div className="vf-state-loading">Checking authentication...</div>
          ) : needsSignIn ? (
            <AuthSignInCard />
          ) : view === "officer" && canAccessOfficer ? (
            <OfficerConsoleScreen />
          ) : !session ? (
            <ConsentScreen
              language={language}
              onLanguageChange={setLanguage}
              liveStatus={liveStatus}
              onStartInterview={handleStartInterview}
              onReset={() => void loadStatus()}
              busy={busy}
              error={error}
            />
          ) : (
            <VoiceInterviewScreen
              initialSession={session}
              onSessionClosed={() => {
                setSession(null);
                void loadStatus();
              }}
            />
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
