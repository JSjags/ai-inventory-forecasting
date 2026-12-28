import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Sign in",
};

export default function LoginPage() {
  return (
    <section className="card auth-card" aria-labelledby="login-heading">
      <div className="page-stack">
        <div>
          <h1 id="login-heading">Sign in</h1>
          <p className="page-subtitle">
            Enter your phone number or email to open your shop.
          </p>
        </div>

        <form className="form-stack" action="#">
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
              className="input"
            />
          </div>

          <div className="field">
            <label htmlFor="login-password" className="field-label">
              Password
            </label>
            <input
              id="login-password"
              name="password"
              type="password"
              autoComplete="current-password"
              placeholder="Enter your password"
              className="input"
            />
          </div>

          <button type="button" className="btn btn--primary btn--full" disabled>
            Sign in (wiring in E11-S2)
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
