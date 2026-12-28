"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { z } from "zod";
import { formatApiError } from "@/lib/api/errors";
import { AlertBanner } from "./AlertBanner";
import { useAuth } from "./AuthProvider";
import { BrandLockup } from "./BrandMark";

const loginSchema = z.object({
  identifier: z
    .string()
    .trim()
    .min(1, "Enter your phone number or email address."),
  password: z.string().min(1, "Enter your password."),
});

interface FieldErrors {
  identifier?: string;
  password?: string;
}

export function LoginForm() {
  const router = useRouter();
  const { login } = useAuth();

  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [apiError, setApiError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setApiError(null);

    const parsed = loginSchema.safeParse({ identifier, password });
    if (!parsed.success) {
      const nextErrors: FieldErrors = {};
      for (const issue of parsed.error.issues) {
        const key = issue.path[0];
        if (key === "identifier" && !nextErrors.identifier) {
          nextErrors.identifier = issue.message;
        } else if (key === "password" && !nextErrors.password) {
          nextErrors.password = issue.message;
        }
      }
      setFieldErrors(nextErrors);
      return;
    }

    setFieldErrors({});
    setSubmitting(true);
    try {
      await login({
        identifier: parsed.data.identifier,
        password: parsed.data.password,
      });
      router.replace("/");
    } catch (err) {
      setApiError(formatApiError(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="card auth-card" aria-labelledby="login-heading">
      <div className="auth-brand-banner">
        <BrandLockup showTagline size={42} />
        <div className="auth-brand-stamps">
          <span className="badge badge--compact badge--info">EN + PIDGIN</span>
          <span className="badge badge--compact badge--success">OFFLINE PWA</span>
        </div>
      </div>

      <div className="page-stack">
        <div>
          <h1 id="login-heading">Sign in</h1>
          <p className="page-subtitle">
            Enter your phone number or email to open your shop.
          </p>
        </div>

        {apiError ? <AlertBanner variant="danger">{apiError}</AlertBanner> : null}

        <form className="form-stack" onSubmit={handleSubmit} noValidate>
          <div className="field">
            <label htmlFor="login-identifier" className="field-label">
              Phone number or email
            </label>
            <input
              id="login-identifier"
              name="identifier"
              type="text"
              autoComplete="username"
              placeholder="0803 000 0000 or trader@example.com"
              className={
                fieldErrors.identifier ? "input input--error" : "input"
              }
              value={identifier}
              onChange={(e) => {
                setIdentifier(e.target.value);
                if (fieldErrors.identifier) {
                  setFieldErrors((prev) => ({ ...prev, identifier: undefined }));
                }
              }}
              aria-invalid={Boolean(fieldErrors.identifier)}
              aria-describedby={
                fieldErrors.identifier ? "login-identifier-error" : undefined
              }
              disabled={submitting}
              required
            />
            {fieldErrors.identifier ? (
              <p id="login-identifier-error" className="field-error">
                {fieldErrors.identifier}
              </p>
            ) : null}
          </div>

          <div className="field">
            <label htmlFor="login-password" className="field-label">
              Password
            </label>
            <div className="input-group">
              <input
                id="login-password"
                name="password"
                type={showPassword ? "text" : "password"}
                autoComplete="current-password"
                placeholder="Enter your password"
                className={
                  fieldErrors.password ? "input input--error" : "input"
                }
                value={password}
                onChange={(e) => {
                  setPassword(e.target.value);
                  if (fieldErrors.password) {
                    setFieldErrors((prev) => ({ ...prev, password: undefined }));
                  }
                }}
                aria-invalid={Boolean(fieldErrors.password)}
                aria-describedby={
                  fieldErrors.password ? "login-password-error" : undefined
                }
                disabled={submitting}
                required
              />
              <button
                type="button"
                className="btn btn--secondary"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-pressed={showPassword}
                aria-label={showPassword ? "Hide password" : "Show password"}
                disabled={submitting}
              >
                {showPassword ? "Hide" : "Show"}
              </button>
            </div>
            {fieldErrors.password ? (
              <p id="login-password-error" className="field-error">
                {fieldErrors.password}
              </p>
            ) : null}
          </div>

          <button
            type="submit"
            className="btn btn--primary btn--full"
            disabled={submitting}
          >
            {submitting ? "Signing in..." : "Sign in"}
          </button>
        </form>

        <hr className="divider" />

        <div className="btn-row" style={{ justifyContent: "space-between" }}>
          <Link href="/register" className="btn btn--secondary">
            Create account
          </Link>
          <Link href="/" className="btn btn--secondary">
            Back to Home
          </Link>
        </div>
      </div>
    </section>
  );
}
