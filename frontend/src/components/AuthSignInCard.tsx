import { useState } from "react";
import { isFirebaseConfigured, signInFirebaseEmail } from "../config/firebase";

interface AuthSignInCardProps {
  title?: string;
  subtitle?: string;
  onSignedIn?: () => void;
}

/**
 * Minimal Material 3 Firebase Email/Password sign-in card.
 * Preserves the frozen Human-Centric Elevated Material 3 design system.
 * Never prints or logs passwords or tokens.
 */
export function AuthSignInCard({
  title = "Sign in to VoxFuture",
  subtitle = "Use your assigned Firebase account (candidate or placement officer).",
  onSignedIn,
}: AuthSignInCardProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!isFirebaseConfigured) {
    return (
      <div className="notice notice-warn" role="status">
        Firebase Web configuration is not present in <code>frontend/.env</code>.
      </div>
    );
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!email.trim() || !password) return;
    setBusy(true);
    setError(null);
    try {
      await signInFirebaseEmail(email.trim(), password);
      setPassword("");
      onSignedIn?.();
    } catch {
      setError("Sign-in failed. Verify your email, password, and approved account.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-labelledby="vf-signin-heading" style={{ maxWidth: "460px", margin: "0 auto" }}>
      <p className="eyebrow">Firebase Authentication</p>
      <h2 id="vf-signin-heading" style={{ margin: "0 0 6px" }}>
        {title}
      </h2>
      <p className="muted" style={{ fontSize: "0.86rem", margin: "0 0 16px" }}>
        {subtitle}
      </p>

      <form className="form-grid" onSubmit={(e) => void handleSubmit(e)}>
        <label className="field">
          <span className="field-label">Email Address</span>
          <input
            type="email"
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            placeholder="account@voxfuture.local"
          />
        </label>

        <label className="field">
          <span className="field-label">Password</span>
          <input
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            placeholder="Enter password"
          />
        </label>

        {error && (
          <div className="error-box" role="alert">
            {error}
          </div>
        )}

        <button type="submit" className="btn-primary vf-focusable" disabled={busy}>
          {busy ? "Signing in..." : "Sign In"}
        </button>
      </form>
    </section>
  );
}
