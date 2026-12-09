"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "./AuthProvider";

type AuthPageProps = {
  mode: "login" | "register";
  registered?: boolean;
};

export default function AuthPage({ mode, registered = false }: AuthPageProps) {
  const isRegister = mode === "register";
  const router = useRouter();
  const { login, register } = useAuth();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function getReturnPath() {
    const requestedPath = new URLSearchParams(window.location.search).get("next");

    return requestedPath &&
      requestedPath.startsWith("/") &&
      !requestedPath.startsWith("//")
      ? requestedPath
      : "/";
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);

    const normalizedEmail = email.trim().toLowerCase();

    if (isRegister && password.length < 12) {
      setError("Your password must contain at least 12 characters.");
      return;
    }

    try {
      setLoading(true);

      if (isRegister) {
        await register(normalizedEmail, password);
        const next = getReturnPath();
        const nextQuery = next !== "/" ? `&next=${encodeURIComponent(next)}` : "";
        router.replace(`/login?registered=1${nextQuery}`);
        return;
      }

      await login(normalizedEmail, password);
      router.replace(getReturnPath());
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Something went wrong. Please try again.",
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-card">
        <Link href="/" className="auth-brand" aria-label="TraceLedger">
          <span className="auth-brand-mark">T</span>
          <span>TraceLedger</span>
        </Link>

        <div className="auth-heading">
          <p className="auth-eyebrow">
            {isRegister ? "START YOUR WORKSPACE" : "YOUR WORKSPACE AWAITS"}
          </p>
          <h1>{isRegister ? "Create your account" : "Welcome back"}</h1>
          <p>
            {isRegister
              ? "Create an account to begin your evidence-led investigations."
              : "Sign in to continue your investigations."}
          </p>
        </div>

        <form className="auth-form" onSubmit={handleSubmit}>
          <div className="auth-field">
            <label htmlFor="auth-email">Email address</label>
            <input
              id="auth-email"
              type="email"
              autoComplete="email"
              placeholder="you@example.com"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
              disabled={loading}
            />
          </div>

          <div className="auth-field">
            <label htmlFor="auth-password">Password</label>
            <div className="auth-password-wrap">
              <input
                id="auth-password"
                type={showPassword ? "text" : "password"}
                autoComplete={isRegister ? "new-password" : "current-password"}
                placeholder={isRegister ? "At least 12 characters" : "Enter your password"}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                minLength={isRegister ? 12 : undefined}
                required
                disabled={loading}
              />
              <button
                className="auth-password-toggle"
                type="button"
                onClick={() => setShowPassword((value) => !value)}
                aria-label={showPassword ? "Hide password" : "Show password"}
              >
                {showPassword ? "Hide" : "Show"}
              </button>
            </div>
            {isRegister && (
              <span className="auth-hint">
                Use at least 12 characters.
              </span>
            )}
          </div>

          {registered && (
            <div className="auth-success" role="status">
              Account created successfully. Please sign in.
            </div>
          )}

          {error && (
            <div className="auth-error" role="alert">
              {error}
            </div>
          )}

          <button className="auth-submit" type="submit" disabled={loading}>
            {loading
              ? "Please wait..."
              : isRegister
                ? "Create account"
                : "Sign in"}
            {!loading && <span aria-hidden="true">→</span>}
          </button>
        </form>

        <p className="auth-switch">
          {isRegister ? "Already have an account?" : "New to TraceLedger?"}{" "}
          <Link href={isRegister ? "/login" : "/register"}>
            {isRegister ? "Sign in" : "Create an account"}
          </Link>
        </p>

        <div className="auth-footer">
          Evidence-led. Traceable. Accountable.
        </div>
      </section>
    </main>
  );
}
